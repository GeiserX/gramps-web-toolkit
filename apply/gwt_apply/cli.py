"""gwt-apply command line."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

from . import revert, snapshot, version
from .client import NAMESPACE, ApiError, Client, Retryable, url_problem
from .dupes import preflight
from .lock import LockHeld, TreeLock, read_lock
from .ops import Applier, load_change_list, validate


def read_config(path: str | None) -> dict:
    """GWT_* settings: the environment wins over KEY=VALUE lines in the config file."""
    conf: dict[str, str] = {}
    if path:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    conf[k.strip()] = v.strip().strip("'\"")
    conf.update({k: v for k, v in os.environ.items() if k.startswith("GWT_")})
    return conf


def settings_problem(conf: dict) -> str | None:
    """What stops a login: a missing setting, or a GWT_URL that is no web address."""
    need = ["GWT_URL"] + ([] if conf.get("GWT_TOKEN") else ["GWT_USERNAME", "GWT_PASSWORD"])
    missing = [k for k in need if not conf.get(k)]
    if missing:
        hint = " (or GWT_TOKEN instead of a username and password)" if missing != ["GWT_URL"] else ""
        return f"missing settings: {', '.join(missing)}{hint}"
    return url_problem(conf["GWT_URL"])


def _client(conf: dict, **kw) -> Client:
    return Client(conf.get("GWT_URL", ""), conf.get("GWT_USERNAME", ""), conf.get("GWT_PASSWORD", ""),
                  tree=conf.get("GWT_TREE"), token=conf.get("GWT_TOKEN") or None, **kw)


def backup_login_problem(conf: dict) -> str | None:
    """What is wrong with the separate backup login (GWT_BACKUP_*), or None. No keys means the writer makes it."""
    if conf.get("GWT_BACKUP_TOKEN"):
        return ("GWT_BACKUP_TOKEN: a token of scope sync cannot create backups on Gramps Web; give "
                "GWT_BACKUP_USERNAME and GWT_BACKUP_PASSWORD of an owner or admin of the tree")
    missing = [k for k in ("GWT_BACKUP_USERNAME", "GWT_BACKUP_PASSWORD") if not conf.get(k)]
    if len(missing) == 1:
        return f"missing setting: {missing[0]} (the backup login needs a username and a password)"
    return None


class _NoRedirectSession:
    """Keep the owner login off redirect destinations, including during authentication."""

    def __init__(self, session):
        self.session = session

    def request(self, method, url, **kw):
        kw["allow_redirects"] = False
        response = self.session.request(method, url, **kw)
        if 300 <= response.status_code < 400:
            raise ApiError("the backup login refused an HTTP redirect", response.status_code)
        return response

    def close(self):
        self.session.close()


class _BackupClient(Client):
    """The backup-only client of a separate owner/admin login: gwt-apply sends it nothing but backup calls. The
    server would allow that login everything; this client is what limits it."""

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.session = _NoRedirectSession(self.session)

    def _request(self, method: str, path: str, **kw):
        allowed = (path == "/backups/" and method in ("GET", "POST")) or (
            method == "GET" and re.fullmatch(r"/tasks/[A-Za-z0-9-]+", path) is not None)
        if not allowed:
            raise ApiError("the backup login can only create/list backups and read backup tasks")
        return super()._request(method, path, **kw)


def _separate_server_backup(conf: dict, writer: Client, args, lock) -> str | None:
    """The server backup made by the GWT_BACKUP_* login, on the writer's URL and tree. The writer keeps the lock
    and every tree write; the backup login is closed even when the backup fails."""
    backup = _BackupClient(conf["GWT_URL"], conf["GWT_BACKUP_USERNAME"], conf["GWT_BACKUP_PASSWORD"],
                           tree=writer.tree, dry_run=False)
    # Every backup call goes into the writer's run log, marked; never a credential or a token.
    backup.log = lambda **entry: writer.log(backup_login=True, **entry)
    try:
        _retried("backup login", backup.login, writer, args, lock)
        if backup.tree != writer.tree:
            return "the backup login landed in another tree"
        return _server_backup(backup, args, lock)
    except ApiError as exc:
        return f"the backup login failed: {exc}"
    finally:
        backup.session.close()


def _loose_in_plan(snap: dict, planner: Client) -> list[str]:
    """What the list would leave attached to nothing: a citation, note, media object or event nobody refers to, and
    a citation marked unattributed or pending. Read on the tree as the plan leaves it, so nothing is written first.

    The scan lives in the check package, which ships in the same wheel; a source run with only apply/ on the path
    does not have it, and there the gate says it could not run instead of dying with a trace. That is loud, not
    silent: the line names the missing package and the run continues only because gwt-apply is usable on its own."""
    try:
        from gwt_check import loose as loose_check
    except ImportError:
        print("loose: the check package is not on this Python path, so the unattributed-act gate did not run; "
              "install the wheel or put check/ on PYTHONPATH to have it", file=sys.stderr)
        return []
    after = snapshot.overlay(snap, planner.pending, planner.deleted)
    return [f"[{f['check']}] {f['key']}: {f['detail'] or 'nothing refers to it'}" for f in loose_check.new_loose(
        snap["objects"], after)]


def _estimate_ops(snap: dict, planner: Client, ops: list[dict], root: str) -> list[dict]:
    """The estimates the batch itself should write: for every direct ancestor of `root` that this list creates and
    leaves without an act of their own, the year a rule can bound, as an `estimated_date` op. A person the list does
    not create is left alone: this fills what a load leaves blank, it does not go over the tree."""
    try:
        from . import estimates  # the report modules ship as top-level modules in the wheel
        from .ops import stable_handle
    except ImportError as exc:
        print(f"estimates: the report modules are not on this Python path ({exc}), so --estimate-directs did "
              f"nothing; install the wheel or put report/ on PYTHONPATH", file=sys.stderr)
        return []

    key_by_handle = {stable_handle(op["key"]): op["key"] for op in ops if op.get("op") == "add_person"}
    if not key_by_handle:
        return []
    after = snapshot.overlay(snap, planner.pending, planner.deleted)
    handle_of = {o.get("gramps_id"): o["handle"] for o in after.get("Person", []) if o.get("gramps_id")}

    def ref_of(gid):
        key = key_by_handle.get(handle_of.get(gid))
        return f"key:{key}" if key else None

    try:
        return estimates.ops(after, NAMESPACE, root, ref_of=ref_of)
    except ImportError as exc:  # the report modules import lazily, so this is where a missing one shows
        print(f"estimates: the report modules are not on this Python path ({exc}), so --estimate-directs did "
              f"nothing; install the wheel or put report/ on PYTHONPATH", file=sys.stderr)
        return []


def _plan_on_snapshot(ops: list[dict], snap: dict, client: Client, *, tag: str | None = None,
                      landed: frozenset = frozenset(), allow_loose: str | None = None,
                      estimate_root: str | None = None) -> tuple[list[str], list[dict]]:
    """Plan the whole list on the snapshot, offline; then what stops the plan or changed since the snapshot."""
    planner = Client(client.base[: -len("/api")], "", "", dry_run=True)
    planner.use_snapshot(snap, offline=True)
    problems = preflight(ops, planner)
    plan = Applier(planner, retries=1, retry_wait=0, tag=tag, landed=landed).run(ops)
    extra: list[dict] = []
    if estimate_root:
        extra = _estimate_ops(snap, planner, ops, estimate_root)
        if extra:  # planned again on the whole list, so the plan the run follows has the estimates in it
            planner = Client(client.base[: -len("/api")], "", "", dry_run=True)
            planner.use_snapshot(snap, offline=True)
            plan = Applier(planner, retries=1, retry_wait=0, tag=tag, landed=landed).run(ops + extra)
    problems += [f"[{r.status}] {r.key}: {r.actions[-1]}" for r in plan if r.status in ("conflict", "error")]
    if problems:
        return problems + ["the dry run on the snapshot does not go through"], extra
    changed = snapshot.check(client, snap, planner)
    if changed:
        more = [f"... and {len(changed) - 40} more"] if len(changed) > 40 else []
        return changed[:40] + more + ["the tree changed since the snapshot; take a new one"], extra
    if allow_loose is None:  # the case the whole gate exists for: an act saved, and nobody's ficha shows it
        left = _loose_in_plan(snap, planner)
        if left:
            return left[:40] + ([f"... and {len(left) - 40} more"] if len(left) > 40 else []) + [
                "this list would leave these attached to nothing; attach them in the same list, or say why with "
                "--allow-loose WHY"], extra
    return [], extra


def state_dir() -> Path:
    """$XDG_STATE_HOME, or ~/.local/state when it is unset or not an absolute path (the XDG rule)."""
    env = os.environ.get("XDG_STATE_HOME", "")
    return Path(env) if os.path.isabs(env) else Path.home() / ".local" / "state"


def _log_path(args, run_id: str, tree: str | None, *, prefix: str, writes: bool) -> str | None:
    """`--log PATH` with the run id before the extension; else, for a run that writes, a file under the state
    dir, one folder per tree; else (a dry run, a snapshot) no log."""
    if args.log:
        p = Path(args.log)
        return str(p.with_name(f"{p.stem}.{run_id}{p.suffix or '.jsonl'}"))
    if not writes:
        return None
    return str(_log_dir(tree) / f"{prefix}-{run_id}.jsonl")


def _log_dir(tree: str | None) -> Path:
    folder = re.sub(r"[^A-Za-z0-9._-]", "_", tree or "")
    folder = "_" if folder in ("", ".", "..") else folder  # never the state dir itself or the one above it
    return state_dir() / "gwt-apply" / folder


def _landed(args, tree: str | None) -> frozenset:
    """The op keys an earlier --apply of this same list (same sha256) logged as done, from the logs where this run
    would keep its own. A removal of theirs that finds nothing has landed: a rerun after a crash skips it, while on a
    list's first run the same removal is a conflict (a mistyped ID)."""
    if not args.change_list:
        return frozenset()
    sha = _sha256(args.change_list)
    if args.log:
        p = Path(args.log)
        logs = p.parent.glob(f"{p.stem}.*{p.suffix or '.jsonl'}")
    else:
        logs = _log_dir(tree).glob("gwt-apply-*.jsonl")
    keys: set[str] = set()
    for log in logs:
        try:
            lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
        except (OSError, ValueError):
            continue
        if not lines or lines[0].get("event") != "start" or lines[0].get("list_sha256") != sha or lines[0].get("dry_run"):
            continue
        keys |= {e["key"] for e in lines if e.get("event") == "op" and e.get("status") == "done" and e.get("key")}
    return frozenset(keys)


