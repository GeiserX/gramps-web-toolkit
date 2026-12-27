"""Is this copy of the toolkit behind the main branch? Said without the network.

A checkout nobody pulled keeps answering with the tools it has: a reader was handed a queue
from a copy two merges old and nothing said so. This reads only what git already holds locally,
HEAD and origin/main, and never fetches anything. An installed wheel has no checkout and gets
no line: there is nothing to compare.
"""
import subprocess
from pathlib import Path

REMOTE = 'origin/main'


def _git(repo, *args):
    """What git says, or None when it cannot be run or the command fails."""
    try:
        done = subprocess.run(('git', '-C', str(repo), *args), capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def checkout(start):
    """The checkout the code sits in: the nearest parent holding a .git, or None when it is a wheel."""
    for parent in Path(start).resolve().parents:
        if (parent / '.git').exists():
            return parent
    return None


def state(repo):
    """This copy against origin/main: behind, current, no-remote or unknown, with both commit ids."""
    head = _git(repo, 'rev-parse', '--short', 'HEAD')
    if not head:
        return {'state': 'unknown', 'behind': 0, 'head': '', 'main': ''}
    main = _git(repo, 'rev-parse', '--short', REMOTE)
    if not main:
        return {'state': 'no-remote', 'behind': 0, 'head': head, 'main': ''}
    count = _git(repo, 'rev-list', '--count', 'HEAD..' + REMOTE)
    behind = int(count) if count and count.isdigit() else 0
    return {'state': 'behind' if behind else 'current', 'behind': behind, 'head': head, 'main': main}


def line(start=None):
    """One line for stderr about this copy, or '' when there is nothing worth saying."""
    repo = checkout(start or __file__)
    if repo is None:
        return ''
    now = state(repo)
    if now['state'] == 'behind':
        return (f'gwt: this copy is {now["behind"]} commit(s) behind origin/main '
                f'(HEAD {now["head"]}, origin/main {now["main"]}): run git pull --ff-only')
    if now['state'] == 'no-remote':
        return (f'gwt: this copy has no origin/main to compare with (HEAD {now["head"]}): it cannot tell whether it '
                f'is up to date, so check that before trusting what it says')
    return ''
