"""`gwt-check dump --max-age`: one full dump shared by several readers, with its age."""

from __future__ import annotations

import copy
import fcntl
import os
import sys
import time

from .tree import BadInput, load


def age_of(path: str, minutes: int, tree_id: str | None) -> float | None:
    """The age in minutes of a full dump at path, when it is young enough to share; else None."""
    if not os.path.exists(path):
        return None
    try:
        saved = load(path)
    except BadInput:
        return None
    if saved.read_started is None or saved.read_started_guessed or saved.partial or getattr(saved, "subset", False):
        return None
    if tree_id and saved.tree_id != tree_id:
        return None
    age = (time.time() - saved.read_started) / 60
    return age if 0 <= age <= minutes else None


def shared(args, write, tree_id: str | None) -> int:
    """Reuse args.out when it is young enough; else `write(args)` a new one and put it in place in one step."""
    if args.max_age < 0 or any(getattr(args, k, None) for k in ("only", "since", "input")):
        raise BadInput("--max-age shares a full live dump: a number of minutes, without --only, --since or --input")
    # one reader at a time: the second waits for the first and then finds its dump
    with open(args.out + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        age = age_of(args.out, args.max_age, tree_id)
        if age is not None:
            print(f"reusing {args.out}: read {age:.0f} min ago", file=sys.stderr)
            return 0
        head, name = os.path.split(args.out)
        temp = copy.copy(args)
        temp.out = os.path.join(head, f".{os.getpid()}.{name}")  # keeps the .gz ending that asks for compression
        try:
            code = write(temp)
            os.replace(temp.out, args.out)
        finally:
            if os.path.exists(temp.out):
                os.remove(temp.out)
    return code
