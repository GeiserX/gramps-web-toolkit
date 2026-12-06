#!/usr/bin/env python3
"""gwt-film: find the image that shows a folio in a filmed register, when the offset drifts.

A parish register index (the church's own, ordered by first name) points at a folio: "baptism of X, f. 160 v".
The film is a run of images, and image numbers do not match folios: a cover, a title page and two-page spreads
shift them, and the shift is not constant — it drifts by one or more inside a single film. This tool keeps the
anchors you have verified (image N shows folio F, side r or v) and says which image to open next for a target
folio, in order, with the drift between your anchors widening the candidate window. It is offline: it never
fetches an image. A person or a browser opens the image, reads the printed folio, and adds it as an anchor.

  gwt-film add    --film F --image N --folio 160 --side v [--note "..."]   anchor: image N shows f.160 v
  gwt-film locate --film F --folio 160 --side v [--map arkmap.tsv]         images to open, best first
  gwt-film locate --film F --folio 160 --one-per-folio [--map arkmap.tsv]  one image, when every anchor agrees
  gwt-film show   --film F                                                 anchors, offsets and drift
  gwt-film arks   --film F --map arkmap.tsv --image N [N...]               the reference of each image
  gwt-film arks   --film F --map arkmap.tsv --range 684-899                the reference of each image in a range,
                                                                           with the images the map lacks, as ranges

An arkmap is a TSV with a header row: image, then the site's per-image reference (an ark, a manifest id, any
string the archive's viewer or API takes). gwt-film never builds archive URLs: hosts and path shapes change
between sessions, so the agent owns URL construction and this file owns the numbers.

Sides: r is recto, v is verso. A folio runs recto then verso, so f.160 v comes before f.161 r; a two-page
spread shows one verso (left) and one recto (right), and one image can carry two anchors.

The log is a TSV: --log, else $GWT_FILM, else ./films.tsv. Standard library only.
"""
import argparse, os, sys, tempfile

COLUMNS = ('film', 'image', 'folio', 'side', 'note', 'seen')

SIDES = ('r', 'v')


def folio_index(number, side):
    """One line for the page order: f.n r, then f.n v, then f.n+1 r. Two-page spreads interleave as
    [n v | n+1 r], which this order keeps consecutive."""
    return 2 * number + (0 if side == 'r' else 1)


def parse_folio(text):
    """A folio number, 1 or more. Nothing else around it."""
    text = (text or '').strip()
    if not text.isdigit() or int(text) < 1:
        raise SystemExit(f'bad folio {text!r}: a number, 1 or more')
    return int(text)


def parse_side(text):
    side = (text or '').strip().lower()
    if side not in SIDES:
        raise SystemExit(f"bad side {text!r}: 'r' (recto) or 'v' (verso)")
    return side


def parse_image(text):
    text = (text or '').strip()
    n = int(text) if text.isdigit() else 0
    if n < 1:
        raise SystemExit(f'bad image {text!r}: a number, 1 or more')
    return n


def clean(text, flag):
    if any(c in text for c in '\t\r\n'):
        raise SystemExit(f'{flag} takes one line: no tabs or line breaks')
    return text.strip()


def log_path(args):
    return args.log or os.environ.get('GWT_FILM') or 'films.tsv'


def read_log(path):
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding='utf-8') as fh:
        for line in fh.read().splitlines()[1:]:
            cells = line.split('\t') + [''] * len(COLUMNS)
            rows.append(dict(zip(COLUMNS, cells)))
    return rows


def write_log(path, rows):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix='.film-')
    with os.fdopen(fd, 'w', encoding='utf-8') as fh:
        fh.write('\t'.join(COLUMNS) + '\n')
        for r in rows:
            fh.write('\t'.join(r.get(c, '') for c in COLUMNS) + '\n')
    os.replace(tmp, path)


def anchors(rows, film):
    """Verified anchors of one film as (folio_number, side, image), latest image recorded for each
    folio-side pair, ordered by folio. One image can anchor two folios (a spread shows one verso and
    one recto); correcting a folio's image is adding the same pair again, and the latest row wins."""
    latest = {}
    for r in rows:
        if r['film'] != film:
            continue
        try:
            image, number = int(r['image']), int(r['folio'])
        except ValueError:
            continue
        if r['side'] not in SIDES or image < 1 or number < 1:
            continue
        latest[(number, r['side'])] = image
    return sorted((number, side, image) for (number, side), image in latest.items())


