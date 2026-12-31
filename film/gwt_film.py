#!/usr/bin/env python3
"""gwt-film: find the image that shows a folio in a filmed register, when the offset drifts.

A parish register index (the church's own, ordered by first name) points at a folio: "baptism of X, f. 160 v".
The film is a run of images, and image numbers do not match folios: a cover, a title page and two-page spreads
shift them, and the shift is not constant — it drifts by one or more inside a single film. This tool keeps the
anchors you have verified (image N shows folio F, side r or v) and says which image to open next for a target
folio, in order, with the drift between your anchors widening the candidate window. It works offline. Read the printed folio on a local image and add it as an anchor.

  gwt-film add    --film F --image N --folio 160 --side v [--note "..."]   anchor: image N shows f.160 v
  gwt-film locate --film F --folio 160 --side v [--map arkmap.tsv]         images to open, best first
  gwt-film locate --film F --folio 160 --one-per-folio [--map arkmap.tsv]  one image, when every anchor agrees
  gwt-film show   --film F                                                 anchors, offsets and drift
  gwt-film arks   --film F --map arkmap.tsv --image N [N...]               the reference of each image
  gwt-film arks   --film F --map arkmap.tsv --range 684-899                the reference of each image in a range,
                                                                           with the images the map lacks, as ranges
  gwt-film arks-save RESULT.json --map arkmap.tsv                      the saved image list into the arkmap,
                                                                           images numbered in list order from 1

  gwt-film images-save RESULT.json --film F --out DIR                     the saved result back into image files
  gwt-film images-check --film F --out DIR                                the sha256 of each saved image; a page that is
                                                                           a copy of another one is named
  gwt-film ark --film F [--ark ARK] [--file FILE] [--date YYYY-MM-DD]     record a film's FamilySearch ark once, or look it up
  gwt-film fsview (--ark ARK | --film F) --image N [--map arkmap.tsv]     build the FamilySearch viewer URL offline

An arkmap is a TSV with a header row: image, then the site's per-image reference (an ark, a manifest id, any
string the archive's viewer or API takes). The film-to-ark map is a separate TSV (`film-arks.tsv`) under
$GWT_STATE_DIR, else $XDG_STATE_HOME/gwt (or ~/.local/state/gwt), or --file.

Sides: r is recto, v is verso. A folio runs recto then verso, so f.160 v comes before f.161 r; a two-page
spread shows one verso (left) and one recto (right), and one image can carry two anchors.

The log is a TSV: --log, else $GWT_FILM, else ./films.tsv. Standard library only.
"""
import argparse, base64, contextlib, datetime, hashlib, json, os, re, stat, sys, tempfile
from pathlib import Path

try:
    import fcntl
except ImportError:  # no flock here: one writer at a time is then up to the user
    fcntl = None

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


def keep_mode(fh, path):
    """Give the temp file that is about to replace `path` the mode `path` has now. A temp file is private to its
    writer, so without this a shared log would lose its group and world access on the first write."""
    with contextlib.suppress(FileNotFoundError):
        os.fchmod(fh.fileno(), stat.S_IMODE(os.stat(path).st_mode))


def share_lock(fd, path):
    """Let everyone who may read the log open its lock too: the umask of the writer that made the lock must not shut
    out the others who share the log."""
    with contextlib.suppress(OSError):  # there is no log yet, or the lock belongs to another writer
        have = stat.S_IMODE(os.fstat(fd).st_mode)
        readers = stat.S_IMODE(os.stat(path).st_mode) & 0o444
        if readers & ~have:
            os.fchmod(fd, have | readers)


