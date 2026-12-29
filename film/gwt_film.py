#!/usr/bin/env python3
"""gwt-film: find the image that shows a folio in a filmed register, when the offset drifts.

A parish register index (the church's own, ordered by first name) points at a folio: "baptism of X, f. 160 v".
The film is a run of images, and image numbers do not match folios: a cover, a title page and two-page spreads
shift them, and the shift is not constant — it drifts by one or more inside a single film. This tool keeps the
anchors you have verified (image N shows folio F, side r or v) and says which image to open next for a target
folio, in order, with the drift between your anchors widening the candidate window. It is offline: the Python never
fetches an image (`images-js` only prints a script for a browser tab). A person or a browser opens the image, reads the printed folio, and adds it as an anchor.

  gwt-film add    --film F --image N --folio 160 --side v [--note "..."]   anchor: image N shows f.160 v
  gwt-film locate --film F --folio 160 --side v [--map arkmap.tsv]         images to open, best first
  gwt-film locate --film F --folio 160 --one-per-folio [--map arkmap.tsv]  one image, when every anchor agrees
  gwt-film show   --film F                                                 anchors, offsets and drift
  gwt-film arks   --film F --map arkmap.tsv --image N [N...]               the reference of each image
  gwt-film arks   --film F --map arkmap.tsv --range 684-899                the reference of each image in a range,
                                                                           with the images the map lacks, as ranges
  gwt-film arks-js --url-template 'https://HOST/PATH?offset={offset}' --count 2438
                                                                           a script for a signed-in tab that walks the
                                                                           film's paged image list slowly, page by page
  gwt-film arks-save RESULT.json --map arkmap.tsv                      the saved children/walk result into the arkmap,
                                                                           images numbered in list order from 1

  gwt-film images-js --film F --map arkmap.tsv --range 684-690 --url-template 'https://HOST/PATH/{ref}/full/{w},/0/default.jpg'
                                                                           a script for a signed-in tab that reads
                                                                           those images slowly, one at a time
  gwt-film images-save RESULT.json --film F --out DIR                     the saved result back into image files
  gwt-film images-check --film F --out DIR                                the sha256 of each saved image; a page that is
                                                                           a copy of another one is named

An arkmap is a TSV with a header row: image, then the site's per-image reference (an ark, a manifest id, any
string the archive's viewer or API takes). gwt-film never builds archive URLs: hosts and path shapes change
between sessions, so the agent owns URL construction and this file owns the numbers.

Sides: r is recto, v is verso. A folio runs recto then verso, so f.160 v comes before f.161 r; a two-page
spread shows one verso (left) and one recto (right), and one image can carry two anchors.

The log is a TSV: --log, else $GWT_FILM, else ./films.tsv. Standard library only.
"""
import argparse, base64, datetime, hashlib, json, os, re, sys, tempfile
from pathlib import Path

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


MIN_SPAN = 5   # folios between two anchors before their rate means anything


def rates(marks):
    """[(folio a, folio b, folios per image)] between consecutive anchors far enough apart to measure."""
    out, start = [], None
    for n, s, image in marks:
        if start is None:
            start = (n, s, image)
            continue
        span = (folio_index(n, s) - folio_index(start[0], start[1])) / 2
        if span >= MIN_SPAN and image > start[2]:
            out.append((start[0], n, span / (image - start[2])))
            start = (n, s, image)
    return out


def foliation_warning(marks):
    """A message when the book does not show about one folio per image, or its rate changes; else None."""
    found = rates(marks)
    values = [r for _, _, r in found]
    if not values or (all(0.8 <= r <= 1.25 for r in values) and max(values) <= 1.25 * min(values)):
        return None
    detail = ', '.join(f'{r:.1f} between f.{a} and f.{b}' for a, b, r in found)
    return f'folios per image: {detail}. The foliation is not one per image: anchor near the folio you want'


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
    found = rates(marks)
    if found and not (lo and hi) and (lo or hi):
        rate = (found[-1] if lo else found[0])[2]
        if not 0.8 <= rate <= 1.25:   # extrapolating one image per folio would miss by the whole difference
            near = lo or hi
            d_pred, radius = near[2] + (number - near[0]) / rate - number, 2
            why = f'{rate:.1f} folios per image measured next to {fmt(near[0], near[1])} (image {near[2]}); radius 2'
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
    if warning := foliation_warning(anchors(rows, film)):
        print(warning, file=sys.stderr)
    return 0