def _progress(n: int, total: int, res, held: bool) -> None:
    """One flushed line per op as it finishes, on stderr: the full list on stdout comes only at the end, and a long
    run must not look hung. A held association write is not final yet: it says so instead of a status. A closed
    stderr never stops a run that may already have written to the tree."""
    try:
        print(f"progress {n}/{total} {res.key} {'held' if held else res.status}", file=sys.stderr, flush=True)
    except (OSError, ValueError):  # a dead pipe or a closed terminal: the ops go on, the log still records them
        pass


def _sha256(path: str) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _first_line(run_id: str, log: str | None) -> None:
    """Printed before the login, so a run that stops there still names its run id."""
    print(f"run {run_id}, log " + (f"{log} (created once logged in)" if log else "none (add --log PATH to keep one)"),
          flush=True)


def _wait_for_lock(lock, args) -> None:
    """--wait-lock: wait for another apply's live lock to go before taking it; a wait that runs out falls through, and
    the lock's own test-and-set then stops the run as it always did."""
    if args.wait_lock:
        lock.wait_free(args.wait_lock, say=lambda m: print(m, file=sys.stderr, flush=True))


def _retried(what: str, fn, client: Client, args, lock=None):
    """`fn()`, retried like an op on a busy server: the login and the whole-tree reads before the first op are the
    run's slowest calls, and one timeout there must not end a run that has not written anything yet."""
    for attempt in range(1, args.retries + 1):
        if lock is not None:
            lock.refresh()
        try:
            return fn()
        except Retryable as exc:
            if attempt == args.retries:
                raise
            client.log(event="retry", attempt=attempt, error=f"{what}: {exc}")
            time.sleep(args.retry_wait)
    raise AssertionError("unreachable: --retries is at least 1")


