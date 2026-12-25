#!/usr/bin/env python3
"""gwt-vocab: the words each book or parish uses that the others do not, from transcription rows.

    gwt-vocab --rows acts.tsv [--min 3] [--ratio 3] [--limit 40] [--json]
    gwt-vocab scribes --rows acts.tsv [--window 8] [--min-dist 0.45] [--show 5]

scribes is exploratory: it slides a window of consecutive images over each book and flags the image
where the vocabulary shifts the most, a candidate change of scribe hand. It needs an image column
(image, imagen, vue or vista) besides the text; the book column is optional. One TSV row per flagged
boundary: book, first image of the new hand, distance (0-1), words the old hand used, words the new
one uses. Exit 0 when a boundary is flagged, 1 when none is, 2 on a bad file.

The rows file is a TSV with a header. Columns are matched folded (no case, accents or extra spaces):
book, libro, parroquia, parish or registro for the book; text, texto, acta or transcription for the
transcription. Extra columns are fine; a file without both is refused (exit 2), and so is a row that
stops before one of them. Blank lines are skipped.

A word of a book is listed when it appears at least --min times there and at least --ratio times more
than in every other book together (a word only that book uses always passes, once it reaches --min).
--min 0 lists words however few times they appear and --ratio 0 lists words however shared they are;
a negative --min or --ratio is refused (exit 2).
Pure numbers and the common function words of Spanish, French and English never count. Words are
compared folded (no case or accents); the first form as written is kept for display, so the scribe's own spelling is what you learn. Output, one TSV row per word: book,
word, in the book, elsewhere, as written. Per book, most frequent first, at most --limit rows. Exit 0
when a word is listed, 1 when none is, 2 on a bad file. A lead for the reader, never a translation:
the tool reads text it is given and nothing else. Standard library only.
"""
import argparse
import csv
import functools
import json
import os
import re
import sys
import unicodedata
from collections import Counter

from gwt_novelty_common import fold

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


@functools.lru_cache(maxsize=8)
def _build_columns(_loader):
    return {
        'book': _col_aliases(('book', ('en', 'es')), ('parish', ('es', 'en')), ('register', ('es',))),
        'text': _col_aliases(('text', ('en', 'es')), ('transcription', ('en', 'es'))),
    }


@functools.lru_cache(maxsize=8)
def _build_stop(_loader):
    # the glue of three languages, never a scribe's vocabulary
    return frozenset(fold(w) for code in ('es', 'en', 'fr') for w in _req(code, 'stop'))


@functools.lru_cache(maxsize=8)
def _build_images(_loader):
    return _col_aliases(('image', ('en', 'es', 'fr')), ('view', ('es',)))


def _columns():
    return _build_columns(load_locale)


def _stop():
    return _build_stop(load_locale)


def _images():
    return _build_images(load_locale)


_LAZY_ATTRS = ('COLUMNS', 'STOP', 'IMAGES')


def __getattr__(name):
    if name == 'COLUMNS':
        return _columns()
    if name == 'STOP':
        return _stop()
    if name == 'IMAGES':
        return _images()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def find_columns(header):
    """The folded header's book and text column positions, or what is missing."""
    folded = [fold(h) for h in header]
    out = {}
    for want, names in _columns().items():
        for name in names:
            if name in folded:
                out[want] = folded.index(name)
                break
    return out


def tokens(text):
    """(folded, as written) word pairs of a text; pure numbers are left out."""
    stop = _stop()
    out = []
    for surface in re.findall(r'\w+', unicodedata.normalize('NFC', text)):
        w = fold(surface)
        if w and not w.isdigit() and w not in stop:
            out.append((w, surface))
    return out


def read_rows(path):
    """(book, text) pairs of the rows file. Raises ValueError on a bad file."""
    try:
        with open(path, encoding='utf-8-sig') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.reader(f, delimiter='\t'))
    except (OSError, csv.Error) as e:
        raise ValueError(str(e))
    if not rows:
        raise ValueError('the rows file is empty')
    cols = find_columns(rows[0])
    if 'book' not in cols or 'text' not in cols:
        raise ValueError('the rows file needs a book column and a text column')
    last = max(cols.values())
    return [(r[cols['book']].strip() or '?', r[cols['text']]) for r in records(rows, last)]


