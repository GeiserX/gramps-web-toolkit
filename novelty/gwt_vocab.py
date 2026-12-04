#!/usr/bin/env python3
"""gwt-vocab: the words each book or parish uses that the others do not, from transcription rows.

    gwt-vocab --rows acts.tsv [--min 3] [--ratio 3] [--limit 40] [--json]

The rows file is a TSV with a header. Columns are matched folded (no case, accents or extra spaces):
book, libro, parroquia, parish or registro for the book; text, texto, acta or transcription for the
transcription. Extra columns are fine; a file without both is refused (exit 2).

A word of a book is listed when it appears at least --min times there and at least --ratio times more
than in every other book together (a word only that book uses always passes, once it reaches --min).
Pure numbers and the common function words of Spanish, French and English never count. Words are
compared folded (no case or accents); the first form as written is kept for display, so the scribe's own spelling is what you learn. Output, one TSV row per word: book,
word, in the book, elsewhere, as written. Per book, most frequent first, at most --limit rows. Exit 0
when a word is listed, 1 when none is, 2 on a bad file. A lead for the reader, never a translation:
the tool reads text it is given and nothing else. Standard library only.
"""
import argparse
import csv
import json
import re
import sys
from collections import Counter

from gwt_clues import fold

COLUMNS = {
    'book': ('book', 'libro', 'parroquia', 'parish', 'registro'),
    'text': ('text', 'texto', 'acta', 'transcription', 'transcripcion'),
}

# the glue of three languages, never a scribe's vocabulary
STOP = frozenset(
    ('a al con de del e el en es la las lo los o por que se su sus u un una y ' +
     'and in of the to ' +
     'au aux ce dans des du est et le les ne par pas pour qui son sa ses sur un une').split())


def find_columns(header):
    """The folded header's book and text column positions, or what is missing."""
    folded = [fold(h) for h in header]
    out = {}
    for want, names in COLUMNS.items():
        for name in names:
            if name in folded:
                out[want] = folded.index(name)
                break
    return out


def tokens(text):
    """(folded, as written) word pairs of a text; pure numbers are left out."""
    out = []
    for surface in re.findall(r'\w+', text):
        w = fold(surface)
        if w and not w.isdigit() and w not in STOP:
            out.append((w, surface))
    return out


def read_rows(path):
    """(book, text) pairs of the rows file. Raises ValueError on a bad file."""
    try:
        with open(path, encoding='utf-8-sig') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            rows = list(csv.reader(f, delimiter='\t'))
    except OSError as e:
        raise ValueError(str(e))
    if not rows:
        raise ValueError('the rows file is empty')
    cols = find_columns(rows[0])
    if 'book' not in cols or 'text' not in cols:
        raise ValueError('the rows file needs a book column and a text column')
    last = max(cols.values())
    return [(r[cols['book']].strip() or '?', r[cols['text']]) for r in rows[1:] if len(r) > last]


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


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-vocab', description=__doc__.split('\n\n')[0])
    p.add_argument('--rows', required=True)
    p.add_argument('--min', dest='min_count', type=int, default=3)
    p.add_argument('--ratio', type=float, default=3.0)
    p.add_argument('--limit', type=int, default=40)
    p.add_argument('--json', action='store_true')
    a = p.parse_args(argv)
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


if __name__ == '__main__':
    sys.exit(main())