def _ended(client: Client, run, outcome: dict) -> int:
    """Run `run()` and close the log with an `end` line that says how it ended, also on a kill or a crash."""
    code = None
    try:
        code = run()
        return code
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        raise
    except BaseException as exc:
        outcome.setdefault("error", f"{type(exc).__name__}: {exc}"[:500])
        raise
    finally:
        client.end_log(exit=code, counts=outcome.get("counts"), not_run=outcome.get("not_run"),
                       **({"error": outcome["error"]} if "error" in outcome else {}))


def _revert(args, argv: list[str]) -> int:
    try:
        entries = revert.read_log(args.revert)
        snap = revert.read_pre(args.pre)
        pre = revert.pre_objects(snap)
    except (OSError, ValueError) as exc:
        print(f"revert: {exc}", file=sys.stderr)
        return 2
    conf = read_config(args.config)
    problem = settings_problem(conf)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    if args.apply and not conf.get("GWT_TREE"):
        print("--apply needs GWT_TREE (the tree id the login must land in)", file=sys.stderr)
        return 2
    run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    log = _log_path(args, run_id, conf.get("GWT_TREE"), prefix="gwt-apply-revert", writes=args.apply)
    client = _client(conf, dry_run=not args.apply, log_path=log)
    _first_line(run_id, log)
    outcome: dict = {}
    return _ended(client, lambda: _revert_run(args, argv, client, run_id, entries, snap, pre, outcome), outcome)


def _revert_run(args, argv, client: Client, run_id: str, entries, snap, pre, outcome: dict) -> int:
    lock, handlers = None, {}
    client.run_info = {"run": run_id, "version": version(), "argv": argv, "list": args.revert,
                       "list_sha256": _sha256(args.revert), "snapshot": None, "pre": args.pre}
    try:
        client.login()
        bad = revert.pre_problems(snap, client.tree, entries)
        if bad:
            client.log(event="refused", reason="pre", problems=bad)
            print("\n".join(f"revert: {b}" for b in bad), file=sys.stderr)
            print("revert: --pre must be a --save-snapshot or gwt-check dump of this tree taken right before the run;"
                  " nothing was written", file=sys.stderr)
            return 2
        if args.apply:  # the plan is made under the lock, so nothing another apply writes slips in between
            lock = TreeLock(client, run_id, retries=args.retries, retry_wait=args.retry_wait)
            took = lock.acquire(break_lock=args.break_lock)
            if took:
                print(took)
            handlers = {sig: signal.signal(sig, lambda *_: sys.exit(1)) for sig in (signal.SIGTERM, signal.SIGHUP)}
        steps = revert.plan(entries, pre, lambda cls, h: client.get_live(cls, h),
                            lambda cls, h: (client.get_live(cls, h, backlinks=True) or {}).get("backlinks"))
        for s in steps:
            print(f"[{s['action']}] {s['cls']} {s['handle']}: {s['why']}")
        todo = [s for s in steps if s["action"] in ("restore", "recreate", "delete")]
        manual = [s for s in steps if s["action"] == "manual"]
        print(f"{len(todo)} to undo, {sum(s['action'] == 'skip' for s in steps)} skipped "
              f"({sum(bool(s.get('changed')) for s in steps)} changed since the run), {len(manual)} for the backup")
        if not args.apply:
            print("PLAN only: nothing was written; add --apply to undo")
            return 0
        problems = revert.execute(client, todo, pre, lock=lock, retries=args.retries, retry_wait=args.retry_wait)
        for s in todo:
            if s["action"] == "skip":
                print(f"[skip] {s['cls']} {s['handle']}: {s['why']}")
        for p in problems:
            print(f"PROBLEM: {p}", file=sys.stderr)
        done = sum(s["action"] in ("restore", "recreate", "delete") for s in todo)
        changed = sum(bool(s.get("changed")) for s in steps)
        outcome["counts"] = {"undone": done, "changed": changed, "manual": len(manual), "problems": len(problems)}
        print(f"{done} undone and read back, {changed} changed since the run and left alone, "
              f"{len(manual)} for the backup, {len(problems)} problem(s)")
        return 1 if problems or manual or changed else 0
    except (LockHeld, ApiError) as exc:
        outcome["error"] = str(exc)
        print(exc, file=sys.stderr)
        if lock is not None:
            print("stopped; running the same command again is safe: what is already undone reads as a skip",
                  file=sys.stderr)
        return 1
    finally:
        if lock is not None and lock.expires:
            lock.release()
        for sig, handler in handlers.items():
            signal.signal(sig, handler)


