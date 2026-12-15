"""gwt-doubts: the doubtful words of each view, one reading sheet per image, read offline.

A transcription marks what the reader could not be sure of: `T_var` for an unreadable letter,
a closing `?` for a guessed word. Reviewing a whole book means opening every image again, when
only a handful of words need a second look. `gwt-doubts` reads the transcriptions sheet and
writes one small sheet per image that has a doubt: the acts in full at the top, then the
doubtful words, each with its cleaned guess and the words around it, so the reviewer opens the
image once and checks only what is marked. The crop of each doubt is the reviewer's step with
its own viewer; this tool never touches an image.

Standard library only. Run it as `novelty/gwt-doubts` or `python3 novelty/gwt_doubts.py`.
It reads only the sheet it is given. Two views whose names clean to the same file name both keep their sheet, the later one with a -2 (-3, ...) suffix.

    gwt-doubts --rows acts.tsv --outdir review/ [--context 5]
    gwt-doubts resolve --rows acts.tsv --fixes fixes.tsv --out resolved.tsv

After the review, `resolve` writes the corrections back: a NEW sheet (never over the original),
each corrected word in place of its marked form with the original reading kept in a note
(`alhaja (antes: alh_ja)`). Only a word with an explicit correction loses its mark; every other
doubt stays marked. A correction that matches no marked word of its image, or that matches a
word nobody doubted, is an error (exit 2) and nothing is written. Every occurrence of the same
marked token in the same image takes the correction. Each correction is matched against the act as
it was read, never against another correction, and a second correction of the same word in the same
image is an error too.

The fixes file is a TSV with a header: the image column (same names as the sheet) and the
word as written (word, palabra, forma) and the correction (correction, correccion, lectura).

The sheet is a TSV with a header. One column names the image (image, imagen, vue, vista) and
one holds the act text (text, texto, acta, transcription, transcripcion); a date column
(date, fecha) and a book column (book, libro) are used when present. Any other columns are
ignored. A sheet without both columns is refused, exit code 2.

Exit codes: 0 sheets written (resolve: corrections applied), 1 no doubtful words (resolve: an empty
fixes file), 2 bad input. The index of what was written (image, acts, doubts, file) is printed to
stdout as TSV; resolve prints one line per correction (image, word, correction, occurrences).
"""
import argparse
import csv
import functools
import os
import re
import sys
from pathlib import Path

from gwt_novelty_common import fold, split_doubt

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale


def _req(code, key):
    words = load_locale(code)['novelty'][key]
    if not words:
        raise ValueError(f'locale {code!r} has empty novelty.{key}')
    return words


def _col_aliases(*specs):
    out = [fold(alias) for key, codes in specs for code in codes for col, alias in _req(code, 'columns') if col == key]
    if not out:
        raise ValueError(f'no column aliases for {specs}')
    return tuple(out)


_SHEET_LABEL_KEYS = ('view', 'book', 'act', 'doubts', 'word', 'read_as', 'date', 'context')


@functools.lru_cache(maxsize=8)
def _build_columns(_loader):
    return {
        'image': _col_aliases(('image', ('en', 'es', 'fr')), ('view', ('es',))),
        'text': _col_aliases(('text', ('en', 'es')), ('transcription', ('en', 'es'))),
        'date': _col_aliases(('date', ('en', 'es'))),
        'book': _col_aliases(('book', ('en', 'es'))),
    }


@functools.lru_cache(maxsize=8)
def _build_fix_columns(_loader):
    return {
        'image': _columns()['image'],
        'word': _col_aliases(('word', ('en', 'es'))),
        'correction': _col_aliases(('correction', ('en', 'es'))),
    }


@functools.lru_cache(maxsize=8)
def _build_note(_loader):
    # The note resolve writes. The original reading has no spaces but may hold a ")" of its own: a ")" followed by more
    # non-space text is still inside the note.
    prefixes = _req('es', 'doubt_note_prefix')
    return prefixes[0], re.compile(r'\s*\((?:' + '|'.join(re.escape(w) for w in prefixes) + r'): [^)]*(?:\)[^\s)]+)*\)')