def records(rows, last):
    """The data rows after the header; a blank line is skipped, a row that stops before column `last` is refused."""
    out = []
    for n, r in enumerate(rows[1:], 2):
        if not any(c.strip() for c in r):
            continue
        if len(r) <= last:
            raise ValueError(f'row {n} has {len(r)} column(s), the header needs {last + 1}')
        out.append(r)
    return out


def vocabulary(rows, min_count=3, ratio=3.0):
    """{book: [(word, in_book, elsewhere, as_written), ...]}, most frequent first inside each book."""
    per_book = {}
    forms = {}
    for book, text in rows:
        counts = per_book.setdefault(book, Counter())
        for w, surface in tokens(text):
            counts[w] += 1
            forms.setdefault((book, w), surface)
    totals = Counter()
    for counts in per_book.values():
        totals.update(counts)
    out = {}
    for book, counts in per_book.items():
        hits = []
        for w, n in counts.items():
            elsewhere = totals[w] - n
            if n >= min_count and n >= ratio * elsewhere:
                hits.append((w, n, elsewhere, forms[(book, w)]))
        hits.sort(key=lambda h: (-h[1], h[0]))
        out[book] = hits
    return out


# a word joins a window's vocabulary from two occurrences on: a one-off is a name or a slip, not a habit
MIN_IN_WINDOW = 2


def read_acts(path):
    """(book, image, text) triples of the rows file, image column required. Raises ValueError on a bad file."""
    try:
        with open(path, encoding='utf-8-sig') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.reader(f, delimiter='\t'))
    except (OSError, csv.Error) as err:
        raise ValueError(str(err))
    if not rows:
        raise ValueError('the rows file is empty')
    folded = [fold(h) for h in rows[0]]
    img = next((folded.index(n) for n in _images() if n in folded), None)
    cols = find_columns(rows[0])
    if img is None or 'text' not in cols:
        raise ValueError('the rows file needs an image column and a text column')
    last = max(list(cols.values()) + [img])
    out = []
    for r in records(rows, last):
        book = r[cols['book']].strip() if 'book' in cols else '?'
        out.append((book or '?', r[img].strip(), r[cols['text']]))
    return out


def image_key(image):
    """Images sort by number when they are one, else by name."""
    try:
        return (0, int(image), image)
    except ValueError:
        return (1, 0, image)


def window_vocab(acts):
    """The habitual words of a window of acts: folded, from MIN_IN_WINDOW occurrences up."""
    counts = Counter()
    for _, text in acts:
        counts.update(w for w, _ in tokens(text))
    return Counter({w: n for w, n in counts.items() if n >= MIN_IN_WINDOW})


def boundaries(acts, window, min_dist, show):
    """The image where a book's vocabulary shifts the most, per run of suspicious boundaries: sliding
    a window of consecutive acts, the distance between the habits before and after each boundary is
    1 - |shared| / |all|, and a boundary with no habits on either side is skipped (no evidence of a
    change); boundaries over min_dist come in runs around one real change, and only the peak of each
    run is reported: (first image of the new window, distance, lost words, gained words)."""
    flagged = []
    for i in range(window, len(acts) - window + 1):
        before = window_vocab(acts[i - window:i])
        after = window_vocab(acts[i:i + window])
        both = set(before) | set(after)
        if not both:
            continue  # no habits on either side: no evidence of a change of hand
        dist = 1 - len(set(before) & set(after)) / len(both)
        if dist >= min_dist:
            lost = [w for w, _ in before.most_common() if w not in after][:show]
            gained = [w for w, _ in after.most_common() if w not in before][:show]
            flagged.append((i, acts[i][0], dist, lost, gained))
    peaks = []
    last_i = None
    for cand in flagged:
        if last_i is not None and cand[0] == last_i + 1:
            if cand[2] > peaks[-1][2]:
                peaks[-1] = cand  # the same change, still rising: the later boundary is the peak
        else:
            peaks.append(cand)
        last_i = cand[0]
    return [(image, dist, lost, gained) for _, image, dist, lost, gained in peaks]