def _at_least_one(text: str) -> int:
    n = int(text)
    if n < 1:  # zero tries would take no lock, run no op, and report every op done
        raise argparse.ArgumentTypeError(f"{text}: at least 1")
    return n


def main(argv: list[str] | None = None) -> int:  # skipcq: PY-R1000 - one guard per flag combo of the argument parser
    ap = argparse.ArgumentParser(
        prog="gwt-apply",
        description="Apply a change list to a Gramps Web tree. Dry-run unless --apply.",
    )
    ap.add_argument("change_list", nargs="?", help="JSON array, {\"ops\": [...]}, or JSONL")
    ap.add_argument("--apply", action="store_true", help="write; without it nothing is written")
    ap.add_argument("--verify", action="store_true",
                    help="prove the list landed: a dry run that exits 1 if any op is not in the tree, and says why")
    ap.add_argument("--json", metavar="FILE", help="write one result per op (key, op, status, reason) to FILE")
    ap.add_argument("--config", help="KEY=VALUE file with GWT_URL, GWT_USERNAME and GWT_PASSWORD (or GWT_TOKEN), GWT_TREE")
    ap.add_argument("--log", help="JSONL log of every API call; the run id is added to the name (default: a real run "
                    "logs under $XDG_STATE_HOME/gwt-apply/<tree>/, a dry run keeps no log)")
    ap.add_argument("--estimate-directs", metavar="ROOT",
                    help="with --apply and --snapshot: write the estimated birth and death of every direct ancestor "
                         "of ROOT that this list loads and leaves without an act of their own, marked as estimates")
    ap.add_argument("--allow-loose", metavar="WHY",
                    help="with --apply and --snapshot: write even if the list would leave a citation, note, media "
                         "object or event attached to nothing; WHY is printed with the run")
    ap.add_argument("--snapshot", metavar="FILE",
                    help="a tree snapshot or gwt-check dump: a dry run reads only it, with no server; --apply checks it "
                    "is current, then reads it")
    ap.add_argument("--save-overlay", metavar="FILE",
                    help="with --snapshot, a dry run: also write the tree as the plan would leave it (new gzip snapshot "
                         "FILE), so `gwt-check check FILE --baseline SNAPSHOT` shows what the list would break")
    ap.add_argument("--save-snapshot", metavar="FILE", help="read the whole tree into a new FILE (gzip JSON) and stop")
    ap.add_argument("--since", metavar="OLD",
                    help="with --save-snapshot: start from OLD, an older snapshot or gwt-check dump, and read only what "
                    "changed since")
    ap.add_argument("--revert", metavar="LOG", help="undo the run that wrote LOG (a real run's log), using --pre, the tree "
                    "as it was before; a plan unless --apply (see docs/apply.md, Undo a run)")
    ap.add_argument("--pre", metavar="FILE", help="with --revert: a snapshot or gwt-check dump taken before that run")
    ap.add_argument("--tag", help="a Gramps tag put on every object this run creates, e.g. r12 (ops can add their own with \"tag\")")
    ap.add_argument("--private-new", action="store_true",
                    help="every object this run creates (person, family, event, place, source, citation, media, note) is saved private, "
                         "so a guest never sees it; objects that already exist keep their own value (see docs/apply.md, Private by default)")
    ap.add_argument("--retries", type=_at_least_one, default=5,
                    help="tries per op, and for the login and reads before the first op (at least 1)")
    ap.add_argument("--retry-wait", type=float, default=30.0, help="seconds after a busy server")
    ap.add_argument("--until-done", action="store_true",
                    help="with --apply: repeat the whole pass until one writes nothing (\"0 done\"), then verify the "
                         "whole list; at most --until-done-max passes")
    ap.add_argument("--until-done-max", type=_at_least_one, metavar="N", default=30,
                    help="the most passes --until-done runs before it stops and reports what is still not in the tree "
                         "(default: 30)")
    ap.add_argument("--reloop", type=_at_least_one, metavar="N", default=0,
                    help="with --apply: an op that failed only on \"readback differs\" is read again up to N times "
                         "(never written again), then the whole list is verified; ends with one VERIFY line")
    ap.add_argument("--reloop-wait", type=float, default=2.0, help="seconds between the reads of --reloop")
    ap.add_argument("--continue-on-conflict", action="store_true",
                    help="with --apply: a conflict or an error no longer ends the run; only the ops that name a failed "
                         "op by key: are held back (reported as errors, not run), every other op goes on")
    ap.add_argument("--server-backup", action="store_true",
                    help="with --apply: ask the server to store a backup of the tree before the first write, and write "
                    "nothing if it refuses (never restores one)")
    ap.add_argument("--explain", action="store_true",
                    help="read only the change list and print, in plain words, what applying it would do "
                         "(counts by kind of change, one line per op, a warning for deletes and merges); "
                         "no server, no snapshot, nothing is written")
    ap.add_argument("--lang", default="es", help="language of --explain: es (default) or en")
    ap.add_argument("--wait-lock", type=float, default=0.0, metavar="SECONDS",
                    help="with --apply: when another apply holds the tree, wait up to SECONDS for it to "
                         "finish (a line on stderr every 10 seconds) instead of stopping at once; if it is still there "
                         "when the time is up, stop as usual and write nothing")
    ap.add_argument("--break-lock", action="store_true",
                    help="take the tree's lock even if another apply's lock has not expired (only once you have checked on "
                    "its host that it stopped; a PID alone proves nothing)")
    argv = list(sys.argv[1:] if argv is None else argv)
    args = ap.parse_args(argv)
    if args.wait_lock < 0:
        ap.error("--wait-lock takes a number of seconds, 0 or more")
    if args.wait_lock and not args.apply:
        ap.error("--wait-lock goes with --apply: only an apply takes the lock")
    if args.wait_lock and args.revert:
        ap.error("--wait-lock is for a list apply; a --revert takes the lock at once")
    if args.wait_lock and args.break_lock:
        ap.error("--wait-lock and --break-lock do not mix: one waits for the holder, the other takes the lock at once")
    if args.revert:
        if args.change_list or args.save_snapshot or args.snapshot:
            ap.error("--revert stands alone: no change list, --snapshot or --save-snapshot")
        if not args.pre:
            ap.error("--revert needs --pre FILE, the tree as it was before the run")
        return _revert(args, argv)
    if args.pre:
        ap.error("--pre goes with --revert")
    if args.apply and args.save_snapshot:
        ap.error("--apply and --save-snapshot are separate modes: save the snapshot first, then apply")
    if args.server_backup and not args.apply:
        ap.error("--server-backup goes with --apply: a dry run writes nothing, so it needs no backup")
    if args.estimate_directs and not args.snapshot:
        ap.error("--estimate-directs needs --snapshot: the estimates are read on the tree as the list would leave it")
    if args.allow_loose and not args.snapshot:
        ap.error("--allow-loose needs --snapshot: the check reads the tree as the list would leave it, and only a "
                 "snapshot gives it that tree")
    if args.verify and (args.apply or args.save_snapshot):
        ap.error("--verify is a dry run: no --apply or --save-snapshot")
    if args.reloop and not args.apply:
        ap.error("--reloop goes with --apply: it reads again what an apply could not confirm")
    if args.continue_on_conflict and not args.apply:
        ap.error("--continue-on-conflict goes with --apply: a dry run already plans every op")
    if args.continue_on_conflict and args.until_done:
        ap.error("--continue-on-conflict and --until-done do not mix: a pass resumes from a confirmed prefix")
    if args.until_done and not args.apply:
        ap.error("--until-done goes with --apply: a dry run writes nothing, so the one pass is already done")
    if args.until_done and args.snapshot:
        ap.error("--until-done plans every pass on the live tree: no --snapshot")
    if args.until_done_max != 30 and not args.until_done:
        ap.error("--until-done-max counts the passes of --until-done")
    if args.json and not args.change_list:
        ap.error("--json goes with a change list")
    if not args.change_list and not args.save_snapshot:
        ap.error("give a change list, or --save-snapshot FILE, or --revert LOG --pre FILE")
    if args.save_overlay and not (args.snapshot and not args.apply and not args.verify):
        ap.error("--save-overlay needs --snapshot and a plain dry run: no --apply or --verify")
    if args.since and not args.save_snapshot:
        ap.error("--since goes with --save-snapshot")

    try:
        ops = load_change_list(args.change_list) if args.change_list else []
    except (OSError, ValueError) as exc:
        print(f"change list: {exc}", file=sys.stderr)
        return 2
    errors = validate(ops)
    if args.tag is not None and not args.tag.strip():
        errors.append("--tag: a tag is a non-empty name")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        print(f"{len(errors)} problem(s); nothing was read or written", file=sys.stderr)
        return 2
    if args.explain:
        if args.apply or args.verify or args.snapshot or args.save_overlay:
            ap.error("--explain reads only the change list: no --apply, --verify, --snapshot or --save-overlay")
        if args.lang not in ("es", "en"):
            ap.error("--lang: es or en")
        from . import explain
        return explain.run(ops, args.lang)
    snap = old = None
    try:
        snap = snapshot.load(args.snapshot) if args.snapshot else None
        old = snapshot.load(args.since) if args.since else None
    except (OSError, ValueError) as exc:
        print(f"snapshot: {exc}", file=sys.stderr)
        return 2
    offline = snap is not None and not args.apply

    conf = read_config(args.config)
    problem = None if offline else settings_problem(conf)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    if args.apply and not conf.get("GWT_TREE"):
        print("--apply needs GWT_TREE (the tree id the login must land in)", file=sys.stderr)
        return 2
    # gwt-run passes the same --config to every step: the GWT_BACKUP_* keys count only with --server-backup
    problem = args.server_backup and backup_login_problem(conf)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    backup_conf = conf if args.server_backup and conf.get("GWT_BACKUP_USERNAME") else None
    run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{secrets.token_hex(3)}"
    log = _log_path(args, run_id, conf.get("GWT_TREE"), prefix="gwt-apply",
                    writes=args.apply)
    client = _client(conf, dry_run=not args.apply, log_path=log)
    _first_line(run_id, log)
    outcome: dict = {}
    landed = _landed(args, conf.get("GWT_TREE") or (snap or {}).get("tree"))
    return _ended(client, lambda: _run(args, argv, client, run_id, ops, snap, old, offline, outcome, landed,
                                                  backup_conf), outcome)