@functools.lru_cache(maxsize=8)
def _build_sheet_labels(_loader):
    labels = {k: v for k, v in _req('es', 'doubt_sheet_labels')}
    missing = [k for k in _SHEET_LABEL_KEYS if k not in labels]
    if missing:
        raise ValueError(f"locale 'es' missing novelty.doubt_sheet_labels keys: {missing}")
    return labels


def _columns():
    return _build_columns(load_locale)


def _fix_columns():
    return _build_fix_columns(load_locale)


def _note():
    return _build_note(load_locale)


def _sheet_labels():
    return _build_sheet_labels(load_locale)


_LAZY_PUBLIC = ('COLUMNS', 'FIX_COLUMNS', 'NOTE', 'SHEET_LABELS')
_LAZY_ATTRS = _LAZY_PUBLIC + ('_NOTE_PREFIX',)


def __getattr__(name):
    if name == 'COLUMNS':
        return _columns()
    if name == 'FIX_COLUMNS':
        return _fix_columns()
    if name == 'NOTE':
        return _note()[1]
    if name == '_NOTE_PREFIX':
        return _note()[0]
    if name == 'SHEET_LABELS':
        return _sheet_labels()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


TOKEN_EDGE = re.compile(r'^([^\w?]*)(.*?)([^\w?]*)$')
WORD = re.compile(r'\S+')


def find_columns(fieldnames):
    """The sheet's header mapped to the canonical columns it carries."""
    COLUMNS = _columns()
    cols = {}
    for col in fieldnames or []:
        fc = fold(col)
        for canon, aliases in COLUMNS.items():
            if fc in aliases and canon not in cols:
                cols[canon] = col
    return cols


def doubts_in(text, context):
    """The doubtful words of one act: (as_written, clean, context around the word)."""
    NOTE = _note()[1]
    words = WORD.findall(NOTE.sub(' ', text or ''))
    out = []
    for i, w in enumerate(words):
        core = TOKEN_EDGE.fullmatch(w).group(2)
        clean, doubtful = split_doubt(core)
        if doubtful:
            lo, hi = max(0, i - context), i + context + 1
            out.append((core, clean, ' '.join(words[lo:hi])))
    return out


def read_rows(path, cols):
    """The sheet grouped by image: {image: {'book': str, 'acts': [(date, text)]}}."""
    images = {}
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        for row in csv.DictReader(f, delimiter='\t'):
            image = (row.get(cols['image']) or '').strip()
            text = (row.get(cols['text']) or '').strip()
            if not image or not text:
                continue
            entry = images.setdefault(image, {'book': (row.get(cols['book']) or '').strip() if 'book' in cols else '',
                                              'acts': []})
            entry['acts'].append(((row.get(cols['date']) or '').strip() if 'date' in cols else '', text))
    return images


def safe_name(image, used):
    """An image name as a safe file name, not one already used in this run: two views whose names
    clean to the same file name ("vue 1/2" and "vue_1_2") both keep their sheet, the later one
    with a -2 (-3, ...) suffix."""
    name = re.sub(r'[^\w.-]+', '_', image) or 'sin_vista'
    free = name
    n = 2
    while free.casefold() in used:
        free = f'{name}-{n}'
        n += 1
    used.add(free.casefold())
    return free


def write_sheet(path, image, entry, marks):
    """One reading sheet: the acts in full, then the doubtful words with context."""
    labels = _sheet_labels()
    lines = [f'{labels["view"]}: {image}']
    if entry['book']:
        lines.append(f'{labels["book"]}: {entry["book"]}')
    lines.append('')
    for date, text in entry['acts']:
        lines.append(f'{labels["act"]} ({date}):' if date else f'{labels["act"]}:')
        lines.append(text)
        lines.append('')
    lines.append(f'{labels["doubts"]}:')
    lines.append(f'{labels["word"]}\t{labels["read_as"]}\t{labels["date"]}\t{labels["context"]}')
    for word, clean, ctx, date in marks:
        lines.append(f'{word}\t{clean}\t{date}\t{ctx}')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')  # skipcq: PTC-W6004 - a command line tool writes the file its user names