@contextlib.contextmanager
def log_lock(path):
    """Hold <log>.lock for one read-and-replace, so a second writer waits and no anchor is lost. The lock is on a
    file of its own, which stays, because each write replaces the log itself; it is opened by name, so the folder
    only has to be writable, not listable."""
    if not fcntl:
        yield
        return
    fd = os.open(path + '.lock', os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o666)
    try:
        share_lock(fd, path)  # before the wait
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def write_log(path, rows):
    fd, part = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), prefix='.film-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(COLUMNS) + '\n')
            for r in rows:
                fh.write('\t'.join(r.get(c, '') for c in COLUMNS) + '\n')
            keep_mode(fh, path)
        os.replace(part, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(part)  # still there only when the write or the replace failed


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
    if same:
        d_pred, radius = same[-1][1] - number, 1
        why = f'the other side of f.{number} is anchored at image {same[-1][1]}; offset {int(d_pred):+d}, radius 1'
        low = same[-1][1] if side == 'v' else (lo[2] if lo else None)
        high = (hi[2] if hi else None) if side == 'v' else same[-1][1]
    elif lo and hi:
        d_lo, d_hi = lo[2] - lo[0], hi[2] - hi[0]
        d_pred = d_lo + (d_hi - d_lo) * (number - lo[0]) / (hi[0] - lo[0])
        radius = max(1, abs(d_hi - d_lo))
        why = (f'offset {d_pred:+.1f} interpolated between {fmt(lo[0], lo[1])} (image {lo[2]}, offset {d_lo:+d}) '
               f'and {fmt(hi[0], hi[1])} (image {hi[2]}, offset {d_hi:+d}); drift {abs(d_hi - d_lo)}')
        low, high = lo[2], hi[2]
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
    import datetime
    with log_lock(path):
        rows = read_log(path)
        rows.append({'film': film, 'image': str(image), 'folio': str(number), 'side': side,
                     'note': note, 'seen': datetime.date.today().isoformat()})
        write_log(path, rows)
    print(f'anchored: image {image} shows {fmt(number, side)} of {film}')
    return 0


def spread_review(marks, number, side):
    """The anchor that would face the target on a two-page spread (f.N v on the left, f.N+1 r on the right),
    when it is the only anchor on its image: the other side of that image is unread, not known."""
    neighbour = (number - 1, 'v') if side == 'r' else (number + 1, 'r')
    for n, s, image in marks:
        if (n, s) == neighbour and sum(img == image for _, _, img in marks) == 1:
            return n, s, image
    return None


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
        review = spread_review(marks, number, side)
        if review:
            n, s, image = review
            face = 'left' if side == 'v' else 'right'
            print(f'Manual check only: inspect the {face} side of image {image}. '
                  f'Only {fmt(n, s)} is recorded there; {fmt(number, side)} is not confirmed.', file=sys.stderr)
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


def result_refs(data):
    """The per-image references of a saved image list, in list order.

    Accepts the archive's children body (a list of groups, each with a childIds list)
    or a paginated list ({pages: [{offset, body}]}), where each page body is a
    children body or a plain list of reference strings.
    """
    if isinstance(data, dict) and isinstance(data.get('pages'), list):
        pages = data['pages']
    else:
        pages = [{'body': data}]
    refs = []
    for page in pages:
        if not isinstance(page, dict) or 'body' not in page:
            raise ValueError('a page of the saved list has no body')
        offset = page.get('offset', len(refs))
        if type(offset) is not int or offset != len(refs):
            raise ValueError('page offsets must be contiguous from zero')
        body = page['body']
        if isinstance(body, list) and all(isinstance(g, dict) and 'childIds' in g for g in body):
            for group in body:
                kids = group['childIds']
                if not isinstance(kids, list) or not all(isinstance(k, str) for k in kids):
                    raise ValueError('childIds is a list of per-image reference strings')
                refs.extend(kids)
        elif isinstance(body, list) and all(isinstance(r, str) for r in body):
            refs.extend(body)
        else:
            raise ValueError('want the children body (groups with childIds) or a list of reference strings')
    return refs


def unique_fields(pairs):
    """Reject repeated JSON keys before a later value can replace an earlier image or page."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError('duplicate key in saved JSON')
    return fields


def cmd_arks_save(args):
    with open(args.result, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh, object_pairs_hook=unique_fields)
    refs = result_refs(data)
    if not refs:  # an empty capture must not create a map
        raise ValueError('no image references in the result')
    if len(set(refs)) != len(refs):
        raise ValueError('the result repeats a reference: a bad capture, the numbering would drift')
    for ref in refs:
        if not SAFE_REF.fullmatch(ref):
            raise ValueError('a reference has a character that does not belong in an address: ' + ref[:20])
    refs = dict(enumerate(refs, 1))  # the viewer numbers images from 1, in list order
    have = {}
    if os.path.exists(args.map):
        with open(args.map, encoding='utf-8-sig') as fh:
            if fh.readline().rstrip('\r\n').split('\t') != ['image', 'ref']:
                raise ValueError('expected image and ref columns in the existing map')
            for line in fh:
                cells = line.rstrip('\r\n').split('\t')
                if len(cells) != 2 or not re.fullmatch(r'[1-9][0-9]*', cells[0]) or not cells[1].strip() or cells[1] != cells[1].strip():
                    raise ValueError('invalid existing map row')
                n = int(cells[0])
                if n in have:
                    raise ValueError('duplicate image in existing map')
                have[n] = cells[1]
    clash = [n for n in refs if n in have and have[n] != refs[n]]
    if clash:
        raise ValueError(f'{args.map} already gives image(s) {", ".join(map(str, clash[:5]))} another reference: never renumbered')
    merged = have | refs
    if len(set(merged.values())) != len(merged):
        raise ValueError('a reference occurs on more than one image in the merged map')
    new = [n for n in refs if n not in have]
    if new:
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(args.map)), prefix='.arkmap-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                fh.write('image\tref\n')
                for n in sorted(merged):
                    fh.write(f'{n}\t{merged[n]}\n')
                keep_mode(fh, args.map)
            os.replace(tmp, args.map)
        except BaseException:
            if os.path.exists(tmp):
                os.unlink(tmp)
            raise
    print(f'{len(refs)} image reference(s) in the result, {len(new)} new in {args.map}')
    return 0


SAFE_REF = re.compile(r'[A-Za-z0-9._~:/%-]+')


def cmd_images_save(args):
    with open(args.result, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh, object_pairs_hook=unique_fields)
    images = data.get('images') if isinstance(data, dict) else None
    if not isinstance(images, dict):
        raise ValueError('not an images result: want a JSON object with an images object')
    film = re.sub(r'[^A-Za-z0-9._-]', '_', args.film)
    decoded = {}
    for key, url in images.items():
        m = re.fullmatch(r'data:image/(jpeg|png|webp|gif);base64,([A-Za-z0-9+/=]+)', url if isinstance(url, str) else '')
        if not re.fullmatch(r'[0-9]+', key) or int(key) < 1 or not m:
            raise ValueError('image ' + key[:20] + ': not a number with a base64 image')
        num = int(key)
        if num in decoded:
            raise ValueError('repeated image number')
        ext = 'jpg' if m.group(1) == 'jpeg' else m.group(1)
        decoded[num] = (f'{film}-{num:04d}.{ext}', base64.b64decode(m.group(2), validate=True))
    os.makedirs(args.out, exist_ok=True)
    seen = {}       # sha256 -> the first image number that has it, from the files already in the folder
    start = set()   # the image numbers already in the folder before this run
    originals = {}
    for num, path, sha in disk_hashes(args.out, film):
        originals[path] = (num, sha)
        seen.setdefault(sha, num)
        start.add(num)
    written, pending = 0, []
    for num in sorted(decoded):
        pending.append(num)
    while True:
        deferred, progress = [], False
        for num in pending:
            name, data_bytes = decoded[num]
            sha = hashlib.sha256(data_bytes).hexdigest()
            if seen.get(sha, num) != num:       # the archive answered with a page that is already here
                deferred.append((num, sha))
                continue
            name = os.path.join(args.out, name)
            if os.path.exists(name) and not args.force:
                print('exists, kept', name)
                continue
            with open(name, 'wb') as fh:  # skipcq: PTC-W6004
                fh.write(data_bytes)
            if name in originals:
                # A forced replacement frees the old bytes unless another saved page still has them.
                _, old = originals.pop(name)
                if old != sha and seen.get(old) == num:
                    del seen[old]
                    for other, digest in originals.values():
                        if digest == old:
                            seen[old] = other
                            break
            seen[sha] = num
            print('wrote', name)
            written += 1
            progress = True
        if not deferred or not progress:
            break
        pending = [num for num, _ in deferred]
    refused = []
    for num, sha in deferred:
        where = 'already in the folder' if seen[sha] in start else 'earlier in this run'
        print(f'duplicate: image {num} is the same file as image {seen[sha]} ({where}); not written. '
              f'Image {seen[sha]} was kept as it is: open both to see which one is the real page', file=sys.stderr)
        refused.append((num, sha, seen[sha]))
    write_hashes(args.out, film, refused)
    if refused:
        print(f'{len(refused)} image(s) came back as a copy of another page: they are not marked as read, read them again later',
              file=sys.stderr)
    if data.get('stopped'):
        print('the read stopped:', data['stopped'], file=sys.stderr)
    return 3 if refused else (0 if written else 1)


def disk_hashes(folder, film):
    """(image number, path, sha256) of every `<film>-NNNN.<ext>` in the folder, in image order."""
    rows = []
    for entry in os.listdir(folder):
        m = re.fullmatch(re.escape(film) + r'-(\d{4,})\.(?:jpg|png|webp|gif)', entry)
        if m:
            path = os.path.join(folder, entry)
            with open(path, 'rb') as fh:
                rows.append((int(m.group(1)), path, hashlib.sha256(fh.read()).hexdigest()))
    return sorted(rows)


def hash_rows(folder, film, refused=()):
    """One row per image: number, sha256, the earlier image with the same bytes (or empty) and whether the file is
    on disk. A refused copy (never written) is a row of its own."""
    first, rows = {}, []
    for num, _path, sha in disk_hashes(folder, film):
        of = first.setdefault(sha, num)
        rows.append((num, sha, '' if of == num else of, 'on disk'))
    rows += [(num, sha, of, 'not written') for num, sha, of in refused]
    return sorted(rows, key=lambda r: (r[0], r[3]))


def write_hashes(folder, film, refused=()):
    """`<film>.hashes.tsv` in the folder: image, sha256, duplicate_of, state. Rewritten whole, sorted."""
    path = os.path.join(folder, film + '.hashes.tsv')
    with open(path, 'w', encoding='utf-8') as fh:  # skipcq: PTC-W6004
        fh.write('image\tsha256\tduplicate_of\tstate\n')
        for r in hash_rows(folder, film, refused):
            fh.write('\t'.join(str(c) for c in r) + '\n')
    return path


def cmd_images_check(args):
    film = re.sub(r'[^A-Za-z0-9._-]', '_', args.film)
    if not os.path.isdir(args.out):
        raise ValueError(args.out + ': not a folder')
    rows = hash_rows(args.out, film)
    print('image\tsha256\tduplicate_of\tstate')
    for r in rows:
        print('\t'.join(str(c) for c in r))
    dup = [r for r in rows if r[2] != '']
    for r in dup:
        print(f'duplicate: image {r[0]} is the same file as image {r[2]}', file=sys.stderr)
    return 3 if dup else 0


VIEWER = 'https://www.familysearch.org/ark:/61903/'
BARE_ARK = re.compile(r'[123]:[12]:[A-Z0-9]{2,}(?:-[A-Z0-9]+)+', re.ASCII)
ARK = re.compile(r'(?:^|ark:/61903/)([123]:[12]:[A-Z0-9]{2,}(?:-[A-Z0-9]+)+)(?=$|[?#/&])', re.ASCII)
FILMS_FILE = 'film-arks.tsv'  # not films.tsv: that is the anchor log
FILM_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{2,60}', re.ASCII)
DATE_RE = re.compile(r'\d{4}-\d{2}-\d{2}', re.ASCII)
FILMS_HEADER = 'film\tark\trecorded\n'


def parse_ark(text):
    """Extract a canonical FamilySearch ark (e.g. 3:1:3Q9M-CS00-0000-0), alone or in a URL."""
    raw = (text or '').strip() if isinstance(text, str) else ''
    if not raw or any(ch in raw for ch in '\t\r\n'):
        raise ValueError(f'bad ark {text!r}: expected 3:1:XXXX-XXXX, alone or in a URL')
    found = ARK.search(raw)
    if not found:
        raise ValueError(f'bad ark {text!r}: expected 3:1:XXXX-XXXX, alone or in a URL')
    return found.group(1)


def parse_film_id(text):
    """Validate a film (DGS) identifier for the film-arks map."""
    if not isinstance(text, str) or not FILM_ID.fullmatch(text):
        raise ValueError(f'bad film {text!r}: use 3-61 ASCII letters, digits, dots, underscores or hyphens')
    return text


def parse_date(text):
    """Validate an ISO calendar date (YYYY-MM-DD)."""
    if not isinstance(text, str) or not DATE_RE.fullmatch(text):
        raise ValueError(f'bad date {text!r}: use YYYY-MM-DD')
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f'bad date {text!r}: use YYYY-MM-DD') from None
    return text


def _valid_date(text):
    if not DATE_RE.fullmatch(text):
        return False
    try:
        datetime.date.fromisoformat(text)
    except ValueError:
        return False
    return True


def viewer_url(ark, image):
    """The FamilySearch viewer counts images from 0: image 66 is ?i=65."""
    return f'{VIEWER}{ark}?i={image - 1}'


def films_path(explicit=None):
    """Where the film-to-ark map lives: --file, else $GWT_STATE_DIR/film-arks.tsv, else XDG state dir."""
    if explicit is not None:
        return Path(explicit)
    state = os.environ.get('GWT_STATE_DIR')
    if state:
        return Path(state) / FILMS_FILE
    xdg = os.environ.get('XDG_STATE_HOME', '')
    base = Path(xdg) if os.path.isabs(xdg) else Path.home() / '.local' / 'state'
    return base / 'gwt' / FILMS_FILE


@contextlib.contextmanager
def private_lock(path):
    """Hold <path>.lock (0600, refusing symlinks) for one read-and-replace."""
    if not fcntl:
        yield
        return
    lock_nofollow = getattr(os, 'O_NOFOLLOW', 0)
    lock_fd = os.open(str(path) + '.lock', os.O_RDONLY | os.O_CREAT | lock_nofollow, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(lock_fd)


def _refuse_symlink(path):
    if path.is_symlink():
        raise OSError(f'{path}: refusing symlink')


def read_films(path):
    """{film: (ark, recorded)}. Missing file is {}; symlinks and malformed rows raise."""
    path = Path(path)
    _refuse_symlink(path)
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(str(path), flags)
    except FileNotFoundError:
        return {}
    with os.fdopen(fd, 'r', encoding='utf-8') as fh:
        text = fh.read()
    rows = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if number == 1 and line == FILMS_HEADER.rstrip('\n'):
            continue
        cells = line.split('\t')
        if (len(cells) != 3 or not FILM_ID.fullmatch(cells[0]) or not BARE_ARK.fullmatch(cells[1])
                or not _valid_date(cells[2])):
            raise ValueError(f'{path}: line {number} is not film, ark and date')
        if cells[0] in rows and rows[cells[0]][0] != cells[1]:
            raise ValueError(f'{path}: line {number} conflicts with an earlier ark for {cells[0]}')
        rows.setdefault(cells[0], (cells[1], cells[2]))
    return rows


def record_film(path, film, ark, today):
    """One film keeps one ark: 'added', 'already' for the same pair, 'conflict' for another ark (writes nothing)."""
    return _record_film(path, film, ark, today)[0]


def _record_film(path, film, ark, today):
    """Return the result and the recording date from the same locked read or write."""
    path = Path(path)
    parse_film_id(film)
    if not BARE_ARK.fullmatch(ark):
        raise ValueError(f'bad ark {ark!r}: expected 3:1:XXXX-XXXX')
    parse_date(today)
    _refuse_symlink(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with private_lock(path):
        _refuse_symlink(path)
        rows = read_films(path)
        if film in rows:
            stored_ark, recorded = rows[film]
            return ('already' if stored_ark == ark else 'conflict'), recorded
        rows[film] = (ark, today)
        fd, part = tempfile.mkstemp(dir=str(path.parent), prefix='.film-arks-')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as fh:
                os.fchmod(fh.fileno(), 0o600)
                fh.write(FILMS_HEADER)
                for f_id, (f_ark, f_when) in rows.items():
                    fh.write(f'{f_id}\t{f_ark}\t{f_when}\n')
            os.replace(part, path)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(part)
    return 'added', today


def cmd_ark(args):
    """Record a film once with its FamilySearch ark, or look up a recorded ark."""
    film = parse_film_id(args.film)
    path = films_path(args.file)
    if args.ark is not None:
        ark = parse_ark(args.ark)
        today = parse_date(args.date) if args.date is not None else datetime.date.today().isoformat()
        result, recorded = _record_film(path, film, ark, today)
        if result == 'conflict':
            print(f'gwt-film: film {film} already carries another ark; nothing was written', file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps({'film': film, 'ark': ark, 'date': recorded, 'result': result,
                              'file': str(path)}, ensure_ascii=False))
        else:
            print(f'{film}\t{ark}\t{result}')
        return 0
    if args.date is not None:
        raise ValueError('--date is only used when recording with --ark')
    rows = read_films(path)
    if film not in rows:
        print(f'gwt-film: film {film} has no ark recorded; record it once with --ark', file=sys.stderr)
        return 1
    ark, when = rows[film]
    if args.json:
        print(json.dumps({'film': film, 'ark': ark, 'date': when, 'file': str(path)},
                         ensure_ascii=False))
    else:
        print(ark)
    return 0


def cmd_fsview(args):
    """Build the FamilySearch viewer URL from --ark or a recorded --film, optionally checked against --map."""
    if args.ark is None and not args.film:
        raise ValueError('give --ark, or --film with its ark recorded by gwt-film ark')
    if args.ark is not None:
        ark = parse_ark(args.ark)
    else:
        film = parse_film_id(args.film)
        rows = read_films(films_path(args.films_file))
        if film not in rows:
            raise ValueError(f'film {film} has no ark recorded; record it once with gwt-film ark --film {film} --ark ...')
        ark = rows[film][0]
    image = parse_image(args.image)
    print(viewer_url(ark, image))
    ok = False
    if args.map:
        ref = read_map(args.map).get(image, '')
        ok = bool(ARK.search(ref.strip())) and parse_ark(ref) == ark
        print(f'checked in the arkmap: image {image}' if ok else
              f'does NOT match: the arkmap gives {ref or "nothing"} for image {image}')
    else:
        print('unchecked: pass --map (an arkmap saved with gwt-film arks-save)')
    return 0 if ok else 1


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
    ak = sub.add_parser('ark', help='record a film once with its FamilySearch ark, or look up a recorded ark')
    ak.add_argument('--film', required=True, help='the film (DGS) identifier')
    ak.add_argument('--ark', help='3:1:XXXX-XXXX, alone or in a URL: records it in the film-arks map')
    ak.add_argument('--file', help='the film-arks map (default $GWT_STATE_DIR/film-arks.tsv, else XDG state dir)')
    ak.add_argument('--date', help='recording date as YYYY-MM-DD (default: today)')
    ak.add_argument('--json', action='store_true')
    ak.set_defaults(fn=cmd_ark)
    fv = sub.add_parser('fsview', help='build the FamilySearch viewer URL for an ark or recorded film and image')
    fv.add_argument('--ark', help='the ark of the film; omit when --film has one recorded')
    fv.add_argument('--image', required=True, help='1-based image number')
    fv.add_argument('--film', help='the film (DGS) to look up in the film-arks map')
    fv.add_argument('--films-file', help='the film-arks map (default $GWT_STATE_DIR/film-arks.tsv, else XDG state dir)')
    fv.add_argument('--map', help='arkmap TSV that confirms the image exists with that ark')
    fv.set_defaults(fn=cmd_fsview)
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
    v2 = sub.add_parser('arks-save', help='write the references of a saved image list into the arkmap')
    v2.add_argument('result')
    v2.add_argument('--map', required=True, help='arkmap TSV to create or extend; existing rows are never renumbered')
    v2.set_defaults(fn=cmd_arks_save)
    v = sub.add_parser('images-save', help='write the images of a local JSON file as files')
    v.add_argument('result')
    v.add_argument('--film', required=True)
    v.add_argument('--out', required=True)
    v.add_argument('--force', action='store_true', help='overwrite files that already exist')
    v.set_defaults(fn=cmd_images_save)
    c = sub.add_parser('images-check', help='list the sha256 of the saved images of a film and the pages that are a copy of another')
    c.add_argument('--film', required=True)
    c.add_argument('--out', required=True, help='the folder images-save wrote to')
    c.set_defaults(fn=cmd_images_check)
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError) as exc:
        print('gwt-film:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