def spread_review(marks, number, side):
    """A single-face anchor that would border the target on a two-page spread."""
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
                  f'Only {fmt(n, s)} is recorded there; {fmt(number, side)} is not confirmed.',
                  file=sys.stderr)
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
    if warning := foliation_warning(marks):
        print(warning)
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


ARKS_JS = r"""(async () => {
  // gwt-film arks-js: paste in the console of a tab already open on the archive's site. Read only, one page at a time.
  const CFG = __CFG__;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const state = { pages: [], stopped: null, done: false };
  window.gwtArks = state;
  const origin = new URL(CFG.url.split('{offset}').join('0')).origin;
  if (location.origin !== origin) { state.stopped = 'open a tab on ' + origin + ' first: the walk reads with its session'; return state; }
  const last = CFG.start + CFG.count;
  for (let offset = CFG.start; offset < last; offset += CFG.pageSize) {
    const url = CFG.url.split('{offset}').join(String(offset));
    let res;
    try { res = await fetch(url, { credentials: 'same-origin' }); }
    catch (e) { state.stopped = 'network error at offset ' + offset + ': ' + e; return state; }
    if (res.status !== 200) { state.stopped = 'http ' + res.status + ' at offset ' + offset; return state; }
    const type = (res.headers.get('content-type') || '').split(';')[0].trim();
    if (!type.includes('json')) { state.stopped = 'offset ' + offset + ' came back as ' + (type || 'no type') + ', not JSON (a challenge page?)'; return state; }
    let body;
    try { body = await res.json(); }
    catch (e) { state.stopped = 'offset ' + offset + ' is not JSON: ' + e; return state; }
    state.pages.push({ offset, body });
    if (offset + CFG.pageSize < last) await sleep(CFG.pause * 1000);
  }
  state.done = true;
  return state;
})();
"""

MAX_COUNT = 10000
MAX_PAGE_SIZE = 300
MIN_PAUSE = 3


def arks_script(url_template, start, count, page_size, pause):
    cfg = {'url': url_template, 'start': start, 'count': count, 'pageSize': page_size, 'pause': pause}
    return ARKS_JS.replace('__CFG__', json.dumps(cfg))


def cmd_arks_js(args):
    if not args.url_template.startswith('https://') or '{offset}' not in args.url_template:
        raise ValueError('--url-template is an https address with {offset} where the page offset goes')
    if re.search(r"""[\s"'<>`\\]""", args.url_template):
        raise ValueError('--url-template has a character that does not belong in an address')
    if args.start < 0:
        raise ValueError('--start is 0 or more')
    if args.count < 1 or args.count > MAX_COUNT:
        raise ValueError(f'--count is between 1 and {MAX_COUNT}')
    if args.page_size < 1 or args.page_size > MAX_PAGE_SIZE:
        raise ValueError(f'--page-size is between 1 and {MAX_PAGE_SIZE}')
    if args.pause < MIN_PAUSE:
        raise ValueError(f'--pause is at least {MIN_PAUSE} seconds: the archive serves one page at a time')
    print(arks_script(args.url_template, args.start, args.count, args.page_size, args.pause))
    return 0


def result_refs(data):
    """The per-image references of a saved arks-js / children result, in list order.

    Accepts the archive's children body (a list of groups, each with a childIds list)
    or an arks-js walk result ({pages: [{offset, body}]}), where each page body is a
    children body or a plain list of reference strings.
    """
    if isinstance(data, dict) and isinstance(data.get('pages'), list):
        bodies = []
        for page in data['pages']:
            if not isinstance(page, dict) or 'body' not in page:
                raise ValueError('a page of the walk result has no body')
            bodies.append(page['body'])
    else:
        bodies = [data]
    refs = []
    for body in bodies:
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