def read_fixes(path):
    """The corrections file: [(image, word, correction)]. A file without its three columns is refused."""
    try:
        with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rd = csv.DictReader(f, delimiter='\t')
            FIX_COLUMNS = _fix_columns()
            cols = {}
            for col in rd.fieldnames or []:
                fc = fold(col)
                for canon, aliases in FIX_COLUMNS.items():
                    if fc in aliases and canon not in cols:
                        cols[canon] = col
            if len(cols) < 3:
                raise ValueError('the fixes file needs an image column, a word column and a correction column')
            fixes = []
            for row in rd:
                image, word, correction = ((row.get(cols[k]) or '').strip() for k in ('image', 'word', 'correction'))
                if (image or word or correction) and not (image and word and correction):
                    raise ValueError(f'incomplete correction on row {rd.line_num}')
                if image and word and correction:
                    fixes.append((image, word, correction))
            return fixes
    except OSError as e:
        raise ValueError(str(e))


def correct_token(token, fixes):
    """(marked word, new token) with the doubtful core replaced by its correction from `fixes` ({word: correction}),
    the original kept in a note, edge punctuation left where it was; None when the token is no marked word of `fixes`."""
    m = TOKEN_EDGE.match(token)
    pre, core, suf = m.group(1), m.group(2), m.group(3)
    _, doubtful = split_doubt(core)
    if not doubtful or core not in fixes:
        return None
    return core, f'{pre}{fixes[core]}{suf} ({_note()[0]}: {core})'


def fix_run(seg, fixes, hits):
    """One stretch of act text with its marked tokens corrected, each counted in `hits`. The whitespace is
    part of the split, so the act keeps its original spacing."""
    parts = re.split(r'(\s+)', seg)
    for i, part in enumerate(parts):
        if not part or part.isspace():
            continue
        new = correct_token(part, fixes)
        if new is not None:
            parts[i] = new[1]
            hits[new[0]] = hits.get(new[0], 0) + 1
    return ''.join(parts)


def fix_all(text, fixes, hits):
    """The act text with every marked word of `fixes` corrected in one pass over the original tokens, so a
    correction is never read again as a marked word. "(antes: ...)" notes are opaque, so a second run over an
    already resolved sheet finds nothing to correct in them."""
    NOTE = _note()[1]
    out, pos = [], 0
    for m in NOTE.finditer(text):
        out += [fix_run(text[pos:m.start()], fixes, hits), m.group(0)]
        pos = m.end()
    out.append(fix_run(text[pos:], fixes, hits))
    return ''.join(out)


def fix_text(text, word, correction):
    """The act text with every occurrence of one marked word corrected: (new text, replacements)."""
    hits = {}
    return fix_all(text, {word: correction}, hits), hits.get(word, 0)


def apply_fixes(rows, cols, fixes):
    """The rows with the corrections applied, and the corrections that matched no marked word. Every
    correction of an image is matched against the act as it was read, never against another correction;
    a second correction of the same word in the same image matches nothing."""
    per_image = {}
    for image, word, correction in fixes:
        per_image.setdefault(image, {}).setdefault(word, correction)
    hits = {image: {} for image in per_image}
    for row in rows:
        image = (row.get(cols['image']) or '').strip()
        if image in per_image:
            row[cols['text']] = fix_all(row[cols['text']], per_image[image], hits[image])
    applied, unmatched, done = [], [], set()
    for image, word, correction in fixes:
        n = 0 if (image, word) in done else hits[image].get(word, 0)
        done.add((image, word))
        if n:
            applied.append((image, word, correction, n))
        else:
            unmatched.append(f'{image}: {word}')
    return applied, unmatched