def _backup_id_of_task(t: dict):
    """The id of the backup a finished task made: `result_object.id`, else the JSON in `info` or `result`."""
    ro = t.get("result_object")
    if isinstance(ro, dict) and ro.get("id"):
        return ro["id"]
    for key in ("info", "result"):
        try:
            v = json.loads(t.get(key) or "")
        except ValueError:
            continue
        if isinstance(v, dict) and v.get("id"):
            return v["id"]
    return None


BACKUP_POLLS = 300  # 2 s apart: a big tree's backup is a whole-tree export, 10 minutes before the run gives up
BACKUP_REFUSED = {
    403: "creating one needs an owner or admin login",
    409: "the server could not make a backup of this tree",
    422: "the server could not make a backup of this tree (for example a dangling reference)",
    429: "the server's backup limit for this tree is used up (by default 10 a day)",
    501: "the server has no backup directory set (BACKUP_DIR)",
}


def _backup_problem(b) -> str | None:
    """Why a backup the server named does not count: it needs an id and a size, and must not say it is unrestorable."""
    if not isinstance(b, dict) or not b.get("id"):
        return "the server named no backup id"
    if b.get("restorable") is False or not b.get("size"):
        return f"the backup {b['id']} is not restorable or empty"
    return None


def _server_backup(client: Client, args, lock) -> str | None:
    """Ask the server to store a backup of the tree. None when it did, else why not. It only creates: a restore is
    never called from here. The server deletes its oldest backup beyond the number it keeps per tree. A server with a
    task queue answers 202 with a task: the backup counts only when that task succeeds and the backup it names is in
    the list and restorable. Every read is retried like the login; the POST is never repeated."""
    def get(path):
        return _retried("server backup", lambda: client._request("GET", path), client, args, lock)

    try:
        r = client._request("POST", "/backups/", write=True)  # never repeated: a second POST could store a second backup
    except Retryable as exc:
        why = BACKUP_REFUSED.get(exc.status)
        return f"the server backup request failed ({exc}{'; ' + why if why else ''})"
    if r.status_code == 202:
        try:
            tid = (r.json().get("task") or {}).get("id")
        except (ValueError, AttributeError):
            tid = None
        if not tid:
            return "the server answered HTTP 202 without a task id, so the backup cannot be confirmed"
        info = None
        for _ in range(BACKUP_POLLS):
            t = get(f"/tasks/{tid}")
            if 400 <= t.status_code < 500:
                return f"the server's backup task {tid} cannot be read (HTTP {t.status_code}); it may still store a backup"
            task = t.json() if t.status_code == 200 else {}
            if task.get("state") == "FAILURE" or task.get("status") in ("failed", "lost"):
                return f"the server's backup task {tid} failed"
            if task.get("state") == "SUCCESS" or task.get("status") == "succeeded":
                bid = _backup_id_of_task(task)
                lst = get("/backups/")
                items = lst.json() if lst.status_code == 200 else []
                found = [b for b in items if isinstance(b, dict) and b.get("id") == bid] if isinstance(items, list) else []
                if not bid or not found:
                    return f"the backup task {tid} succeeded but its backup is not in the server's list"
                if found[0].get("restorable") is not True or not found[0].get("size"):
                    return f"the backup {bid} is listed but not restorable or empty"
                info = found[0]
                break
            time.sleep(2)
        if info is None:
            return (f"the server's backup task {tid} did not finish in {BACKUP_POLLS * 2 // 60} min; the server may still "
                    "store the backup and drop its oldest one")
    elif r.status_code != 201:
        why = BACKUP_REFUSED.get(r.status_code) or f"the server said: {r.text[:200]}"
        return f"the server did not store a backup (HTTP {r.status_code}; {why})"
    else:
        try:
            info = r.json()
        except ValueError:
            info = {}
        bad = _backup_problem(info)
        if bad:
            return f"the server answered HTTP 201 but {bad}"
    client.log(event="server-backup", id=info.get("id"), size=info.get("size"))
    print(f"server backup stored: {info.get('id')}")
    return None


