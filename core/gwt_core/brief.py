"""gwt-brief: what this copy of the toolkit knows and what the field taught about it.

One command for the start of a shift: whether the copy is behind main, and the field notes of the
tools about to be used. The notes live in field-notes.tsv beside this file, so a reader who updates
has them all at once instead of asking in a message. It reads no tree and no network, and writes nothing.
"""
import argparse
import csv
import os
import sys

from .stalecopy import line as stale_line

NOTES = os.path.join(os.path.dirname(os.path.realpath(__file__)), 'field-notes.tsv')


def notes(path=NOTES):
    """[(tool, note)] from the shipped file, in file order."""
    with open(path, encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004 - a tool reads the file it ships with
        rows = list(csv.DictReader(fh, delimiter='\t'))
    return [(row['tool'].strip(), row['note'].strip()) for row in rows if (row.get('tool') or '').strip()]


def pick(rows, tools):
    """The notes of the named tools, or every note when none is named, with the names that have no notes."""
    if not tools:
        return rows, []
    known = {tool for tool, _ in rows}
    unknown = [tool for tool in tools if tool not in known]
    return [(tool, note) for tool, note in rows if tool in tools], unknown


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-brief', description='what this copy knows and what the field taught')
    ap.add_argument('--tool', action='append', default=[], help='a tool whose field notes to print (repeatable; default: all)')
    ap.add_argument('--no-stale', action='store_true', help='do not say whether this copy is behind main')
    args = ap.parse_args(argv)
    if not args.no_stale:
        warning = stale_line(__file__)
        if warning:
            print(warning, file=sys.stderr)
    rows, unknown = pick(notes(), args.tool)
    for tool in unknown:
        print(f'gwt-brief: no field notes for {tool}', file=sys.stderr)
    for tool, note in rows:
        print(f'{tool}\t{note}')
    if unknown:
        return 2
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
