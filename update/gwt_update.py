"""gwt-update: put the toolkit a lane runs on the current main, in one command, and say which version it is.

A lane that starts its work with `gwt-update` stops depending on somebody sending the order: it pulls main
fast-forward only, refuses to touch a checkout with local changes, works offline (it says so and carries on), and
prints the version in the same form the tools report (`0+checkout+g<sha>`). Nothing here reads or writes a tree.

`--stamp` writes the commit it landed on to a small shared file so the other lanes can compare at their start
(`--check`), which is how a lane finds out that main moved without asking anyone.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

STAMP_NAME = "main.sha"  # under the state dir: one line, the commit and when it was written


def state_dir() -> Path:
    """$XDG_STATE_HOME, or ~/.local/state when it is unset or not an absolute path (the XDG rule)."""
    env = os.environ.get("XDG_STATE_HOME", "")
    return Path(env) if os.path.isabs(env) else Path.home() / ".local" / "state"


def stamp_path() -> Path:
    return state_dir() / "gwt" / STAMP_NAME


def repo_root(start: Path | None = None) -> Path | None:
    """The checkout this tool runs from: the git directory above the package, or the folder asked for."""
    here = (start or Path(__file__).resolve().parent)
    try:
        out = subprocess.run(["git", "-C", str(here), "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return Path(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip() else None


def _git(repo: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
    """Run git. A timeout, a killed process or no git binary is a failed run, not an exception to raise: a hung
    network is the ordinary way a lane finds itself offline, and it must end in "offline", not in a traceback."""
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"git {args[0] if args else ''} did not answer in {timeout}s")
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(args, 127, "", f"git {args[0] if args else ''} failed: {exc}")


def head(repo: Path) -> str:
    out = _git(repo, "rev-parse", "HEAD")
    return out.stdout.strip() if out.returncode == 0 else ""


def version(repo: Path) -> str:
    """The version in the standard form: the installed distribution, else the checkout and its commit."""
    out = _git(repo, "rev-parse", "--short", "HEAD")
    short = out.stdout.strip() if out.returncode == 0 else ""
    try:
        from importlib.metadata import PackageNotFoundError, version as dist_version
        for dist in ("gramps-web-toolkit", "gwt-apply"):
            try:
                return dist_version(dist)
            except PackageNotFoundError:
                pass
    except Exception:  # no metadata module, or a broken one: the checkout answer is still true
        pass
    return "0+checkout" + (f"+g{short}" if short else "")


def dirty(repo: Path) -> bool:
    """Anything uncommitted that a fast-forward could collide with. The lock file of a running apply is not it."""
    out = _git(repo, "status", "--porcelain", "--untracked-files=no")
    return bool(out.stdout.strip())


def fetch(repo: Path, branch: str, timeout: int = 60) -> tuple[bool, str]:
    """Fetch `branch`; (False, reason) when there is no network or no origin, which is not an error for a lane."""
    out = _git(repo, "fetch", "--quiet", "origin", branch, timeout=timeout)
    if out.returncode == 0:
        return True, ""
    reason = (out.stderr or out.stdout).strip().splitlines()
    return False, reason[-1] if reason else "fetch failed"


def behind(repo: Path, branch: str) -> tuple[int, int]:
    """(behind, ahead) of HEAD against origin/<branch>."""
    out = _git(repo, "rev-list", "--left-right", "--count", f"HEAD...origin/{branch}")
    if out.returncode != 0:
        return 0, 0
    parts = out.stdout.split()
    # `--left-right --count HEAD...origin/main` prints "<only in HEAD> <only in origin>": ahead first
    ahead, behind_ = (int(parts[0]), int(parts[1])) if len(parts) == 2 else (0, 0)
    return behind_, ahead


def relation(repo: Path, other: str) -> str:
    """How HEAD stands against `other`: same, ahead (HEAD carries commits it lacks), behind, unrelated, or unknown
    when this checkout does not hold that commit. "Ahead" matters: a lane told it is behind runs an update it does
    not need and meets the refusal that protects its own commits."""
    here = head(repo)
    if not here or not other:
        return "unknown"
    if here == other:
        return "same"
    if _git(repo, "cat-file", "-e", f"{other}^{{commit}}").returncode != 0:
        return "unknown"
    if _git(repo, "merge-base", "--is-ancestor", other, "HEAD").returncode == 0:
        return "ahead"
    if _git(repo, "merge-base", "--is-ancestor", "HEAD", other).returncode == 0:
        return "behind"
    return "unrelated"


def commits_between(repo: Path, older: str, newer: str) -> int:
    out = _git(repo, "rev-list", "--count", f"{older}..{newer}")
    return int(out.stdout.strip()) if out.returncode == 0 and out.stdout.strip().isdigit() else 0


def write_stamp(commit: str, repo: Path | None = None) -> Path:
    path = stamp_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{commit} {int(time.time())} {repo or ''}\n".replace("  ", " "), encoding="utf-8")
    return path


def read_stamp() -> tuple[str, int] | None:
    try:
        line = stamp_path().read_text(encoding="utf-8").split()
    except OSError:
        return None
    return (line[0], int(line[1])) if len(line) >= 2 and line[1].isdigit() else None


def _check_lines(report: dict, rel: str, branch: str) -> list[str]:
    """What --check prints: where the checkout stands, and against what."""
    version, stamped = report["version"], report.get("stamped") or ""
    lines = []
    if report.get("fetch"):
        lines.append(f"gwt-update: the fetch failed ({report['fetch']}), so this compares with the stamp")
    if report.get("source") == "origin":
        upstream = (report.get("origin") or "")[:8]
        if rel == "same":
            lines.append(f"gwt-update: {version} is origin/{branch} as just fetched")
        elif rel == "ahead":
            lines.append(f"gwt-update: {version} is ahead of origin/{branch} {upstream}: this checkout has commits "
                         f"that main does not, so there is nothing to fetch for it")
        elif rel == "behind":
            lines.append(f"gwt-update: {version} is behind origin/{branch} {upstream} by "
                         f"{report.get('behind', 0)} commit(s); run gwt-update")
        elif rel == "unrelated":
            lines.append(f"gwt-update: {version} and origin/{branch} {upstream} share no history")
        else:
            lines.append(f"gwt-update: origin/{branch} could not be read in this checkout")
    elif not stamped:
        lines.append(f"gwt-update: no stamped main yet; this checkout is {version}")
    elif rel == "same":
        lines.append(f"gwt-update: {version} is the stamped main")
    elif rel == "ahead":
        lines.append(f"gwt-update: {version} is ahead of the stamped main {stamped[:8]}: this checkout has commits "
                     f"that main does not, so there is nothing to fetch for it")
    elif rel == "behind":
        lines.append(f"gwt-update: {version} is behind the stamped main {stamped[:8]} by {report.get('behind', 0)} "
                     f"commit(s); run gwt-update")
    elif rel == "unrelated":
        lines.append(f"gwt-update: {version} and the stamped main {stamped[:8]} share no history; that stamp belongs "
                     f"to another checkout")
    else:
        lines.append(f"gwt-update: the stamped main {stamped[:8]} is not in this checkout; run gwt-update to fetch it")
    return lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="gwt-update", description=__doc__.splitlines()[0])
    ap.add_argument("--repo", help="the checkout to update (default: the one this tool runs from)")
    ap.add_argument("--branch", default="main", help="branch to follow (default: main)")
    ap.add_argument("--check", action="store_true",
                    help="only say where this checkout stands against the stamped main; never writes (with --fetch "
                         "it fetches first and compares with origin/<branch>)")
    ap.add_argument("--fetch", action="store_true",
                    help="with --check, fetch first and compare with origin/<branch> instead of the stamp")
    ap.add_argument("--stamp", action="store_true", help="after updating, write the commit to the shared file")
    ap.add_argument("--offline", action="store_true", help="skip the fetch: report where the checkout is")
    ap.add_argument("--json", action="store_true", help="one JSON object on stdout")
    args = ap.parse_args(argv)

    repo = Path(args.repo).resolve() if args.repo else repo_root()
    if repo is None or not (repo / ".git").exists():
        print("gwt-update: no git checkout found; pass --repo PATH", file=sys.stderr)
        return 2
    report: dict = {"repo": str(repo), "branch": args.branch, "before": head(repo), "version": version(repo)}
    stamped = read_stamp()
    report["stamped"] = stamped[0] if stamped else None

    if args.check:
        rel = relation(repo, report["stamped"] or "")
        report.update(action="check", up_to_date=rel == "same", relation=rel, source="stamp")
        if args.fetch:  # si main se movio lo sabe origin, y un fetch lo trae a esta caja: el sello no cruza cajas
            fetched, why = (False, "offline") if args.offline else fetch(repo, args.branch)
            if fetched:
                upstream = _git(repo, "rev-parse", f"origin/{args.branch}").stdout.strip()
                if upstream:
                    rel = relation(repo, upstream)
                    report.update(source="origin", origin=upstream, relation=rel, up_to_date=rel == "same")
            else:
                report["fetch"] = why
        against = report["origin"] if report["source"] == "origin" else (report["stamped"] or "")
        if rel == "behind" and against:
            report["behind"] = commits_between(repo, report["before"], against)
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            for line in _check_lines(report, rel, args.branch):
                print(line)
        return 0

    if dirty(repo):
        print(f"gwt-update: {repo} has uncommitted changes; commit or stash them first, nothing was touched",
              file=sys.stderr)
        return 1
    fetched, why = (False, "offline") if args.offline else fetch(repo, args.branch)
    if not fetched:
        report.update(action="offline", reason=why)
        note = ""
        if args.stamp:  # sin red solo se marca lo que ya se sabia main: lo que trajo el ultimo fetch
            upstream = _git(repo, "rev-parse", f"origin/{args.branch}").stdout.strip()
            known_main = bool(upstream) and upstream == report["before"]
            report["stamp"] = str(write_stamp(report["before"], repo)) if known_main else None
            note = (f"; stamped {report['before'][:8]}" if known_main
                    else f"; nothing stamped: HEAD is not origin/{args.branch} as last fetched")
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print(f"gwt-update: {why}: staying on {report['version']} (nothing was fetched{note})")
        return 0
    n_behind, n_ahead = behind(repo, args.branch)
    if n_ahead:
        print(f"gwt-update: this checkout has {n_ahead} commit(s) origin/{args.branch} does not; a fast-forward would "
              f"lose them, so nothing was touched", file=sys.stderr)
        return 1
    if n_behind:
        out = _git(repo, "merge", "--ff-only", f"origin/{args.branch}")
        if out.returncode != 0:
            print(f"gwt-update: fast-forward refused: {(out.stderr or out.stdout).strip()}", file=sys.stderr)
            return 1
        report.update(action="updated", commits=n_behind)
    else:
        report.update(action="up-to-date", commits=0)
    report["after"] = head(repo)
    report["version"] = version(repo)
    if args.stamp:
        report["stamp"] = str(write_stamp(report["after"], repo))
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    elif report["action"] == "updated":
        print(f"gwt-update: {report['before'][:8]} -> {report['after'][:8]} ({report['commits']} commit(s)); "
              f"now {report['version']}")
    else:
        print(f"gwt-update: already on {report['version']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