READBACK_DIFFERS = "readback differs"


def _reread(client: Client, args, lock, landed, ops: list[dict]) -> list:
    """Run `ops` in verify mode: reads only. The client is a dry run for the length of the call, so nothing here can
    write, and what it planned is dropped again."""
    saved = (dict(client.pending), set(client.deleted), client.dry_run)
    client.dry_run = True
    try:
        return Applier(client, retries=1, retry_wait=0, lock=lock, tag=args.tag, verify=True,
                       private_new=args.private_new, landed=landed).run(ops)
    finally:
        client.pending, client.deleted, client.dry_run = saved


def _confirmed_prefix(results: list) -> int:
    """How many ops from the start of the list the pass left confirmed (done or skip), up to the first op that is not:
    a later --until-done pass does not read them again, the final verification still does."""
    n = 0
    for r in results:
        if r.status not in ("done", "skip") or (r.status == "skip" and r.reasons):
            break  # a skip that carries a reason is not a confirmation: it is read again
        n += 1
    return n


def _resumable(ops: list[dict]) -> bool:
    """A list with a merge keeps whole passes: an op before a merge that has landed skips on state the add built while
    it was read, and a pass that does not read that add would not have it."""
    return not any("loser" in op for op in ops)


def _reloop(args, client: Client, ops: list[dict], results: list, lock, landed, verify: bool = True) -> int | None:
    """After --apply: an op that failed only on "readback differs" (the PUT went through, the first reads still showed
    the old object) is read again up to --reloop times. It is never written again: a read that now matches makes it
    done, one that never does makes it a conflict. Then the whole list is verified, unless verify is False (--until-done
    verifies once, after its last pass). Returns the ops in the tree."""
    by_key = {op["key"]: op for op in ops}

    def stuck():
        return [r for r in results if r.status == "error" and any(READBACK_DIFFERS in a for a in r.actions)]
    for attempt in range(1, args.reloop + 1):
        todo = stuck()
        if not todo:
            break
        if args.reloop_wait:
            time.sleep(args.reloop_wait)
        seen = {r.key: r for r in _reread(client, args, lock, landed, [by_key[t.key] for t in todo])}
        for r in todo:
            again = seen.get(r.key)
            ok = again is not None and again.status == "skip"
            diff = "" if ok else ("; ".join(again.reasons)[:200] if again is not None and again.reasons else "still differs")
            client.log(event="reloop", key=r.key, attempt=attempt, of=args.reloop, state="landed" if ok else "differs",
                       diff=diff)
            print(f"reloop {attempt} of {args.reloop}: {r.key} " + ("is in the tree" if ok else f"still differs ({diff})"))
            if ok:
                r.status = "done"
                r.actions.append(f"reloop {attempt}: read again, the tree has the change; nothing was written again")
    for r in stuck():
        r.status = "conflict"
        r.actions.append(f"reloop: still differs after {args.reloop} read(s); not written again, check it by hand")
    if not verify:
        return None
    checked = _reread(client, args, lock, landed, ops)
    return sum(c.status == "skip" for c in checked)