def cmd_resolve(args):
    try:
        fixes = read_fixes(args.fixes)
    except ValueError as e:
        print(f'gwt-doubts: {e}', file=sys.stderr)
        return 2
    if not fixes:
        print('gwt-doubts: the fixes file holds no correction', file=sys.stderr)
        return 1
    if aliases(args.out, args.rows) or aliases(args.out, args.fixes):
        print('gwt-doubts: --out must not be the sheet itself or the fixes file', file=sys.stderr)
        return 2
    try:
        with open(args.rows, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rd = csv.DictReader(f, delimiter='\t')
            fieldnames, rows = rd.fieldnames, list(rd)
    except OSError as e:
        print(f'gwt-doubts: {e}', file=sys.stderr)
        return 2
    cols = find_columns(fieldnames)
    if not {'image', 'text'} <= set(cols):
        print('gwt-doubts: resolve needs a sheet with an image column and a text column', file=sys.stderr)
        return 2
    if len(set(fieldnames)) != len(fieldnames) or any(None in r or None in r.values() for r in rows):
        raise ValueError('duplicate column or inconsistent row width in the input sheet')
    applied, unmatched = apply_fixes(rows, cols, fixes)
    if unmatched:
        print('gwt-doubts: no marked word matches these corrections, nothing was written:', file=sys.stderr)
        for u in unmatched:
            print(f'  {u}', file=sys.stderr)
        return 2
    with open(args.out, 'w', encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool writes the file its user names
        w = csv.DictWriter(f, fieldnames=fieldnames, delimiter='\t', lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    print('image\tword\tcorrection\toccurrences')
    for image, word, correction, hits in applied:
        print(f'{image}\t{word}\t{correction}\t{hits}')
    return 0


def aliases(output, source):
    return os.path.exists(output) and os.path.samefile(output, source)


def main(argv=None):
    try:
        return run(argv)
    except (OSError, ValueError, csv.Error) as e:
        print(f'gwt-doubts: {e}', file=sys.stderr)
        return 2


def run(argv):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--rows', help='TSV of acts: image, text, optional date and book')
    ap.add_argument('--outdir', help='directory the per-image sheets are written to')
    ap.add_argument('--context', type=int, default=5, help='words kept on each side of a doubt (default 5)')
    sub = ap.add_subparsers(dest='cmd')
    r = sub.add_parser('resolve', help='write reviewed corrections back, into a new sheet')
    r.add_argument('--rows', required=True)
    r.add_argument('--fixes', required=True, help='TSV of corrections: image, word, correction')
    r.add_argument('--out', required=True, help='the new sheet; never the file --rows names')
    args = ap.parse_args(argv)
    if args.cmd == 'resolve':
        return cmd_resolve(args)
    if not args.rows or not args.outdir:
        ap.error('--rows and --outdir are required (or: gwt-doubts resolve --rows ROWS --fixes FIXES --out OUT)')
    try:
        with open(args.rows, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            fieldnames = csv.DictReader(f, delimiter='\t').fieldnames
    except OSError as e:
        print(f'gwt-doubts: {e}', file=sys.stderr)
        return 2
    cols = find_columns(fieldnames)
    if 'image' not in cols or 'text' not in cols:
        print('gwt-doubts: the sheet needs an image column and a text column', file=sys.stderr)
        return 2
    images = read_rows(args.rows, cols)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    print('image\tacts\tdoubts\tfile')
    found, sheets = 0, 0
    used = set()
    for image in sorted(images):
        entry = images[image]
        marks = []
        for date, text in entry['acts']:
            marks.extend((w, clean, ctx, date) for w, clean, ctx in doubts_in(text, args.context))
        if not marks:
            continue
        name = safe_name(image, used) + '.txt'
        target = outdir / name
        if target.is_symlink() or aliases(target, args.rows):
            raise ValueError(f'refusing to overwrite the input sheet or a symlink: {name}')
        write_sheet(target, image, entry, marks)
        print(f'{image}\t{len(entry["acts"])}\t{len(marks)}\t{name}')
        found += len(marks)
        sheets += 1
    if not found:
        return 1
    print(f'{found} doubtful word(s) in {sheets} image(s)', file=sys.stderr)
    return 0


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_PUBLIC))


if __name__ == '__main__':
    sys.exit(main())
