"""gwt-check command line."""

from __future__ import annotations

import argparse
import functools
import json
import os
import sys
import time

from .checks import CHECKS, INFO_CHECKS
from .client import ApiError, Client, url_problem
from .report import check, check_names
from .evidence_conflicts import command as _command_evidence_conflicts
from .links import LEVELS
from . import bulk, media, server, shared_dump
from .subset import parse_only, parse_since, select
from .tree import READ_MARGIN, BadInput, Tree, load, save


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


STAMP_SLACK = 2  # s: a change stamp has 1 s resolution, and the read start is floored to the second
PASSES = 10  # rereads of what moved before a read of a tree that never stops changing gives up
SEEN_IN = 3  # passes in a row a finding must show in while the tree is being written to


def _client(args) -> Client:
    conf = read_config(args.config)
    need = ["GWT_URL"] + ([] if conf.get("GWT_TOKEN") else ["GWT_USERNAME", "GWT_PASSWORD"])
    missing = [k for k in need if not conf.get(k)]
    if missing:
        hint = " (or GWT_TOKEN instead of a username and password)" if missing != ["GWT_URL"] else ""
        raise BadInput(f"missing settings: {', '.join(missing)}{hint}")
    bad = url_problem(conf["GWT_URL"])
    if bad:
        raise BadInput(bad)
    client = Client(conf["GWT_URL"], conf.get("GWT_USERNAME", ""), conf.get("GWT_PASSWORD", ""),
                    tree=conf.get("GWT_TREE"), token=conf.get("GWT_TOKEN") or None)
    try:
        client.login()
    except ApiError as exc:
        raise BadInput(str(exc)) from exc
    return client