def _run(args, argv, client: Client, run_id: str, ops, snap, old, offline: bool, outcome: dict,
         landed: frozenset = frozenset(), backup_conf: dict | None = None) -> int:
    client.run_info = {"run": run_id, "version": version(), "argv": argv, "list": args.change_list,
                       "list_sha256": _sha256(args.change_list) if args.change_list else None,
                       "snapshot": args.snapshot}
    try:
        if offline:
            client.use_snapshot(snap, offline=True)
        else:
            _retried("login", client.login, client, args)
        if args.save_snapshot and old is not None:
            counts = snapshot.refresh(client, old, args.save_snapshot)
            print(f"snapshot of tree {client.tree} in {args.save_snapshot}, from {args.since} of {old['taken']}: "
                  + ", ".join(f"{n} {cls} ({read} read, {gone} deleted)" for cls, (n, read, gone) in counts.items()))
            return 0
        if args.save_snapshot:
            counts = snapshot.save(client, args.save_snapshot)
            print(f"snapshot of tree {client.tree} in {args.save_snapshot}: "
                  + ", ".join(f"{n} {cls}" for cls, n in counts.items()))
            return 0
    except FileExistsError as exc:
        print(f"{exc.filename} already exists; a snapshot is never overwritten", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"snapshot: {exc}", file=sys.stderr)
        return 2
    except ApiError as exc:
        outcome["error"] = str(exc)
        print(exc, file=sys.stderr)
        return 1
    mode = "APPLY" if args.apply else "VERIFY (nothing written)" if args.verify else "DRY-RUN (nothing written)"
    where = f"snapshot {args.snapshot} of {snap['taken']}" if snap else "the server"
    print(f"{mode} on tree {client.tree}, run {run_id}, reading {where}, {len(ops)} op(s)")
    lock, handlers = None, {}
    try:
        if args.apply:
            lock = TreeLock(client, run_id, retries=args.retries, retry_wait=args.retry_wait)
            _wait_for_lock(lock, args)
            took = lock.acquire(break_lock=args.break_lock)
            if took:
                print(took)
            # a kill or a closed terminal still releases the lock on the way out
            handlers = {sig: signal.signal(sig, lambda *_: sys.exit(1)) for sig in (signal.SIGTERM, signal.SIGHUP)}
        elif not offline:
            held = read_lock(client)
            if held is not None:
                print(f"note: run {held.get('run')} on {held.get('host')} holds this tree; it may change under this plan")
        if snap is not None and args.apply:
            if snap.get("tree") != client.tree:
                msg = f"the snapshot is of tree {snap.get('tree')!r}, the login is in {client.tree!r}"
                client.log(event="refused", reason="snapshot-tree", problems=[msg])
                print(msg, file=sys.stderr)
                _write_json(args.json, ops, [], "not run: the snapshot check refused the list")
                return 1
            refused, estimates = _retried("snapshot check", lambda: _plan_on_snapshot(ops, snap, client, tag=args.tag, landed=landed, allow_loose=args.allow_loose, estimate_root=args.estimate_directs),
                                          client, args, lock)
            if estimates:  # added once, outside the retry: a retried plan recomputes them, never appends twice
                ops.extend(estimates)
                print(f"estimates: {len(estimates)} estimated date(s) added for the directs this list loads")
            if refused:
                client.log(event="refused", reason="snapshot-plan", problems=refused)
                print("\n".join(refused) + "; nothing was written", file=sys.stderr)
                _write_json(args.json, ops, [], "not run: the snapshot check refused the list")
                return 1
            if args.allow_loose:
                print(f"loose: writing although the list may leave an object attached to nothing: {args.allow_loose}")
            client.use_snapshot(snap)
        problems = _retried("preflight", lambda: preflight(ops, client), client, args, lock)
        if problems:
            client.log(event="refused", reason="preflight", problems=problems)
            print("\n".join(problems), file=sys.stderr)
            print(f"{len(problems)} likely duplicate(s); nothing was written", file=sys.stderr)
            _write_json(args.json, ops, [], "not run: the list stopped on likely duplicates")
            return 1
        if args.server_backup:
            refused = (_separate_server_backup(backup_conf, client, args, lock)
                       if backup_conf else _server_backup(client, args, lock))
            if refused:
                client.log(event="refused", reason="server-backup", problems=[refused])
                print(f"{refused}; nothing was written", file=sys.stderr)
                _write_json(args.json, ops, [], "not run: the server backup was refused")
                return 1
        # --until-done: the whole pass repeats until one writes nothing. An op a pass could not confirm is not
        # written again in that pass; the next pass plans it on the live tree and only writes what is still missing.
        passes = args.until_done_max if args.until_done else 1
        results, in_tree, resume, keymap = [], None, 0, None
        for pass_no in range(1, passes + 1):
            if passes > 1:
                print(f"pass {pass_no} of at most {passes}")
            applier = Applier(client, retries=args.retries, retry_wait=args.retry_wait, lock=lock, tag=args.tag,
                              verify=args.verify, private_new=args.private_new, landed=landed, keymap=keymap)
            applier.progress = _progress
            applier.continue_on_conflict = args.continue_on_conflict
            results = applier.run(ops, resume=resume)
            if args.reloop:
                in_tree = _reloop(args, client, ops, results, lock, landed, verify=not args.until_done)
            done = sum(r.status == "done" for r in results)
            if not args.until_done:
                break
            resume, keymap = (_confirmed_prefix(results) if _resumable(ops) else 0), applier.keymap
            client.log(event="until-done", **{"pass": pass_no}, done=done)
            if done == 0:
                print(f"until-done: pass {pass_no} wrote nothing; the list is as done as it gets")
                break
            if pass_no == args.until_done_max:
                print(f"until-done: {pass_no} pass(es) reached and writes still land; run the same command again "
                      "to keep going", file=sys.stderr)
        if args.until_done:
            in_tree = sum(c.status == "skip" for c in _reread(client, args, lock, landed, ops))
    except (LockHeld, ApiError) as exc:
        outcome["error"] = str(exc)
        print(exc, file=sys.stderr)
        _write_json(args.json, ops, [], f"not run: {exc}")
        return 1
    finally:
        if lock is not None and lock.expires:
            lock.release()
        for sig, handler in handlers.items():
            signal.signal(sig, handler)
    if args.save_overlay:
        try:
            made = snapshot.save_overlay(args.save_overlay, snap, client.pending, client.deleted)
        except (OSError, ValueError) as exc:
            print(f"overlay: {exc}", file=sys.stderr)
            return 2
        print(f"overlay: the tree as this plan leaves it is in {args.save_overlay} "
              f"({sum(made.values())} objects; new ones carry stand-in IDs ending in 9nnnnn)")
    for r in results:
        print(f"[{r.status}] {r.key} ({r.op}, ruling {r.ruling})")
        for a in r.actions:
            print(f"    {a}")
        if args.verify and r.status == "done":
            for why in r.reasons:
                print(f"    {why}")
    counts = {s: sum(r.status == s for r in results) for s in ("done", "skip", "conflict", "error")}
    not_run = len(ops) - len(results)
    outcome.update(counts=counts, not_run=not_run)
    lost = sum(r.answer_lost for r in results)
    words = [f"{v} {k}" + (f" (answer lost: {lost})" if k == "done" and lost else "") for k, v in counts.items()]
    print(", ".join(words) + (f", {not_run} not run" if not_run else ""))
    print(_tally(results, simulated=not args.apply))
    read = [r for r in results if r.status == "skip" and not r.resumed]  # an op not read again says nothing about the tree
    noop = [r for r in read if r.noop]
    if counts["skip"]:
        # a first dry run of a list should skip nothing; a no-op skip is the exception a chain can accept: the tree
        # already had that value or tag. The line above keeps its form, so a check that reads it still works
        print(f"NOOP: {len(noop)} of {len(read)} skip(s) found the tree already as the op asks"
              + (" (" + ", ".join(f"{r.key} {r.op}" for r in noop) + ")" if noop else ""))
    _write_json(args.json, ops, results, "not run: an earlier op stopped the list")
    if in_tree is not None:
        print(f"VERIFY: {in_tree} of {len(ops)} op(s) in the tree" + ("" if in_tree == len(ops) else
              f"; {len(ops) - in_tree} not (see the lines above)"))
        return 0 if in_tree == len(ops) and not (counts["conflict"] or counts["error"]) else 1
    if args.verify:
        landed = counts["skip"]
        print(f"VERIFY: {landed} of {len(ops)} op(s) in the tree" + ("" if landed == len(ops) else
              f"; {len(ops) - landed} not (see the missing, differs, conflict and error lines above)"))
        return 0 if landed == len(ops) else 1
    return 0 if not (counts["conflict"] or counts["error"]) else 1