def candidates(marks, number, side):
    """Images to open for the target folio, best first: (image, why) list. The offset image-minus-folio
    is interpolated between the bracketing anchors — a film shows about one image per folio — and the
    drift between them sets how wide the window opens. An anchored image that does not anchor the target
    is never suggested: its folio is known, and known is not the target. With no anchors there is
    nothing to interpolate, and the list is empty."""
    for n, s, image in marks:
        if n == number and s == side:
            return [(image, f'anchor: image {image} is recorded showing f.{n} {s}')]
    if not marks:
        return []
    lo = hi = None
    for n, s, image in marks:
        if n < number:
            lo = (n, s, image)
        elif n > number and hi is None:
            hi = (n, s, image)
    same = [(s, image) for n, s, image in marks if n == number]
    anchored = {image for _, _, image in marks}
    if lo and hi:
        d_lo, d_hi = lo[2] - lo[0], hi[2] - hi[0]
        d_pred = d_lo + (d_hi - d_lo) * (number - lo[0]) / (hi[0] - lo[0])
        radius = max(1, abs(d_hi - d_lo))
        why = (f'offset {d_pred:+.1f} interpolated between {fmt(lo[0], lo[1])} (image {lo[2]}, offset {d_lo:+d}) '
               f'and {fmt(hi[0], hi[1])} (image {hi[2]}, offset {d_hi:+d}); drift {abs(d_hi - d_lo)}')
        low, high = lo[2], hi[2]
    elif same and not lo and not hi:
        d_pred, radius = same[-1][1] - number, 1
        why = f'the other side of f.{number} is anchored at image {same[-1][1]}; offset {int(d_pred):+d}, radius 1'
        low, high = (same[-1][1], None) if side == 'v' else (None, same[-1][1])
    elif lo:
        d_pred, radius = lo[2] - lo[0], 1
        why = f'offset {int(d_pred):+d} from the nearest anchor, {fmt(lo[0], lo[1])} at image {lo[2]}; unverified drift, radius 1'
        low, high = lo[2], None
    else:
        d_pred, radius = hi[2] - hi[0], 1
        why = f'offset {int(d_pred):+d} from the nearest anchor, {fmt(hi[0], hi[1])} at image {hi[2]}; unverified drift, radius 1'
        low, high = None, hi[2]
    pred = int(round(number + d_pred))
    ordered = [pred]
    for step in range(1, radius + 1):
        ordered += [pred - step, pred + step]
    out = []
    for image in ordered:
        if image < 1 or image in anchored:
            continue
        if low is not None and image < low:
            continue
        if high is not None and image > high:
            continue
        out.append(image)
    return [(image, why) for image in out[:2 * radius + 1]]


def one_per_folio(marks, number):
    """The single image for a folio in a book the caller says shows one folio per image: image = folio +
    offset. It answers only when every anchor gives the same offset image-minus-folio, because one anchor
    that disagrees proves the book drifts or carries spreads, and a single image would then be a guess.
    Returns (image, why), or (None, reason). The side is not used: one image, one folio."""
    if not marks:
        return None, 'no anchors yet'
    offsets = sorted({image - n for n, _, image in marks})
    if len(offsets) != 1:
        shown = ', '.join(f'{o:+d}' for o in offsets)
        return None, f'the anchors disagree on the offset ({shown}): the book drifts or has spreads, so use plain locate'
    image = number + offsets[0]
    if image < 1:
        return None, f'offset {offsets[0]:+d} puts f.{number} before image 1'
    return image, (f'every one of {len(marks)} anchors gives offset {offsets[0]:+d}; '
                   f'one image per folio puts f.{number} at image {image}')


def read_map(path):
    """An arkmap TSV: header, then image and reference per row. Duplicate images keep the latest row."""
    refs = {}
    with open(path, encoding='utf-8') as fh:
        lines = fh.read().splitlines()
    for line in lines[1:]:
        cells = line.split('\t')
        if len(cells) >= 2 and cells[0].strip().isdigit():
            refs[int(cells[0])] = cells[1].strip()
    if not refs:
        raise SystemExit(f'{path}: no image rows (TSV with a header, then image and reference)')
    return refs


def fmt(n, s):
    return f'f.{n} {s}'


def cmd_add(args):
    film = clean(args.film, '--film')
    note = clean(args.note or '', '--note')
    image = parse_image(args.image)
    number = parse_folio(args.folio)
    side = parse_side(args.side)
    path = log_path(args)
    rows = read_log(path)
    import datetime
    rows.append({'film': film, 'image': str(image), 'folio': str(number), 'side': side,
                 'note': note, 'seen': datetime.date.today().isoformat()})
    write_log(path, rows)
    print(f'anchored: image {image} shows {fmt(number, side)} of {film}')
    return 0