def cmd_scribes(a):
    try:
        acts = read_acts(a.rows)
    except ValueError as e:
        print(f'gwt-vocab: {e}', file=sys.stderr)
        return 2
    books = {}
    for book, image, text in acts:
        books.setdefault(book, []).append((image, text))
    flagged = 0
    for book in sorted(books):
        per = sorted(books[book], key=lambda it: image_key(it[0]))
        if len(per) < 2 * a.window:
            print(f'gwt-vocab: {book}: {len(per)} acts, window {a.window}: skipped', file=sys.stderr)
            continue
        for image, dist, lost, gained in boundaries(per, a.window, a.min_dist, a.show):
            print(f'{book}\t{image}\t{dist:.2f}\t{", ".join(lost)}\t{", ".join(gained)}')
            flagged += 1
    print(f'gwt-vocab: {len(acts)} acts, {len(books)} book(s), {flagged} boundary(ies)', file=sys.stderr)
    return 0 if flagged else 1


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-vocab', description=__doc__.split('\n\n')[0])
    p.add_argument('--rows')
    p.add_argument('--min', dest='min_count', type=int, default=3)
    p.add_argument('--ratio', type=float, default=3.0)
    p.add_argument('--limit', type=int, default=40)
    p.add_argument('--json', action='store_true')
    sub = p.add_subparsers(dest='cmd')
    s = sub.add_parser('scribes', help='exploratory: flag the images where a book\'s vocabulary shifts, a candidate change of scribe')
    s.add_argument('--rows', required=True)
    s.add_argument('--window', type=int, default=8, help='acts on each side of a boundary')
    s.add_argument('--min-dist', type=float, default=0.45, help='vocabulary distance that flags a boundary (0-1)')
    s.add_argument('--show', type=int, default=5, help='lost and gained words to list per boundary')
    a = p.parse_args(argv)
    if a.limit < 0:
        p.error('--limit must not be below 0: 0 lists nothing')
    if a.min_count < 0:
        p.error('--min must not be below 0: 0 lists words of any count')
    if a.ratio < 0:
        p.error('--ratio must not be below 0: 0 turns the distinctiveness check off')
    if a.cmd == 'scribes':
        if a.window < 1:
            p.error('scribes --window must be 1 or more')
        if a.show < 0:
            p.error('scribes --show must not be below 0')
        if not 0 <= a.min_dist <= 1:
            p.error('scribes --min-dist is a distance between 0 and 1')
        return cmd_scribes(a)
    if not a.rows:
        p.error('--rows is required (or: gwt-vocab scribes --rows ROWS)')
    try:
        rows = read_rows(a.rows)
    except ValueError as e:
        print(f'gwt-vocab: {e}', file=sys.stderr)
        return 2
    vocab = vocabulary(rows, a.min_count, a.ratio)
    listed = 0
    if a.json:
        payload = {}
        for book in sorted(vocab):
            payload[book] = [{'word': w, 'in_book': n, 'elsewhere': e, 'as_written': surface}
                             for w, n, e, surface in vocab[book][:a.limit]]
            listed += len(payload[book])
        json.dump(payload, sys.stdout, ensure_ascii=False, indent=1)
        print()
    else:
        for book in sorted(vocab):
            for w, n, e, surface in vocab[book][:a.limit]:
                print(f'{book}\t{w}\t{n}\t{e}\t{surface}')
                listed += 1
    print(f'gwt-vocab: {len(rows)} rows, {len(vocab)} book(s), {listed} word(s) listed', file=sys.stderr)
    return 0 if listed else 1


__all__ = sorted({k for k in globals() if not k.startswith('_')} | set(_LAZY_ATTRS))


if __name__ == '__main__':
    sys.exit(main())
