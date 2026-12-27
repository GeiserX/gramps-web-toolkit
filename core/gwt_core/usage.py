"""What the toolkit notices while it is being used: a catalogue that disagrees with what was read, a command that
failed, and how long a command took. It is written beside the user's own state, never inside the tree, and it holds
no family data: a book and its years, a command's name, a duration.

Every write is best effort. A home directory that cannot be written, a full disk or a strange environment must never
change what the command prints or the code it exits with, so the failures of this module are swallowed on purpose.
"""
import datetime
import os
import time

CATALOGUE = 'catalogue.tsv'
PROBLEMS = 'problems.tsv'
TIMINGS = 'usage.tsv'


def state_dir():
    """Where the notes go: `GWT_STATE_DIR`, else the usual state directory of the user."""
    return os.environ.get('GWT_STATE_DIR') or os.path.join(os.path.expanduser('~'), '.local', 'state', 'gwt')


def _clean(value):
    return ' '.join(str(value).split())


def _append(name, fields):
    try:
        folder = state_dir()
        path = os.path.join(folder, name)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, 'a', encoding='utf-8') as fh:
            fh.write('\t'.join(_clean(f) for f in fields) + '\n')
    except OSError:  # a state directory that cannot be written never changes what the command does
        pass


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec='seconds')


def catalogue(book, declared, seen, images=(), url='', kind='span'):
    """A catalogue whose declared span, or a declared lacuna, disagrees with what the readings show.
    `kind` says which of the two, so the notice can be written in the right voice: a wrong span is a correction,
    a lacuna covered by another copy is not."""
    _append(CATALOGUE, (_now(), kind, book, declared, seen, ','.join(str(i) for i in images), url))


def problem(command, message):
    """A command that failed: its name and the message, never the data it was working on."""
    _append(PROBLEMS, (_now(), command, message))


def timing(command, seconds, detail=''):
    """How long a command took, to see what is slow in real use."""
    _append(TIMINGS, (_now(), command, '%.3f' % seconds, detail))


class timed:
    """A command being timed: records the duration on the way out, and the failure if it fails."""

    def __init__(self, command, detail=''):
        self.command = command
        self.detail = detail

    def __enter__(self):
        self.started = time.monotonic()
        return self

    def __exit__(self, kind, value, trace):
        timing(self.command, time.monotonic() - self.started, self.detail)
        if value is not None and not (isinstance(value, SystemExit) and not value.code):
            problem(self.command, type(value).__name__)  # the type only: a message can quote the tree's data
        return False