def cmd_arks_save(args):
    with open(args.result, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = json.load(fh)
    refs = result_refs(data)
    if not refs:  # an empty capture must not create a map
        raise ValueError('no image references in the result')
    if len(set(refs)) != len(refs):
        raise ValueError('the result repeats a reference: a bad capture, the numbering would drift')
    for ref in refs:
        if not SAFE_REF.fullmatch(ref):
            raise ValueError('a reference has a character that does not belong in an address: ' + ref[:20])
    refs = dict(enumerate(refs, 1))  # the viewer numbers images from 1, in list order
    have = read_map(args.map) if os.path.exists(args.map) else {}
    clash = [n for n in refs if n in have and have[n] != refs[n]]
    if clash:
        raise ValueError(f'{args.map} already gives image(s) {", ".join(map(str, clash[:5]))} another reference: never renumbered')
    new = [n for n in refs if n not in have]
    if new:
        merged = dict(have)
        for n in new:
            merged[n] = refs[n]
        with open(args.map, 'w', encoding='utf-8') as fh:  # skipcq: PTC-W6004
            fh.write('image\tref\n')
            for n in sorted(merged):
                fh.write(f'{n}\t{merged[n]}\n')
    print(f'{len(refs)} image reference(s) in the result, {len(new)} new in {args.map}')
    return 0


IMAGES_JS = r"""(async () => {
  // gwt-film images-js: paste in the console of a tab already open on the archive's site. Read only, one image at a time.
  const CFG = __CFG__;
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const state = { images: {}, missing: [], confirm: {}, width: CFG.other, stopped: null, done: false };
  window.gwtImages = state;
  const origin = new URL(CFG.items[0].url).origin;
  if (location.origin !== origin) { state.stopped = 'open a tab on ' + origin + ' first'; return state; }
  for (let i = 0; i < CFG.items.length; i++) {
    const item = CFG.items[i];
    let res;
    try { res = await fetch(item.url, { credentials: 'same-origin' }); }
    catch (e) { state.stopped = 'network error on image ' + item.image + ': ' + e; return state; }
    if (res.status === 404) { state.missing.push(item.image); if (i < CFG.items.length - 1) await sleep(CFG.pause * 1000); continue; }
    if (res.status !== 200) { state.stopped = 'http ' + res.status + ' on image ' + item.image; return state; }
    const type = (res.headers.get('content-type') || '').split(';')[0].trim();
    if (!type.startsWith('image/')) { state.stopped = 'image ' + item.image + ' came back as ' + (type || 'no type') + ', not an image (a challenge page?)'; return state; }
    const bytes = new Uint8Array(await (await res.blob()).arrayBuffer());
    if (bytes.length < CFG.minBytes) { state.stopped = 'image ' + item.image + ' is only ' + bytes.length + ' bytes: a placeholder, past the last image?'; return state; }
    let bin = '';
    for (let k = 0; k < bytes.length; k += 8192) bin += String.fromCharCode.apply(null, bytes.subarray(k, k + 8192));
    const data = 'data:' + type + ';base64,' + btoa(bin);
    const twin = Object.keys(state.images).find(k => state.images[k] === data);
    state.images[item.image] = data;
    if (twin !== undefined && item.other) {   // the same bytes at one size prove nothing: ask both at another
      for (const other of [CFG.items.find(x => String(x.image) === twin), item]) {
        await sleep(CFG.pause * 1000);
        let again;
        try { again = await fetch(other.other, { credentials: 'same-origin' }); }
        catch (e) { state.stopped = 'network error on image ' + other.image + ': ' + e; return state; }
        if (again.status !== 200) { state.stopped = 'http ' + again.status + ' on image ' + other.image; return state; }
        const b = new Uint8Array(await (await again.blob()).arrayBuffer());
        let s = '';
        for (let k = 0; k < b.length; k += 8192) s += String.fromCharCode.apply(null, b.subarray(k, k + 8192));
        state.confirm[other.image] = btoa(s);
      }
    }
    if (i + 1 < CFG.items.length) await sleep(CFG.pause * 1000);
  }
  state.done = true;
  return state;
})();
"""

SAFE_REF = re.compile(r'[A-Za-z0-9._~:/%-]+')
MAX_IMAGES = 40
MIN_BYTES = 2000


def images_script(items, pause, other=None):
    cfg = {'items': items, 'pause': pause, 'minBytes': MIN_BYTES, 'other': other}
    return IMAGES_JS.replace('__CFG__', json.dumps(cfg))


def cmd_images_js(args):
    if not args.url_template.startswith('https://') or '{ref}' not in args.url_template:
        raise ValueError('--url-template is an https address with {ref} where the image reference goes (and {w} for the width)')
    if re.search(r"""[\s"'<>`\\]""", args.url_template):
        raise ValueError('--url-template has a character that does not belong in an address')
    if args.pause < 3:
        raise ValueError('--pause is at least 3 seconds: the archive serves one image at a time')
    if args.width < 100 or args.width > 4000:
        raise ValueError('--width is between 100 and 4000')
    region = args.region or 'full'
    if args.region and ('{region}' not in args.url_template or not re.fullmatch(r'(pct:)?[0-9.]+(,[0-9.]+){3}', region)):
        raise ValueError('--region is x,y,w,h or pct:x,y,w,h, and --url-template needs {region} for it')
    refs = read_map(args.map)
    want = list(args.image or [])
    if args.range:
        lo, hi = parse_range(args.range)
        want += range(lo, hi + 1)
    if not want:
        raise ValueError('images-js needs --image or --range')
    want = list(dict.fromkeys(want))
    if len(want) > MAX_IMAGES:
        raise ValueError(f'at most {MAX_IMAGES} images per script, {len(want)} asked: split the range')
    lack = [n for n in want if n not in refs]
    if lack:
        raise ValueError(f'{args.film}: image(s) not in {args.map}: {", ".join(as_ranges(lack))}')
    items = []
    for n in want:
        if not SAFE_REF.fullmatch(refs[n]):
            raise ValueError(f'image {n}: the reference has a character that does not belong in an address')
        url = args.url_template.replace('{ref}', refs[n]).replace('{region}', region)
        items.append({'image': n, 'url': url.replace('{w}', str(args.width))})
        if '{w}' in url:
            items[-1]['other'] = url.replace('{w}', str(args.width - 100 if args.width >= 200 else args.width + 100))
    other = None
    if '{w}' in args.url_template:
        other = args.width - 100 if args.width >= 200 else args.width + 100
    print(images_script(items, args.pause, other))
    return 0


WRAPPERS = ('structured', 'structuredContent', 'content', 'result', 'text')


def images_result(data, depth=0):
    """The object with `images`, also when a background job hands it back as a JSON string inside `content`."""
    if depth > 6:
        return None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return None
    if isinstance(data, dict) and isinstance(data.get('images'), dict):
        return data
    inner = data if isinstance(data, list) else [data.get(k) for k in WRAPPERS] if isinstance(data, dict) else []
    for item in inner:
        found = images_result(item, depth + 1)
        if found is not None:
            return found
    return None


def cmd_images_save(args):
    with open(args.result, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        data = images_result(json.load(fh))
    images = data.get('images') if isinstance(data, dict) else None
    if not isinstance(images, dict):
        raise ValueError('not an images result: want a JSON object with an images object')
    film = re.sub(r'[^A-Za-z0-9._-]', '_', args.film)
    decoded = []
    for key, url in images.items():
        m = re.fullmatch(r'data:image/(jpeg|png|webp|gif);base64,([A-Za-z0-9+/=]+)', url if isinstance(url, str) else '')
        if not key.isdigit() or not m:
            raise ValueError('image ' + key[:20] + ': not a number with a base64 image')
        decoded.append((f"{film}-{int(key):04d}.{'jpg' if m.group(1) == 'jpeg' else m.group(1)}", m.group(2)))
    os.makedirs(args.out, exist_ok=True)
    seen = {}       # sha256 -> the first image number that has it, from the files already in the folder
    start = set()   # the image numbers already in the folder before this run
    for num, _path, sha in disk_hashes(args.out, film):
        seen.setdefault(sha, num)
        start.add(num)
    written, refused = 0, []
    confirm = data.get('confirm') if isinstance(data.get('confirm'), dict) else {}
    for name, payload in sorted(decoded, key=lambda d: d[0]):
        num = int(re.search(r'-(\d{4})\.\w+$', name).group(1))
        data_bytes = base64.b64decode(payload)
        sha = hashlib.sha256(data_bytes).hexdigest()
        twin = seen.get(sha, num)
        if twin != num and confirm.get(str(num)) and confirm.get(str(twin)) and confirm[str(num)] != confirm[str(twin)]:
            print(f'note: images {twin} and {num} are the same file at one size and differ at width {data.get("width")}: '
                  'two views, both kept', file=sys.stderr)
        elif twin != num:       # the archive answered with a page that is already here
            where = 'already in the folder' if seen[sha] in start else 'earlier in this run'
            sizes = (f'also at width {data.get("width")}' if confirm.get(str(num)) and confirm.get(str(twin))
                     else 'at one size only: read both again in one images-js run to confirm')
            print(f'duplicate: image {num} is the same file as image {seen[sha]} ({where}); not written, compared {sizes}. '
                  f'Image {seen[sha]} was kept as it is: open both to see which one is the real page', file=sys.stderr)
            refused.append((num, sha, seen[sha]))
            continue
        name = os.path.join(args.out, name)
        if os.path.exists(name) and not args.force:
            print('exists, kept', name)
            continue
        with open(name, 'wb') as fh:  # skipcq: PTC-W6004
            fh.write(data_bytes)
        seen[sha] = num
        print('wrote', name)
        written += 1
    absent = [n for n in data.get('missing') or [] if isinstance(n, int)]
    write_hashes(args.out, film, refused, absent)
    if absent:
        print(f"{len(absent)} view(s) do not exist (http 404): {', '.join(as_ranges(absent))}", file=sys.stderr)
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
        m = re.fullmatch(re.escape(film) + r'-(\d{4})\.(?:jpg|png|webp|gif)', entry)
        if m:
            path = os.path.join(folder, entry)
            with open(path, 'rb') as fh:
                rows.append((int(m.group(1)), path, hashlib.sha256(fh.read()).hexdigest()))
    return sorted(rows)


def known_absent(folder, film):
    """The views an earlier run recorded as not existing, from the hashes file."""
    path = os.path.join(folder, film + '.hashes.tsv')
    if not os.path.exists(path):
        return set()
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        return {int(c[0]) for c in (line.rstrip('\n').split('\t') for line in fh)
                if len(c) == 4 and c[3] == 'no such view' and c[0].isdigit()}


def hash_rows(folder, film, refused=(), absent=()):
    """One row per image: number, sha256, the earlier image with the same bytes (or empty) and whether the file is
    on disk. A refused copy (never written) is a row of its own."""
    first, rows = {}, []
    for num, _path, sha in disk_hashes(folder, film):
        of = first.setdefault(sha, num)
        rows.append((num, sha, '' if of == num else of, 'on disk'))
    rows += [(num, sha, of, 'not written') for num, sha, of in refused]
    have = {r[0] for r in rows}
    rows += [(num, '', '', 'no such view') for num in (known_absent(folder, film) | set(absent)) - have]
    return sorted(rows, key=lambda r: (r[0], r[3]))


def write_hashes(folder, film, refused=(), absent=()):
    """`<film>.hashes.tsv` in the folder: image, sha256, duplicate_of, state. Rewritten whole, sorted."""
    path = os.path.join(folder, film + '.hashes.tsv')
    rows = hash_rows(folder, film, refused, absent)  # read before the file is truncated
    with open(path, 'w', encoding='utf-8') as fh:  # skipcq: PTC-W6004
        fh.write('image\tsha256\tduplicate_of\tstate\n')
        for r in rows:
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


CAPTURE_FIELDS = ('date', 'parents', 'spouse', 'place', 'margin', 'signature', 'body')
CAPTURE_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')
CAPTURE_HASH = re.compile(r'[0-9a-f]{64}')


def _capture_scope(row):
    if not isinstance(row, dict) or any(not isinstance(row.get(key), str) or not CAPTURE_ID.fullmatch(row[key])
                                       for key in ('unit', 'entry')):
        raise ValueError('expected opaque unit and act keys')
    folio, side = row.get('folio'), row.get('side')
    if type(folio) is not int or folio < 1 or side not in SIDES:
        raise ValueError('expected a positive folio and r/v side')
    return row['unit'], folio, side, row['entry']


def _capture_fields(raw):
    if not isinstance(raw, list) or any(field not in CAPTURE_FIELDS for field in raw) or len(raw) != len(set(raw)):
        raise ValueError('expected distinct supported reading fields')
    return frozenset(raw)


def _capture(row):
    scope = _capture_scope(row)
    key, digest = row.get('capture'), row.get('sha256')
    attest, kind = row.get('same_original_verified'), row.get('kind')
    if (not isinstance(key, str) or not CAPTURE_ID.fullmatch(key) or not isinstance(digest, str)
            or not CAPTURE_HASH.fullmatch(digest) or type(attest) is not bool
            or kind not in ('same-leaf-facsimile', 'copy', 'reconstruction', 'unknown')):
        raise ValueError('expected capture id, digest and original provenance attestation')
    return key, (scope, digest, attest, kind, _capture_fields(row.get('readable')))


def capture_complement(raw):
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected capture complement schema_version 1')
    target, needed = _capture_scope(raw.get('target')), _capture_fields(raw.get('needed'))
    first_id, first = _capture(raw.get('baseline'))
    alternates = raw.get('alternatives')
    if not isinstance(alternates, list) or len(alternates) > 1000:
        raise ValueError('expected a list of known alternate captures')
    result = dict(schema_version=1, status='insufficient-baseline', missing=[], candidates=[],
                  scope='same-original rereading only; not an independent record or verified transcription')
    if first[0] != target or not first[2] or first[3] != 'same-leaf-facsimile':
        return result
    missing = needed - first[4]
    if not missing:
        return dict(result, status='nothing-requested-to-reread')
    known = {first_id: first}
    by_image = {}
    for row in alternates:
        cap_id, record = _capture(row)
        if cap_id in known and known[cap_id] != record:
            raise ValueError('conflicting metadata for a capture id')
        known[cap_id] = record
        scope, digest, attested, kind, readable = record
        if scope != target or digest == first[1] or not attested or kind != 'same-leaf-facsimile':
            continue
        by_image.setdefault(digest, {})[cap_id] = readable
    options = []
    for citations in by_image.values():
        if len(set(citations.values())) != 1:
            continue
        key = min(citations)
        gained = missing & citations[key]
        if gained:
            options.append(dict(capture=key, review_fields=sorted(gained)))
    return dict(result, status='review-alternative-capture' if options else 'no-verified-complement',
                missing=sorted(missing), candidates=sorted(options, key=lambda x: x['capture']))


def _capture_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key in capture JSON')
        obj[key] = value
    return obj


def cmd_capture_complement(args):
    with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        report = capture_complement(json.load(fh, object_pairs_hook=_capture_json))
    print(json.dumps(report, ensure_ascii=False))
    return 0


ARK = re.compile(r'(?:ark:/61903/)?([123]:[12]:[A-Z0-9]{2,}(?:-[A-Z0-9]+)*)(?![A-Za-z0-9-])')
VIEWER = 'https://www.familysearch.org/ark:/61903/'


def parse_ark(text):
    found = ARK.search(text or '')
    if not found:
        raise SystemExit(f'bad ark {text!r}: want 3:1:XXXX-XXXX, alone or in an address')
    return found.group(1)


def viewer_url(ark, image):
    """The viewer counts images from 0: image 66 is ?i=65."""
    return f'{VIEWER}{ark}?i={image - 1}'


FILMS_FILE = 'film-arks.tsv'  # not films.tsv: that is the anchor log
FILM_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{2,60}', re.ASCII)
FILMS_HEADER = 'film\tark\trecorded\n'


def films_path(explicit=None):
    """Where the film to ark map lives: the file given, else $GWT_STATE_DIR/films.tsv, else the usual state dir."""
    if explicit is not None:
        return Path(explicit)
    return Path(os.environ.get('GWT_STATE_DIR') or Path.home() / '.local' / 'state' / 'gwt') / FILMS_FILE


def read_films(path):
    """{film: (ark, recorded)}. A missing file is an empty map; a row that is not film, ark and date is refused,
    because a half-read map would open another film without saying so."""
    if not path.is_file():
        return {}
    rows = {}
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip() or (number == 1 and line.split('\t')[0] == 'film'):
            continue
        cells = line.split('\t')
        if len(cells) != 3 or not FILM_ID.fullmatch(cells[0]) or not ARK.fullmatch(cells[1]):
            raise SystemExit(f'{path}: line {number} is not film, ark and date')
        rows[cells[0]] = (cells[1], cells[2])
    return rows


def record_film(path, film, ark, today):
    """One film keeps one ark: 'added', 'already' for the same pair, 'conflict' for another ark, and then nothing is
    written."""
    rows = read_films(path)
    if film in rows:
        return 'already' if rows[film][0] == ark else 'conflict'
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists() or not path.read_text(encoding='utf-8').strip()
    with path.open('a', encoding='utf-8') as fh:
        if fresh:
            fh.write(FILMS_HEADER)
        fh.write(f'{film}\t{ark}\t{today}\n')
    return 'added'


def cmd_ark(args):
    """`ark`: record a film once with its ark, or give the ark back so the viewer address can be built."""
    path = films_path(args.file)
    if args.ark is not None:
        ark = parse_ark(args.ark)
        today = args.fecha or datetime.date.today().isoformat()
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', today):
            raise SystemExit('--fecha goes as 2026-12-28')
        result = record_film(path, args.film, ark, today)
        if result == 'conflict':
            raise SystemExit(f'film {args.film} already carries another ark; nothing was written')
        print(json.dumps({'film': args.film, 'ark': ark, 'fecha': today, 'resultado': result,
                          'fichero': str(path)}, ensure_ascii=False) if args.json
              else f'{args.film}\t{ark}\t{result}')
        return 0
    rows = read_films(path)
    if args.film not in rows:
        raise SystemExit(f'film {args.film} has no ark recorded; record it once with --ark')
    ark, when = rows[args.film]
    print(json.dumps({'film': args.film, 'ark': ark, 'fecha': when, 'fichero': str(path)},
                     ensure_ascii=False) if args.json else ark)
    return 0


def volumes(path, film, image):
    """(tomo, waypoint) of every row of the volumes table that holds this image of this film."""
    import csv
    with open(path, encoding='utf-8-sig', newline='') as fh:
        rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
    try:
        return [(r['tomo'], r['waypoint']) for r in rows
                if r['film'] == film and int(r['first']) <= image <= int(r['last'])]
    except (KeyError, TypeError, ValueError):
        raise SystemExit(f'{path}: want the TSV columns film, first, last, tomo, waypoint') from None


def cmd_fsview(args):
    if not args.ark and not args.film:
        raise SystemExit('give --ark, or --film with its ark recorded by `gwt-film ark`')
    if args.ark:
        ark = parse_ark(args.ark)
    else:
        rows = read_films(films_path(args.films_file))
        if args.film not in rows:
            raise SystemExit(f'film {args.film} has no ark recorded; record it once with `gwt-film ark --film ... --ark ...`')
        ark = rows[args.film][0]
    image = parse_image(args.image)
    print(viewer_url(ark, image))
    ok = False
    if args.map:
        ref = read_map(args.map).get(image, '')
        ok = bool(ARK.search(ref)) and parse_ark(ref) == ark
        print(f'checked in the arkmap: image {image}' if ok else
              f'does NOT match: the arkmap gives {ref or "nothing"} for image {image}')
    else:
        print('unchecked: pass --map (an arkmap saved with gwt-film arks-save)')
    if args.tomos:
        if not args.film:
            raise SystemExit('--tomos needs --film')
        found = volumes(args.tomos, args.film, image)
        for tomo, waypoint in found:
            print(f'tomo {tomo}\twaypoint {waypoint}')
        if not found:
            print('unknown volume: no row of --tomos covers that image')
            ok = False
    return 0 if ok else 1


SHEET = ('libro', 'vue', 'folio', 'lado', 'caras', 'quien', 'fecha')


def cmd_folio(args):
    """The shared folio map of a book: ask it, or add what you read on an image. Same sheet as gwt-viewmap."""
    import csv, datetime, fcntl
    import gwt_viewmap as vm
    sheet = args.sheet or os.environ.get('GWT_FOLIOS') or 'folios.tsv'
    reading = args.image is not None and args.folio is not None
    number = None if args.folio is None else parse_folio(args.folio)
    image = None if args.image is None else parse_image(args.image)
    side = None if args.side is None else parse_side(args.side)
    if number is not None and side is None:
        raise SystemExit('--folio needs --side')
    if reading:
        if not args.reader:
            raise SystemExit('adding a reading needs --reader')
        if any(c in args.book + args.reader for c in '\t\r\n'):
            raise SystemExit('no tabs or line breaks in --book or --reader')
        with open(sheet + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            rows = (vm.read_table(sheet, vm.FOLIOS) if os.path.exists(sheet) else [])
            if rows is None:
                return 2
            mine = [r for r in rows if r['libro'] == args.book]
            if any(r['caras'] != str(args.faces) for r in mine):
                raise SystemExit('this book is noted with another number of faces per image')
            before = [r for r in mine if r['vue'] == str(image)]
            if before and (before[-1]['folio'], before[-1]['lado']) != (str(number), side) and not args.correct:
                r = before[-1]
                print(f'image {image} is already noted as f.{r["folio"]} {r["lado"]} by {r.get("quien") or "?"}; '
                      'look again, then --correct', file=sys.stderr)
                return 1
            rows.append(dict(zip(SHEET, (args.book, image, number, side, args.faces, args.reader,
                                         datetime.date.today().isoformat()))))
            with open(sheet + '.tmp', 'w', encoding='utf-8', newline='') as fh:
                w = csv.DictWriter(fh, SHEET, delimiter='\t', lineterminator='\n', extrasaction='ignore')
                w.writeheader()
                w.writerows(rows)
            os.replace(sheet + '.tmp', sheet)
        return 0
    if image is not None:
        return vm.cmd_folio(argparse.Namespace(hoja=sheet, libro=args.book, vue=image))
    if number is not None:
        return vm.cmd_vista(argparse.Namespace(hoja=sheet, libro=args.book, folio=number, lado=side))
    raise SystemExit('give --image (which folio), --folio --side (which image), or all with --reader to add')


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
    fv = sub.add_parser('fsview', help='the viewer address of an ark and image, checked against an arkmap, with its volume')
    fv.add_argument('--ark', help='the ark of the film; leave it out when --film has one recorded')
    fv.add_argument('--image', required=True)
    fv.add_argument('--map', help='the arkmap that proves the image exists')
    fv.add_argument('--tomos', help='TSV film, first, last, tomo, waypoint')
    fv.add_argument('--film', help='the film (DGS): for --tomos, and to take the ark from the film map')
    fv.add_argument('--films-file', help='the film map (default $GWT_STATE_DIR/film-arks.tsv, else the state dir)')
    fv.set_defaults(fn=cmd_fsview)
    ak = sub.add_parser('ark', help='record a film once with its ark, or give the ark of a film already recorded')
    ak.add_argument('--film', required=True, help='the film (DGS) as the catalogue shows it')
    ak.add_argument('--ark', help='3:1:XXXX-XXXX, alone or in an address: records it in the film map')
    ak.add_argument('--file', help='the map (default $GWT_STATE_DIR/film-arks.tsv, else the state dir)')
    ak.add_argument('--fecha', help='the day it is recorded (default: today)')
    ak.add_argument('--json', action='store_true')
    ak.set_defaults(fn=cmd_ark)
    fo = sub.add_parser('folio', help='the shared folio map of a book: ask it, or add a reading')
    fo.add_argument('--sheet', help='default $GWT_FOLIOS or ./folios.tsv; keep it in git')
    fo.add_argument('--book', required=True)
    fo.add_argument('--image')
    fo.add_argument('--folio')
    fo.add_argument('--side', help='r or v')
    fo.add_argument('--faces', type=int, choices=(1, 2), default=2, help='faces per image (default 2)')
    fo.add_argument('--reader', help='who read it; needed to add')
    fo.add_argument('--correct', action='store_true', help='replace an earlier reading of this image')
    fo.set_defaults(fn=cmd_folio)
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
    w = sub.add_parser('arks-js', help='print a script for a signed-in tab that walks a paged image list slowly, page by page')
    w.add_argument('--url-template', required=True, help='https address with {offset} where the page offset goes; you own the host and path')
    w.add_argument('--count', type=int, required=True, help='images the list covers; the walk stops past start + count')
    w.add_argument('--start', type=int, default=0, help='offset of the first page (default 0; resume here after a stop)')
    w.add_argument('--page-size', type=int, default=100, help='images per page, the offset step (default 100, at most 300)')
    w.add_argument('--pause', type=float, default=10, help='seconds between pages (default 10, at least 3)')
    w.set_defaults(fn=cmd_arks_js)
    v2 = sub.add_parser('arks-save', help='write the references of a saved children/walk result into the arkmap')
    v2.add_argument('result')
    v2.add_argument('--map', required=True, help='arkmap TSV to create or extend; existing rows are never renumbered')
    v2.set_defaults(fn=cmd_arks_save)
    j = sub.add_parser('images-js', help='print a script for a signed-in tab that reads images slowly, one at a time')
    j.add_argument('--film', required=True)
    j.add_argument('--map', required=True, help='arkmap TSV: image and per-image reference')
    j.add_argument('--image', type=parse_image, nargs='+')
    j.add_argument('--range', help='images A-B, both included')
    j.add_argument('--url-template', required=True, help="https address with {ref} (and {w}); you own the host and path")
    j.add_argument('--region', help="the {region} value: x,y,w,h or pct:x,y,w,h (what the server takes)")
    j.add_argument('--width', type=int, default=2000, help='the {w} value (default 2000)')
    j.add_argument('--pause', type=float, default=5, help='seconds between images (default 5, at least 3)')
    j.set_defaults(fn=cmd_images_js)
    v = sub.add_parser('images-save', help='write the images of a saved images-js result as files')
    v.add_argument('result')
    v.add_argument('--film', required=True)
    v.add_argument('--out', required=True)
    v.add_argument('--force', action='store_true', help='overwrite files that already exist')
    v.set_defaults(fn=cmd_images_save)
    c = sub.add_parser('images-check', help='list the sha256 of the saved images of a film and the pages that are a copy of another')
    c.add_argument('--film', required=True)
    c.add_argument('--out', required=True, help='the folder images-save wrote to')
    c.set_defaults(fn=cmd_images_check)
    comp = sub.add_parser('capture-complement', help='find a checked alternate image of the same act for a reread')
    comp.add_argument('manifest', metavar='JSON')
    comp.set_defaults(fn=cmd_capture_complement)
    for command in sub.choices.values():  # --log before or after the command, and each help says so
        command.add_argument('--log', default=argparse.SUPPRESS,
                             help='anchor log TSV (default $GWT_FILM or ./films.tsv); accepted here or before the command')
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError) as exc:
        if args.cmd not in ('arks-js', 'arks-save', 'images-js', 'images-save', 'images-check', 'capture-complement'):
            raise
        print('gwt-film:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