def _dump(client: Client, objs: dict, started: int) -> dict:
    return {"tree": client.tree, "read_started": started, "dumped_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "objects": {t: list(rows.values()) for t, rows in objs.items()}}


def live_dump(args, settled=None, seed: Tree | None = None) -> dict:
    """The live tree, read while it may change. Pages are read without trusting them, then the change stamps
    of every type are compared and what moved is read again, pass after pass, until a pass finds nothing
    moved, or `settled(dump)` says the findings no longer depend on what is moving. With --live, the old
    strict read: one pass, and a type whose count changes mid-read stops it.

    With `seed`, a saved tree of the same tree, the pages are not read: the object map starts from the file, and
    the first pass also reads again every object stamped at or after the moment the file's read started (minus
    STAMP_SLACK), which a write in that same second leaves with the stamp the file holds."""
    client = _client(args)
    t0 = time.monotonic()
    started = int(time.time())  # recorded in the dump as read_started, for a later --from
    progress = lambda t, n: print(f"  {t}: {n}", file=sys.stderr, flush=True)  # noqa: E731
    try:
        if args.live:
            data = {"tree": client.tree, "read_started": started, "dumped_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                    "objects": client.dump(pagesize=args.pagesize, workers=args.workers, progress=progress)}
        else:
            since = None
            if seed is not None:
                _validate_seed(seed, client)
                objs = {t: dict(rows) for t, rows in seed.objs.items()}
                since = seed.read_started - STAMP_SLACK
            else:
                objs = client.read_all(pagesize=args.pagesize, workers=args.workers, progress=progress)
            for n in range(1, PASSES + 1):
                moved = client.refresh(objs, since=since if n == 1 else None)
                data = _dump(client, objs, started)
                if not moved:
                    break
                if settled is not None and settled(data):
                    data["settled"] = True  # by findings, while writes went on
                    break
                what = f"since {seed.source}" if seed is not None and n == 1 else "during the read"
                print(f"  pass {n}: {moved} object(s) changed {what}, reading the stamps again", file=sys.stderr)
            else:
                raise BadInput(f"the tree kept changing: {moved} object(s) still moving after {PASSES} passes")
            data["passes"] = n
        _annotate_media(args, client, data, seed)
    except ApiError as exc:
        raise BadInput(str(exc)) from exc
    print(f"read tree {client.tree} in {time.monotonic() - t0:.0f} s, {client.requests} requests",
          file=sys.stderr)
    return data


def _annotate_media(args, client, data, seed):
    if hasattr(args, "download"):  # check and dump; links, cites, fill-places and repos never use it
        data[media.STATUS] = media.annotate(client, data["objects"], seed.media_status if seed else None,
                                            download=args.download, workers=args.workers)


def _validate_seed(seed, client):
    if seed.tree_id != client.tree:
        what = f"a dump of tree {seed.tree_id!r}" if seed.tree_id else "a file that records no tree"
        raise BadInput(f"--from {seed.source}: {what}, but the login is in tree {client.tree!r}")
    if seed.read_started is None:
        raise BadInput(f"--from {seed.source}: says nowhere when it was read "
                       "(no read_started, dumped_at or taken)")
    if seed.read_started_guessed:
        print(f"gwt-check: --from {seed.source} has no read_started; taking its read to have started "
              f"{READ_MARGIN // 60} min before it was written, and reading again what changed since",
              file=sys.stderr)


def load_known(path: str) -> dict[tuple[str, str], str]:
    """A previous `--json` output, or a list of {"check", "key"} objects, each with an optional "reason"."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BadInput(f"--known {path}: {exc}") from exc
    rows = data.get("findings", []) if isinstance(data, dict) else data
    try:
        return {(r["check"], r["key"]): str(r.get("reason") or "") for r in rows}
    except (TypeError, KeyError) as exc:
        raise BadInput(f"--known {path}: every finding needs check and key") from exc


def print_report(report: dict, limit: int) -> None:
    c = report["counts"]
    print("tree: " + ", ".join(f"{v} {k}" for k, v in c.items()))
    if report["scope"] is not None:
        print(f"scope: {report['scope']} objects (duplicates need one side in scope)")
    if report.get("in_flight"):
        print(f"left out: {report['in_flight']} finding(s) seen in one pass only, writes caught halfway")
    unconfirmed = [f for f in report["findings"] if f.get("unconfirmed")]
    if unconfirmed:
        print(f"unconfirmed: {len(unconfirmed)} finding(s) seen only in the last 2 passes while the tree was being "
              "written to; a write caught halfway or a problem made late in the read: run the check again")
    by_check: dict[str, list] = {}
    for f in report["findings"]:
        by_check.setdefault(f["check"], []).append(f)
    for name in CHECKS:
        fs = by_check.get(name, [])
        new = [f for f in fs if not f["known"]]
        if not fs:
            continue
        counts = (f"{len(fs)} found ({len(fs) - len(new)} known)" if name in INFO_CHECKS
                  else f"{len(new)} new, {len(fs) - len(new)} known")
        print(f"\n{'info' if name in INFO_CHECKS else 'FAIL' if new else 'known'} {name}: {counts}  ({CHECKS[name]})")
        for f in [f for f in fs if f["known"] and f.get("reason")][:limit]:
            print(f"  known {f['key']}: {f['reason']}")
        for f in new[:limit]:
            print(f"  {f['key']}" + (f"  [{f['detail']}]" if f["detail"] else ""))
        if len(new) > limit:
            print(f"  ... {len(new) - limit} more (--limit, or --json for all)")
    info = report["info"]
    print(f"\nevents without place: {info['events without place']} (places their citations name: gwt-check fill-places)"
          + (f", {len(info['events without place, in scope'])} in scope" if "events without place, in scope" in info else ""))
    if info.get("dates not read"):
        print(f"dates not read by the dated checks: {info['dates not read']} (another calendar, from/to, dual-dated or free text)")
    if info.get("dup-person-fuzzy skipped, parents differ by name"):
        print(f"dup-person-fuzzy pairs skipped, father and mother differ by name: "
              f"{len(info['dup-person-fuzzy skipped, parents differ by name'])} (listed with --json)")
    media.print_media_info(info)
    if "citations marked unattributed or pending" in info:
        c = info["citations marked unattributed or pending"]
        print(f"citations marked unattributed or pending: {c['says nobody decided']} saying nobody decided yet, "
              f"{c['says candidate or indication']} a candidate or an indication (read them; a marker is the note "
              f"to the next reader)")
    if "unattributed acts" in info:
        print(f"unattributed acts: {info['unattributed acts']} (read them; never link on the name alone)")
    if "sources without repository" in info:
        print(f"sources without repository: {info['sources without repository']} (list them with gwt-check repos --unlinked)")
    if "diff" in report:
        d = report["diff"]
        for k in ("changed", "new"):
            details = ", ".join(f"{len(v)} {t}" for t, v in d[k].items() if v) or "none"
            print(f"{k}: {details}")
        if d["last change"]:
            print(f"last change: {d['last change']['gramps_id']} at {d['last change']['change']}")
    sosa_partial = False
    if "ahnentafel" in report:
        a = report["ahnentafel"]
        if "before" in a:
            print(f"Ahnentafel: {a['before']['numbers']} numbers / {a['before']['people']} people before, "
                  f"{a['after']['numbers']} / {a['after']['people']} after, {len(a['new numbers'])} new numbers")
        else:
            print(f"Ahnentafel: {a['numbers']} numbers, {a['people']} people"
                  + (f" (truncated: {a['truncated']})" if "truncated" in a else ""))
        if a.get('policy') == 'explicit_reciprocal_birth_unique_per_side':
            print('Ahnentafel policy: explicit reciprocal Birth, one candidate per side.')
            blocked = a['blocked_sosa_due_to_competing_birth']
            if blocked:
                sosa_partial = True
                shown = ', '.join(map(str, blocked[:max(1, limit)]))
                if len(blocked) > max(1, limit):
                    shown += ' (more in --json)'
                verb = 'compared' if 'before' in a else 'assigned'
                print(f'Ahnentafel incomplete: competing Birth parents at Sosa {shown}. '
                      f'These sides and their upstream branches were not {verb}; this does not show a loss.')
    for name, count in report.get("ignored", {}).items():
        print(f"ignored {name}: {count} finding(s), not counted (--ignore-check)")
    n = len(report["new"])
    n_info = sum(1 for f in report["findings"] if f["info"] and not f["known"])
    status = 'FAIL' if n else 'PARTIAL' if sosa_partial else 'OK'
    print(f"\n{status}: {n} new finding(s), {len(report['findings']) - n - n_info} known"
          + (f", {n_info} for information only" if n_info else ""))


def mark_known(report_path: str, check_name: str, keys: list[str], reason: str, out: str) -> int:
    """Add findings of a report to a known file, each with the reason it is accepted."""
    if not reason.strip():
        raise BadInput("mark-known needs a --reason: why this is not a problem")
    try:
        with open(report_path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BadInput(f"{report_path}: {exc}") from exc
    found = {f["key"] for f in data.get("findings", []) if f["check"] == check_name}
    missing = [k for k in keys if k not in found]
    if missing:
        raise BadInput(f"not in the report as {check_name}: {missing}")
    rows: list[dict] = []
    if os.path.exists(out):
        try:
            with open(out, encoding="utf-8") as fh:
                loaded = json.load(fh)
            rows = loaded.get("findings", []) if isinstance(loaded, dict) else loaded
            have = {(r["check"], r["key"]) for r in rows}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise BadInput(f"--out {out}: not a known file ({exc})") from exc
    else:
        have = set()
    rows += [{"check": check_name, "key": k, "reason": reason.strip()} for k in keys if (check_name, k) not in have]
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(rows, fh, ensure_ascii=False, indent=1)
    print(f"{out}: {len(rows)} known finding(s)")
    return 0


ANSWERS_SHAPE = 'an object {"date": "YYYY-MM-DD", "answers": {Gramps ID: true or false}}'


def _read_answers(path) -> dict:
    """The saved answers of an earlier run; {} for a new file. A file in any other shape is an error, not a start over."""
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as exc:
        raise BadInput(f"--answers {path}: not readable JSON ({exc})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("answers"), dict):
        raise BadInput(f"--answers {path}: must be {ANSWERS_SHAPE}")
    if data.get("date") != time.strftime("%Y-%m-%d"):
        print(f"warning: --answers {path} was started on {data.get('date')}; the server's living criterion may have changed since, "
              "delete the file to ask again", file=sys.stderr)
    _ANSWER_DATES[path] = data.get("date")
    return data["answers"]


_ANSWER_DATES: dict = {}


def _write_answers(path, answers) -> None:
    doc = {"date": _ANSWER_DATES.setdefault(path, time.strftime("%Y-%m-%d")), "answers": answers}
    try:
        with open(path, "w", encoding="utf-8") as fh:  # skipcq: PTC-W6004 - a file the user named
            json.dump(doc, fh)
    except OSError as exc:
        raise BadInput(f"--answers {path}: cannot write ({exc})") from exc


def _ask_server(server, client: Client, args):
    if args.what == "history":
        return server.history(client, args.limit)
    if args.what == "undo-check":
        return server.can_undo(client, args.transaction)
    if args.what == "relation":
        return server.relation(client, args.handle1, args.handle2, args.all)
    if args.what == "search":
        return server.search(client, args.query, args.limit, args.type)
    tree = load(args.dump)
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no events; use a dump")
    answers = _read_answers(args.answers) if args.answers else None
    save_answers = functools.partial(_write_answers, args.answers, answers) if args.answers else None
    res = server.living_diff(client, list(tree.objs["people"].values()), tree.objs["events"],
                             answers=answers, limit=args.limit, on_batch=save_answers)
    if save_answers:
        save_answers()
    return res


def _command_server(args):
    from . import server
    client = _client(args)
    try:
        res = _ask_server(server, client, args)
    except ApiError as exc:  # a 404 for a handle that is not in the tree, a 403 for a login without the role
        raise BadInput(str(exc)) from exc
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 1 if args.what == "living" and res["server_only"] else 0

def _command_timeline(args):
    from .timeline import timeline
    print(json.dumps(timeline(_client(args), args.handles, args.limit), ensure_ascii=False, indent=1))
    return 0

def _command_selftest(_args):
    from .selftest import selftest
    return selftest(verbose=True)

def _command_mark_known(args):
    return mark_known(args.report, args.check, args.key, args.reason, args.out)

def _command_dump(args):
    only = parse_only(args.only) if args.only else None
    since = parse_since(args.since) if args.since else None
    part = only is not None or since is not None
    if args.input:
        if not part:
            raise BadInput("--input only makes sense with --only or --since")
        source = load(args.input)
        if source.partial or source.subset:
            raise BadInput(f"--input {args.input}: needs a full dump")
        data = {"tree": source.tree_id, "read_started": source.read_started,
                "objects": {t: list(rows.values()) for t, rows in source.objs.items()}}
        if source.read_started:
            data["dumped_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(source.read_started))
    else:
        data = live_dump(args)
    if part:
        data["objects"] = select(data["objects"], only, since)
        data["partial"] = {"only": only, "since": args.since}
        data.pop(media.STATUS, None)
        print("partial dump: " + ", ".join(f"{len(rows)} {t}" for t, rows in data["objects"].items() if rows),
              file=sys.stderr)
    save(data, args.out)
    return 0

def _command_shared_dump(args):
    if args.max_age is None:
        return _command_dump(args)
    return shared_dump.shared(args, _command_dump, read_config(args.config).get("GWT_TREE"))

def _command_links(args):
    from .links import link_report, print_links
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no citation text; use a dump")
    rep = link_report(tree)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_links(rep, args.limit, args.level)
    return 0

def _command_parent_note_conflicts(args):
    from .parent_note_conflicts import parent_note_report
    tree = load(args.tree)
    if tree.partial:
        raise BadInput("parent-note-conflicts necesita un volcado JSON con notas")
    report = parent_note_report(tree)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        for status, count in report["counts"].items():
            print(f"{status}: {count}")
        for row in report["rows"]:
            if row["status"] == "descarte_explicito":
                sides = ", ".join(row["family_ruling_sides"]) or "sin lado determinado por la nota familiar"
                mark = " + marca [wrong link] en el vínculo" if row["child_link_wrong_mark"] else ""
                confirmed = " + marca [confirmed] on the link" if row["child_link_confirmed_mark"] else ""
                print(f"{row['family']} {row['child']}: {sides}{mark}{confirmed}")
        print("Review the mismatch: this check neither proves nor changes any kinship.")
    return 0


def _command_act(args):
    from .act import compare_act, load_act, print_act
    act = load_act(args.actfile)
    tree = load(args.tree)
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no citation text; use a dump")
    rep = compare_act(tree, act, args.person)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_act(rep, args.limit)
    return 0

def _command_act_media(args):
    from .actmedia import media_report, print_media
    rep = media_report(load(args.tree), args.person, args.event)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_media(rep, args.limit)
    return 0

def _command_republican(args):
    from .republican import print_republican, republican_report
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no note text; use a dump")
    rep = republican_report(tree)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_republican(rep)
    return 1 if rep["differs"] or rep["unreadable"] else 0

def _command_public(args):
    from .public import print_public, public_report
    owner, guest = load(args.owner), load(args.guest)
    if owner.partial or guest.partial:
        raise BadInput("a .gramps backup has no private marks or texts; use dumps")
    rep = public_report(owner, guest)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_public(rep, args.limit or len(rep["rows"]))
    return 1 if rep["leaks"] else 0

def _command_component_evidence(args):
    from .component_evidence import component_evidence, print_component_evidence
    rep = component_evidence(load(args.tree), args.root)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_component_evidence(rep, args.limit)
    return 0

def _command_cites(args):
    from .cites import cites_report, print_cites
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no citation pages; use a dump")
    rep = cites_report(tree)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_cites(rep)
    return 0

def _command_cite_gaps(args):
    from .citegaps import print_gaps, propose_citations, write_ops
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no citation text; use a dump")
    rep = propose_citations(tree)
    if args.ops:
        try:
            n = write_ops(rep, args.ops)
        except OSError as exc:
            raise BadInput(f"{args.ops}: {exc} (an existing file is never replaced)") from exc
        print(f"{n} ops written to {args.ops} with an empty ruling; nothing was applied", file=sys.stderr)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_gaps(rep, args.limit)
    return 0

def _new_file(path: str, text: str) -> None:
    try:
        with open(path, "x", encoding="utf-8") as fh:
            fh.write(text)
    except OSError as exc:
        raise BadInput(f"cannot write {path}: {exc}") from exc


def _jsonl(ops: list[dict]) -> str:
    return "".join(json.dumps(op, ensure_ascii=False) + "\n" for op in ops)


def _dumped(path: str) -> Tree:
    tree = load(path)
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup is not enough; use a dump")
    return tree


def _command_tags(args):
    tree = _dumped(args.tree)
    if args.action == "list":
        for name, uses in sorted(bulk.tag_uses(tree).items()):
            print(f"{len(uses)}\t{name}")
        return 0
    if not (args.names and args.out and args.ruling) or (args.action == "merge") != bool(args.into):
        raise BadInput("merge and delete need --from, --out and --ruling; merge also --into, delete never")
    try:
        with open(args.names, encoding="utf-8") as fh:
            names = [line.strip() for line in fh if line.strip()]
    except (OSError, ValueError) as exc:
        raise BadInput(f"--from {args.names}: {exc}") from exc
    ops, trace = bulk.tag_changes(tree, names, args.into, args.ruling)
    if args.trace:
        _new_file(args.trace, "tag\tinto\tkind\tgramps_id\n" + "".join("\t".join(row) + "\n" for row in trace))
    _new_file(args.out, _jsonl(ops))
    print(f"{len(ops)} operations written to {args.out}; nothing changed: dry-run it with gwt-apply {args.out}")
    return 0


def _command_uncited(args):
    if args.mark_estimated and not (args.note and args.ruling):
        raise BadInput("--mark-estimated needs --note and --ruling")
    rows = bulk.uncited(_dumped(args.tree))
    print("event\ttype\tdate\tmarkable")
    for row in rows:
        print(f"{row['event']}\t{row['type']}\t{row['date']}\t{'yes' if row['markable'] else 'no'}")
    if args.mark_estimated:
        ops = bulk.estimate_changes(rows, args.note, args.ruling)
        _new_file(args.mark_estimated, _jsonl(ops))
        print(f"{len(ops) // 2} of {len(rows)} events in {args.mark_estimated}; the rest already carry a quality "
              "or a date that cannot be written back", file=sys.stderr)
    return 0


def _command_fill_places(args):
    from .fill import print_places, propose_places, write_ops
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no citation text; use a dump")
    rep = propose_places(tree)
    if args.ops:
        try:
            n = write_ops(rep, args.ops)
        except OSError as exc:
            raise BadInput(f"{args.ops}: {exc} (an existing file is never replaced)") from exc
        print(f"{n} ops written to {args.ops} with an empty ruling; nothing was applied", file=sys.stderr)
    if args.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
    else:
        print_places(rep, args.limit)
    return 0

def _command_insight(args):
    from .insight import SECTIONS, dumps, insight, print_insight
    only = set(args.only.split(",")) if args.only else None
    if only and only - set(SECTIONS):
        raise BadInput(f"unknown section: {', '.join(sorted(only - set(SECTIONS)))}")
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no details; use a dump")
    rep = insight(tree, only)
    if args.json:
        print(dumps(rep))
    else:
        print_insight(rep, args.limit)
    return 0

def _repository_suggestions(args, tree):
    from .repos import print_suggestions, suggest_links, write_link_ops
    rep = suggest_links(tree)
    if args.ops:
        try:
            n = write_link_ops(rep, args.ops)
        except OSError as exc:
            raise BadInput(f"{args.ops}: {exc} (an existing file is never replaced)") from exc
        print(f"{n} ops written to {args.ops} with an empty ruling; nothing was applied", file=sys.stderr)
    if args.json:
        json.dump(rep, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        print_suggestions(rep, args.limit)
    return 0


def _command_repos(args):
    from .repos import print_repository_report, repository_report
    if args.classify and (args.name or args.rtype or args.unlinked):
        raise BadInput("--classify stands alone; it takes no --name, --type or --unlinked")
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no repository details; use a dump")
    if args.classify and args.suggest:
        raise BadInput("--classify and --suggest are two different reports; pick one")
    if args.classify:
        from .repos import classify_repositories, print_classification
        rep = classify_repositories(tree)
        if args.json:
            json.dump(rep, sys.stdout, ensure_ascii=False, indent=1)
            print()
        else:
            print_classification(rep, args.limit)
        return 0
    if args.suggest:
        return _repository_suggestions(args, tree)
    if args.ops:
        raise BadInput("--ops goes with --suggest")
    rep = repository_report(tree, name=args.name, rtype=args.rtype)
    if args.json:
        json.dump(rep, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        print_repository_report(rep, unlinked=args.unlinked, limit=args.limit)
    return 0

from .components import command as _command_components

def _command_find(args):
    from .person import find, print_find
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no event details; use a dump")
    rows = find(tree, args.term, args.limit)
    if args.json:
        json.dump(rows, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        print_find(rows)
    return 0 if rows else 1


def _command_show(args):
    from .person import locators, print_locators, print_show, show
    tree = load(args.tree) if args.tree else Tree(live_dump(args)["objects"], source="live tree")
    if tree.partial:
        raise BadInput(f"{tree.source}: a .gramps backup has no event details; use a dump")
    if args.locators:
        rec = locators(tree, args.gramps_id)
    else:
        rec = show(tree, args.gramps_id, include_cites=args.cites)
    if rec is None:
        print(f"no person {args.gramps_id}", file=sys.stderr)
        return 1
    if args.json:
        json.dump(rec, sys.stdout, ensure_ascii=False, indent=1)
        print()
    elif args.locators:
        print_locators(rec)
    else:
        print_show(rec)
    return 0


COMMAND_HANDLERS = {
    'find': _command_find,
    'show': _command_show,
    'component-review': _command_components,
    'component-evidence': _command_component_evidence,
    'server': _command_server,
    'timeline': _command_timeline,
    'selftest': _command_selftest,
    'mark-known': _command_mark_known,
    'dump': _command_shared_dump,
    'links': _command_links,
    'parent-note-conflicts': _command_parent_note_conflicts,
    'act': _command_act,
    'act-media': _command_act_media,
    'republican': _command_republican,
    'public': _command_public,
    'cites': _command_cites,
    'cite-gaps': _command_cite_gaps,
    'evidence-conflicts': _command_evidence_conflicts,
    'fill-places': _command_fill_places,
    'tags': _command_tags,
    'uncited': _command_uncited,
    'insight': _command_insight,
    'repos': _command_repos,
}


def _dump_stamp(tree: Tree) -> str:
    if tree.read_started is None:
        return "gwt-check: dump date unknown (no read_started, dumped_at or taken): it may be out of date"
    hours = (time.time() - tree.read_started) / 3600
    approx = "about " if tree.read_started_guessed else ""
    when = time.strftime("%Y-%m-%d %H:%M:%S%z", time.localtime(tree.read_started))
    return f"gwt-check: dump read {approx}{when} ({hours:.1f} h ago)"


def _require_fresh(args, tree: Tree) -> None:
    """Refuse to check a dump older than the last write of its tree; needs a login."""
    if tree.read_started is None:
        raise BadInput("--fresh: the dump says nowhere when it was read; dump again: gwt-check dump NEW.json.gz")
    client = _client(args)
    if tree.tree_id and tree.tree_id != client.tree:
        raise BadInput(f"--fresh: the dump is of tree {tree.tree_id!r} and the login is in {client.tree!r}")
    try:
        last = server.newer_write(client, tree.read_started)
    except ApiError as exc:
        raise BadInput(f"--fresh: could not ask for the last write: {exc}") from exc
    if last:
        when = time.strftime("%Y-%m-%d %H:%M:%S%z", time.localtime(last["timestamp"]))
        raise BadInput(f"--fresh: the tree was written after this dump was read (transaction {last['id']} at {when}); "
                       "nothing was checked. Dump again: gwt-check dump NEW.json.gz --config ...")


def _load_whole(path: str) -> Tree:
    """A dump that `check` may run on: on a part of the tree, links that leave it would read as broken."""
    tree = load(path)
    if tree.subset:
        raise BadInput(f"{path}: a partial dump (gwt-check dump --only/--since); check needs a full one")
    return tree


def _known_and_seed(args):
    known = load_known(args.known) if args.known else None
    seed = None
    if args.from_tree:
        if args.tree or args.live:
            raise BadInput("--from refreshes a saved tree from the live one; it takes no TREE and no --live")
        seed = _load_whole(args.from_tree)
        if seed.partial:
            raise BadInput(f"--from {args.from_tree}: a .gramps backup has no objects to start from; use a dump")
    base = _load_whole(args.baseline) if args.baseline else seed if seed is not None and not args.known else None
    if base is not None:
        if base.partial:
            raise BadInput(f"{args.baseline or args.from_tree}: a .gramps backup has no objects to check; "
                           "--baseline needs a dump")
        old = check(base)["findings"]
        known = {**{(f["check"], f["key"]): "" for f in old}, **(known or {})}
    return known, seed


def _filter_settled_report(args, data, report, seen, persistent):
    if not args.tree and "passes" in data:
        report["passes"] = data["passes"]
        if data.get("settled"):
            unconfirmed = (seen[-1] & seen[-2]) - seen[-3]
            keep = lambda fs: [f for f in fs if f["info"] or f["check"] in media.AFTER_READ  # noqa: E731
                               or (f["check"], f["key"]) in persistent[-1] | unconfirmed]
            report["in_flight"] = len(report["findings"]) - len(keep(report["findings"]))
            report["findings"], report["new"] = keep(report["findings"]), keep(report["new"])
            for f in report["findings"]:
                if (f["check"], f["key"]) in unconfirmed:
                    f["unconfirmed"] = True


def _print_check_report(args, report):
    if args.json == "-":
        json.dump(report, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        if args.json:
            try:
                with open(args.json, "w", encoding="utf-8") as fh:
                    json.dump(report, fh, ensure_ascii=False, indent=1)
            except (OSError, ValueError) as exc:
                print(f"gwt-check: could not write JSON report to {args.json!r}: {exc}", file=sys.stderr)
                return 2
        print_report(report, args.limit)
        print(f"read {report['seconds']['read']} s, checks {report['seconds']['check']} s")
    return 1 if report["new"] else 0


def _nonnegative_check_limit(value: str) -> int:
    limit = int(value)
    if limit < 0:
        raise argparse.ArgumentTypeError("expected a non-negative integer")
    return limit


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    from . import documents, dossier, surname_audit, wedding_baptism
    if argv[:1] == ["documentos"] and documents.private_requested(argv[1:]):
        return documents.private_main(argv[1:])
    if argv[:1] == ["apellidos-directos"] and documents.private_requested(argv[1:]):
        return surname_audit.private_main(argv[1:])
    ap = argparse.ArgumentParser(prog="gwt-check", description="Read-only checks of a whole Gramps Web tree.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def live_opts(p):
        p.add_argument("--config", help="KEY=VALUE file with GWT_URL, GWT_USERNAME and GWT_PASSWORD (or GWT_TOKEN), GWT_TREE")
        p.add_argument("--pagesize", type=int, default=1000, help="objects per request (default 1000)")
        p.add_argument("--workers", type=int, default=4, help="requests in flight at once (default 4)")
        p.add_argument("--live", action="store_true",
                       help="the old strict read: stop when the tree changes mid-read instead of reading again what moved")

    documents.arguments(sub.add_parser("documentos", help="offline inventory of vital document gaps",
                                       description=documents.__doc__))
    dossier.arguments(sub.add_parser("ficha", help="private offline profiles, relationships and vital act status"))
    wedding_baptism.arguments(sub.add_parser("cruza-boda-bautismo", help="private offline marriage and baptism index comparison"))

    surname_audit.arguments(sub.add_parser("apellidos-directos", allow_abbrev=False,
                                           help="private offline direct surname audit"))

    p = sub.add_parser("component-review", help="offline component and evidence review; never a deletion plan")
    p.add_argument("tree", help="full saved JSON dump, no live requests")
    p.add_argument("--root", required=True, help="exact Gramps person ID; no largest-component fallback")
    p.add_argument("--holds", help="reviewer hold manifest bound to the tree fingerprint")
    p.add_argument("--bridge-audit", action="store_true", help="private overview and queue for separate family components")
    p.add_argument("--bridges", help="optional reviewed bridges JSON bound to this dump and root")

    p = sub.add_parser("dump", help="save the live tree to a JSON file (.gz to compress)")
    p.add_argument("out")
    p.add_argument("--only", metavar="IDS",
                   help="partial dump: these Gramps IDs (comma or space separated, or @FILE), the families of those "
                        "people, their members and everything they cite")
    p.add_argument("--since", metavar="DATE",
                   help="partial dump: the objects changed on or after DATE (YYYY-MM-DD), with their context")
    p.add_argument("--input", metavar="DUMP", help="cut the part from a full dump on disk instead of the live tree")
    p.add_argument("--download", action="store_true", help="also measure every image's thumbnail (needs Pillow)")
    p.add_argument("--max-age", type=int, metavar="MINUTES",
                   help="shared dump: keep OUT if it was read at most this many minutes ago, else read and replace it")
    live_opts(p)

    p = sub.add_parser("check", help="run every check on a dump, or on the live tree",
                       description="Read-only checks, including date-modifier-note: opposite before/after "
                                   "assertions at the same boundary in event dates and event/citation notes. "
                                   "No exact dates inferred or corrections made.")
    p.add_argument("tree", nargs="?", help="dump file or gwt-apply snapshot; without it the live tree is read")
    p.add_argument("--since", help="earlier dump, gwt-apply snapshot or .gramps backup: diff, and new objects are the scope")
    p.add_argument("--tag", help="scope is the objects carrying this tag (a run tag)")
    p.add_argument("--root", help="Gramps ID of the Ahnentafel root; with --since, numbers lost or changed fail")
    p.add_argument("--birth-conservative", action="store_true",
                   help="compare Sosa by explicit reciprocal Birth, skipping competing sides (offline JSON only)")
    p.add_argument("--known", help="earlier --json output (or list of {check, key}) to accept as known")
    p.add_argument("--baseline", help="earlier dump: its own findings count as known, so only what is new since then fails")
    p.add_argument("--ignore-check", action="append", default=[], metavar="NAME",
                   help="leave a whole check out of the exit code (repeatable); the report still counts it")
    p.add_argument("--json", help="write the full report as JSON to this file (- for stdout)")
    p.add_argument("--save-dump", help="keep the live dump in this file")
    p.add_argument("--fresh", action="store_true",
                   help="with a dump: ask the server (--config) for its last write and refuse the dump if it is older")
    p.add_argument("--from", dest="from_tree", metavar="OLD",
                   help="a dump or gwt-apply snapshot of this tree: start from it and read again only what changed "
                        "since, instead of the whole tree; implies --baseline OLD unless --baseline or --known is given")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="findings printed per check (non-negative, default 30)")
    p.add_argument("--download", action="store_true",
                   help="read every image's thumbnail for media-tiny, media-uniform and media-dup-page (live tree, needs Pillow)")
    live_opts(p)

    p = sub.add_parser("mark-known", help="accept findings of a report as known, with the reason, in a known file")
    p.add_argument("report", help="a --json report")
    p.add_argument("--check", required=True, help="the check the findings belong to")
    p.add_argument("--key", action="append", required=True, help="the finding key (repeatable)")
    p.add_argument("--reason", required=True, help="why this is not a problem, e.g. father and son, same name")
    p.add_argument("--out", required=True, help="the known file to create or add to")
    p = sub.add_parser("repos", help="find repositories by name or type; list unlinked sources and repositories")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--name", help="part of a repository's name (compared like people's names)")
    p.add_argument("--type", dest="rtype", help="repository type, e.g. Archive")
    p.add_argument("--unlinked", action="store_true", help="also list sources with no repository and repositories no source lists")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="sources listed with --unlinked, --suggest or --classify (default 30)")
    p.add_argument("--suggest", action="store_true", help="instead of the list: for each source with no repository, the one repository its publication info starts with; proposals only")
    p.add_argument("--ops", metavar="FILE", help="with --suggest, also write the proposals to a new file as gwt-apply link_repository ops with an empty ruling")
    p.add_argument("--classify", action="store_true", help="instead of the list: sort the sources with no repository by what their own text names (a repository the tree has, another institution, nothing)")
    live_opts(p)

    p = sub.add_parser("find", help="people by surname, name or Gramps ID, with accents and old spellings folded; reads a dump, changes nothing")
    p.add_argument("term", help="a surname, a first name and surname, or a Gramps ID")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="people listed (default 30)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    live_opts(p)

    p = sub.add_parser("show", help="one person with parents, spouses, children, events, citations and notes; reads a dump, changes nothing")
    p.add_argument("gramps_id", help="the person's Gramps ID")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    cites_mode = p.add_mutually_exclusive_group()
    cites_mode.add_argument("--cites", action="store_true", help="also print each citation: id, source title and page")
    cites_mode.add_argument("--locators", action="store_true",
                            help="print only citation locators: public citation and source ids are kept even "
                                 "without a valid page; the page appears only when it is one strict locator. "
                                 "Private records and links never appear. The output alone is not cleared for sharing")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    live_opts(p)

    p = sub.add_parser("tags", help="list tags, or write the change list that merges or deletes many; reads a dump")
    p.add_argument("action", choices=("list", "merge", "delete"))
    p.add_argument("tree", help="dump file")
    p.add_argument("--from", dest="names", metavar="FILE", help="merge and delete: tag names, one per line")
    p.add_argument("--into", help="merge: the tag that stays")
    p.add_argument("--out", help="merge and delete: the gwt-apply change list to write (new file)")
    p.add_argument("--trace", help="merge and delete: TSV of tag, new tag, kind and Gramps ID of every change (new file)")
    p.add_argument("--ruling", help="merge and delete: the decision the changes come from")

    p = sub.add_parser("uncited", help="events with a date and no citation; optionally the change list that marks them estimated")
    p.add_argument("tree", help="dump file")
    p.add_argument("--mark-estimated", metavar="OUT", help="write the gwt-apply change list (new file); applies nothing")
    p.add_argument("--note", help="with --mark-estimated: the note that says where the dates come from")
    p.add_argument("--ruling", help="with --mark-estimated: the decision the changes come from")

    p = sub.add_parser("fill-places", help="for each event with no place, the place its own citations name, with the quote; proposals only")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--ops", metavar="FILE", help="also write the proposals to a new file as gwt-apply update_event ops with an empty ruling")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="proposals printed (default 30)")
    live_opts(p)

    p = sub.add_parser("links", help="which parent links have a record whose text names both parents; a report that changes nothing")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--level", choices=(*LEVELS, "flagged"), metavar="LEVEL",
                   help="list only the rows of this level (a level's full name, or 'flagged')")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="rows printed (default 30)")
    live_opts(p)

    p = sub.add_parser("parent-note-conflicts", help="explicit Birth labels and scoped discard notes; offline")
    p.add_argument("tree", help="JSON dump with notes; there is no live mode")
    p.add_argument("--json", action="store_true", help="prints the result as JSON")

    p = sub.add_parser("component-evidence", help="citations, notes and media that two unconnected family groups share; a report that changes nothing")
    p.add_argument("tree", help="dump file (gwt-check dump, or check --save-dump)")
    p.add_argument("--root", help="Gramps ID whose family group is the main one (default: the largest)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="rows printed (default 30)")

    p = sub.add_parser("act", help="set one transcribed act beside the tree: same date, place, parents, cited or not; a report that changes nothing")
    p.add_argument("actfile", help="JSON file with the act: kind, date, place, reference, subject, father, mother or spouse")
    p.add_argument("tree", help="dump file (gwt-check dump, or check --save-dump): one act is not worth a whole live read")
    p.add_argument("--person", metavar="GRAMPS_ID", help="the tree person the act is about; without it the act's name is searched")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="people printed (default 30)")

    p = sub.add_parser("act-media", help="media on a person's events (event, citation, person, source kept apart), transcription notes and a file name proposal; a report that changes nothing, renames nothing")
    p.add_argument("tree", help="dump file or gwt-apply snapshot (local, read only; the live tree is never read)")
    p.add_argument("--person", action="append", required=True, metavar="GRAMPS_ID", help="a cited person (repeatable); nothing is searched by name")
    p.add_argument("--event", action="append", metavar="GRAMPS_ID", help="only this own event of the named persons (repeatable); default: all their own events")
    p.add_argument("--json", action="store_true", help="print the result as JSON, with the exact object references")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="person/event rows printed (default 30)")

    p = sub.add_parser("cites", help="events cited by another kind of act or a marginal mention; a report, never fails")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    live_opts(p)

    p = sub.add_parser("evidence-conflicts", help="compare read evidence from a local JSON packet")
    p.add_argument("packet", help="local version-1 evidence packet; no live reads")
    p.add_argument("--private-report", metavar="FILE", help="write details to a new private file (mode 0600)")

    p = sub.add_parser("cite-gaps", help="events with no citation whose owner has a citation that writes their date; proposals only")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--ops", metavar="FILE", help="also write the proposals to a new file as gwt-apply attach_existing ops with an empty ruling")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="proposals printed (default 30)")
    live_opts(p)

    p = sub.add_parser("republican", help="recompute the Republican-to-Gregorian conversions written in notes; exits 1 when one differs")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    live_opts(p)

    p = sub.add_parser("insight", help="read-only reading aid: what citation and note texts say (possible mismatches, conflict notes, witnesses); proves nothing")
    p.add_argument("tree", nargs="?", help="dump file; without it the live tree is read")
    p.add_argument("--only", help="comma-separated sections: citations, discrepancies, witnesses")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=15, help="lines printed per section (default 15)")
    live_opts(p)

    sub.add_parser("selftest", help="plant every error kind in a synthetic tree and prove each check fires")

    p = sub.add_parser("public", help="what a guest still sees: two dumps of one tree, owner and guest; exits 1 when something leaks")
    p.add_argument("owner", help="dump read with an owner login")
    p.add_argument("guest", help="dump read with a guest login (same tree)")
    p.add_argument("--json", action="store_true", help="print the result as JSON")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=30, help="findings printed (default 30, 0 for all)")

    p = sub.add_parser("server", help="ask the server itself, read-only: history, relation, search, living")
    ss = p.add_subparsers(dest="what", required=True)
    q = ss.add_parser("history", help="the newest transactions: id, time, user, number of changes")
    q.add_argument("--limit", type=_nonnegative_check_limit, default=20)
    q = ss.add_parser("undo-check", help="ask whether one transaction could be undone without a conflict (never undoes)")
    q.add_argument("transaction", type=int)
    q = ss.add_parser("relation", help="how one person is related to another, by handle")
    q.add_argument("handle1")
    q.add_argument("handle2")
    q.add_argument("--all", action="store_true", help="every path, not only the closest")
    q = ss.add_parser("search", help="full-text search: object type, Gramps ID and score, never the text")
    q.add_argument("query")
    q.add_argument("--limit", type=_nonnegative_check_limit, default=10)
    q.add_argument("--type", help="restrict to one object type, e.g. note")
    q = ss.add_parser("living", help="where the server and possibly_living disagree about who is alive (Gramps IDs only)")
    q.add_argument("dump", help="a dump of the same tree")
    q.add_argument("--answers", help="a JSON file of saved server answers: only people missing from it are asked, and new answers are merged in")
    q.add_argument("--limit", type=_nonnegative_check_limit, help="ask at most this many new people this run")
    for q in ss.choices.values():
        q.add_argument("--config", help="KEY=VALUE file with GWT_URL, GWT_USERNAME and GWT_PASSWORD (or GWT_TOKEN), GWT_TREE")

    p = sub.add_parser("timeline", help="the events of people in date order, as the server lists them; Gramps IDs, types and dates only")
    p.add_argument("handles", nargs="+", help="person handles")
    p.add_argument("--limit", type=_nonnegative_check_limit, default=200)
    p.add_argument("--config", help="KEY=VALUE file with GWT_URL, GWT_USERNAME and GWT_PASSWORD (or GWT_TOKEN), GWT_TREE")

    args = ap.parse_args(argv)
    if args.cmd == "documentos":
        return documents.run(args)
    if args.cmd == "ficha":
        return dossier.run(args)
    if args.cmd == "cruza-boda-bautismo":
        return wedding_baptism.run(args)
    if args.cmd == "apellidos-directos":
        return surname_audit.command(args)
    try:
        handler = COMMAND_HANDLERS.get(args.cmd)
        if handler is not None:
            return handler(args)
        if args.birth_conservative and (not args.tree or not args.root or args.from_tree or args.live):
            raise BadInput('--birth-conservative requires a saved complete JSON dump and --root')
        check_names(set(args.ignore_check))  # before a dump that can take minutes
        if args.download and args.tree:
            raise BadInput("--download reads the thumbnails from the live tree; it takes no TREE (save one with "
                           "gwt-check dump --download)")
        t0 = time.monotonic()
        known, seed = _known_and_seed(args)
        since = _load_whole(args.since) if args.since else None
        if args.fresh and not args.tree:
            raise BadInput("--fresh checks a saved dump against the server; without TREE the tree is read live")
        run = lambda tree: check(tree, since=since, tag=args.tag, root=args.root, known=known,  # noqa: E731
                                 ignore=set(args.ignore_check), birth_conservative=args.birth_conservative)
        if args.tree:
            tree = _load_whole(args.tree)
            print(_dump_stamp(tree), file=sys.stderr)
            if args.fresh:
                _require_fresh(args, tree)
        else:
            # While something writes, a pass can catch it halfway: a note made and not yet attached is an orphan for
            # a moment. A pass reads the types one after another, so one such write can show in two passes in a
            # row, never in three. Confirmed is what three passes in a row found, and the read is settled once
            # that stops changing. What only the last two passes found may be a write caught halfway or a real
            # problem made late in the read: it is reported, marked unconfirmed. What only one pass found is not.
            seen: list[set] = []
            persistent: list[set] = []

            def settled(data):
                # info findings never fail the run, so a satellite that comes and goes mid-write must not keep it reading
                seen.append({(f["check"], f["key"]) for f in run(Tree(data["objects"]))["findings"] if not f["info"]})
                if len(seen) >= SEEN_IN:
                    persistent.append(set.intersection(*seen[-SEEN_IN:]))
                return len(persistent) >= 2 and persistent[-1] == persistent[-2]

            data = live_dump(args, settled, seed)
            if args.save_dump:
                save(data, args.save_dump)
            tree = Tree(data["objects"], source="live tree", media_status=data.get(media.STATUS))
        t1 = time.monotonic()
        report = run(tree)
        if not args.tree:
            _filter_settled_report(args, data, report, seen, persistent)
        report["seconds"] = {"read": round(t1 - t0, 1), "check": round(time.monotonic() - t1, 1)}
    except BadInput as exc:
        print(f"gwt-check: {exc}", file=sys.stderr)
        return 2
    return _print_check_report(args, report)


if __name__ == "__main__":
    sys.exit(main())
