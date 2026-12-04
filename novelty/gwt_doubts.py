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

The sheet is a TSV with a header. One column names the image (image, imagen, vue, vista) and
one holds the act text (text, texto, acta, transcription, transcripcion); a date column
(date, fecha) and a book column (book, libro) are used when present. Any other columns are
ignored. A sheet without both columns is refused, exit code 2.

Exit codes: 0 sheets written, 1 no doubtful words, 2 bad input. The index of what was written
(image, acts, doubts, file) is printed to stdout as TSV.
"""
import argparse
import csv
import re
import sys
from pathlib import Path

from gwt_clues import fold
from gwt_sponsors import split_doubt

COLUMNS = {
    'image': ('image', 'imagen', 'vue', 'vista'),
    'text': ('text', 'texto', 'acta', 'transcription', 'transcripcion'),
    'date': ('date', 'fecha'),
    'book': ('book', 'libro'),
}
WORD = re.compile(r'\S+')


def find_columns(fieldnames):
    """The sheet's header mapped to the canonical columns it carries."""
    cols = {}
    for col in fieldnames or []:
        fc = fold(col)
        for canon, aliases in COLUMNS.items():
            if fc in aliases and canon not in cols:
                cols[canon] = col
    return cols


def doubts_in(text, context):
    """The doubtful words of one act: (as_written, clean, context around the word)."""
    words = WORD.findall(text or '')
    out = []
    for i, w in enumerate(words):
        clean, doubtful = split_doubt(w.strip('.,;:()[]'))
        if doubtful:
            lo, hi = max(0, i - context), i + context + 1
            out.append((w, clean, ' '.join(words[lo:hi])))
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
    while free in used:
        free = f'{name}-{n}'
        n += 1
    used.add(free)
    return free


def write_sheet(path, image, entry, marks):
    """One reading sheet: the acts in full, then the doubtful words with context."""
    lines = [f'vista: {image}']
    if entry['book']:
        lines.append(f'libro: {entry["book"]}')
    lines.append('')
    for date, text in entry['acts']:
        lines.append(f'acta ({date}):' if date else 'acta:')
        lines.append(text)
        lines.append('')
    lines.append('dudas:')
    lines.append('palabra\tleida_como\tfecha\tcontexto')
    for word, clean, ctx, date in marks:
        lines.append(f'{word}\t{clean}\t{date}\t{ctx}')
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')  # skipcq: PTC-W6004 - a command line tool writes the file its user names


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--rows', required=True, help='TSV of acts: image, text, optional date and book')
    ap.add_argument('--outdir', required=True, help='directory the per-image sheets are written to')
    ap.add_argument('--context', type=int, default=5, help='words kept on each side of a doubt (default 5)')
    args = ap.parse_args(argv)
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
        write_sheet(outdir / name, image, entry, marks)
        print(f'{image}\t{len(entry["acts"])}\t{len(marks)}\t{name}')
        found += len(marks)
        sheets += 1
    if not found:
        return 1
    print(f'{found} doubtful word(s) in {sheets} image(s)', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
