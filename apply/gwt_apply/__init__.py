"""gwt-apply: a deterministic change-list applier for Gramps Web."""

__version__ = "0.1.0"


def version() -> str:
    """The installed version: the whole toolkit's package first, then this tool's own, else a checkout."""
    from importlib.metadata import PackageNotFoundError, version as dist_version

    for dist in ("gramps-web-toolkit", "gwt-apply"):
        try:
            return dist_version(dist)
        except PackageNotFoundError:
            pass
    return "0+checkout" + _checkout_head()


def _checkout_head() -> str:
    """The commit a source checkout is on, so an agent running from a clone can answer which version it has.

    `0+checkout` alone says nothing: two agents on two different commits report the same string. The head is read
    from the git directory above the package; a copy without one (unpacked tarball, a vendored folder) says nothing
    extra rather than guessing."""
    import subprocess
    from pathlib import Path

    try:
        out = subprocess.run(["git", "-C", str(Path(__file__).resolve().parent), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    head = out.stdout.strip()
    return f"+g{head}" if out.returncode == 0 and head else ""