def _tally(results: list, simulated: bool) -> str:
    """One line on what the run did, by verb and class. A dry run writes nothing, so its `done` only means
    "would write": the line says so instead of leaving it to the reader."""
    seen: dict[str, dict[str, int]] = {}
    for r in results:
        for a in r.actions:
            m = re.match(r"(create|update|merge|delete) (\w+)", a)
            if not m or m.group(2) == "Tag":
                continue
            seen.setdefault(m.group(1), {}).setdefault(m.group(2), 0)
            seen[m.group(1)][m.group(2)] += 1
    parts = [f"{verb} " + ", ".join(f"{n} {cls}" for cls, n in sorted(seen[verb].items()))
             for verb in ("create", "update", "merge", "delete") if verb in seen]
    head = "TALLY (dry run, simulated, nothing written): would " if simulated else "TALLY: "
    return head + ("; ".join(parts) or "nothing")


def _reason(r) -> str:
    if r.status == "done":
        return "; ".join(r.reasons) or (r.actions[-1] if r.actions else "")
    if r.status in ("conflict", "error") or r.noop:
        return r.actions[-1] if r.actions else ""
    return ""


def _write_json(path: str | None, ops: list[dict], results: list, not_run: str) -> None:
    """One object per op of the list, in its order: the ops a run never reached carry status `not run`."""
    if not path:
        return
    rows = [{"key": r.key, "op": r.op, "status": r.status, "reason": _reason(r), **({"noop": True} if r.noop else {})}
            for r in results]
    rows += [{"key": op["key"], "op": op["op"], "status": "not run", "reason": not_run} for op in ops[len(results):]]
    Path(path).write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