def cmd_locate(args):
    number = parse_folio(args.folio)
    if args.one_per_folio:
        return locate_one_per_folio(args, number)
    if args.side is None:
        print('locate needs --side (or --one-per-folio)', file=sys.stderr)
        return 2
    side = parse_side(args.side)
    marks = anchors(read_log(log_path(args)), args.film)
    if not marks:
        print(f'{args.film}: no anchors yet; open any image, read its printed folio, and add it', file=sys.stderr)
        return 1
    found = candidates(marks, number, side)
    if not found:
        print(f'{args.film}: the anchors leave no image to suggest', file=sys.stderr)
        return 1
    refs = read_map(args.map) if args.map else {}
    print(f'{fmt(number, side)}: {found[0][1]}')
    for image, _ in found:
        ref = f'\t{refs[image]}' if image in refs else ''
        print(f'open image {image}{ref}')
    return 0


def locate_one_per_folio(args, number):
    marks = anchors(read_log(log_path(args)), args.film)
    image, why = one_per_folio(marks, number)
    if image is None:
        print(f'{args.film}: {why}', file=sys.stderr)
        return 1
    refs = read_map(args.map) if args.map else {}
    ref = f'\t{refs[image]}' if image in refs else ''
    print(f'f.{number}: {why}')
    print(f'open image {image}{ref}')
    return 0


def cmd_show(args):
    marks = anchors(read_log(log_path(args)), args.film)
    if not marks:
        print(f'{args.film}: no anchors yet')
        return 0
    print(f'{args.film}: {len(marks)} anchors (folio order)')
    prev = None
    for n, s, image in marks:
        offset = image - n
        drift = ''
        if prev is not None:
            delta = offset - (prev[2] - prev[0])
            if delta:
                drift = f'  <- offset moved {delta:+d} since {fmt(prev[0], prev[1])}: the film drifts here'
        print(f'{fmt(n, s)}\timage {image}\toffset {offset:+d}{drift}')
        prev = (n, s, image)
    return 0


def parse_range(text):
    """'A-B' as an image range, both ends included, A not above B."""
    lo, _, hi = (text or '').strip().partition('-')
    if not (lo.isdigit() and hi.isdigit()) or int(lo) < 1 or int(lo) > int(hi):
        raise SystemExit(f'bad range {text!r}: A-B, images 1 or more, A not above B')
    return int(lo), int(hi)


def as_ranges(numbers):
    """Sorted image numbers as 'A-B' runs: [709, 710, 711, 720] -> ['709-711', '720']."""
    out, start, prev = [], None, None
    for n in sorted(set(numbers)):
        if start is None:
            start = prev = n
        elif n == prev + 1:
            prev = n
        else:
            out.append(f'{start}-{prev}' if prev > start else str(start))
            start = prev = n
    if start is not None:
        out.append(f'{start}-{prev}' if prev > start else str(start))
    return out


def cmd_arks(args):
    refs = read_map(args.map)
    wanted = list(args.image or [])
    if args.range:
        lo, hi = parse_range(args.range)
        wanted += range(lo, hi + 1)
    if not wanted:
        print('arks needs --image or --range', file=sys.stderr)
        return 2
    missing = [n for n in wanted if n not in refs]
    for n in wanted:
        if n in refs:
            print(f'image {n}\t{refs[n]}')
    if args.range:
        if missing:
            print(f'{args.film}: {len(missing)} image(s) not in {args.map}: {", ".join(as_ranges(missing))}', file=sys.stderr)
    else:
        for n in missing:
            print(f'image {n}: not in {args.map}', file=sys.stderr)
    return 1 if missing else 0


def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-film', description=__doc__.splitlines()[0])
    p.add_argument('--log', help='anchor log TSV (default $GWT_FILM or ./films.tsv)')
    sub = p.add_subparsers(dest='cmd', required=True)
    a = sub.add_parser('add', help='anchor: this image shows this folio')
    a.add_argument('--film', required=True)
    a.add_argument('--image', required=True)
    a.add_argument('--folio', required=True)
    a.add_argument('--side', required=True)
    a.add_argument('--note')
    a.set_defaults(fn=cmd_add)
    l = sub.add_parser('locate', help='images to open for a folio, best first')
    l.add_argument('--film', required=True)
    l.add_argument('--folio', required=True)
    l.add_argument('--side', help='r or v (not used with --one-per-folio)')
    l.add_argument('--one-per-folio', action='store_true',
                   help='the book shows one folio per image: answer one image, only if every anchor agrees')
    l.add_argument('--map', help='arkmap TSV: image and per-image reference')
    l.set_defaults(fn=cmd_locate)
    s = sub.add_parser('show', help='anchors, offsets and drift')
    s.add_argument('--film', required=True)
    s.set_defaults(fn=cmd_show)
    k = sub.add_parser('arks', help='the map reference of each image')
    k.add_argument('--film', required=True)
    k.add_argument('--map', required=True)
    k.add_argument('--image', type=parse_image, nargs='+')
    k.add_argument('--range', help='images A-B, both included; the images the map lacks are named as ranges')
    k.set_defaults(fn=cmd_arks)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
