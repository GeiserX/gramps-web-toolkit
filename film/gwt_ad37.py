"""gwt-ad37: addresses and crop boxes for the public viewer of the Indre-et-Loire departmental archives.

  gwt-ad37 register --ark ARK
  gwt-ad37 list --ark ARK [--count N]
  gwt-ad37 units --base BASE.json [--rest RANGE.json ...]
  gwt-ad37 image --uuid UUID
  gwt-ad37 halves --width W --height H [--target 1500]
  gwt-ad37 scan --count N --every N --width W --height H [--strip 12]
  gwt-ad37 segments --file SEGMENTS.json
  gwt-ad37 gaps --file ACTS.csv [--days 60]

Nothing here touches the network. The addresses are for one request at a time, with a pause, in a browser or by
hand. The viewer serves whole images only: `halves` gives the boxes to cut a double page locally.
"""
import argparse
import csv
import datetime
import json
import re
import sys
from pathlib import Path

from gwt_landing import SOURCES, compare_landing, landing_objects

HOST = 'https://archives.touraine.fr'
ARK = re.compile(r'[A-Za-z0-9]{12}')
UUID = re.compile(r'[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}')


def check_ark(ark):
    if not ARK.fullmatch(ark):
        raise ValueError('an ark is 12 letters and digits: ' + ark)
    return ark


def register_url(ark):
    return f'{HOST}/ark:/37621/{check_ark(ark)}'


def list_url(ark, count=None):
    """The address of the image list. Without a count it asks for the whole list, which is the only call that
    returns `counts.media`, the true number of views; with a count it asks for that range, which the API caps at
    fifteen and answers as a flat object keyed by index."""
    if count is None:
        return f'{HOST}/visualizer/api?arkName={check_ark(ark)}&group=0'
    if count < 1:
        raise ValueError('the count is at least 1')
    return f'{HOST}/visualizer/api?arkName={check_ark(ark)}&start=0&end={count}&group=0'


def range_url(ark, start, end):
    """The address of one range of the image list: `start` alone is refused, and an `end` past the last view
    answers something else, so the caller asks for a range it knows is inside the unit."""
    if not 0 <= start <= end:
        raise ValueError('a range needs 0 <= start <= end')
    return f'{HOST}/visualizer/api?arkName={check_ark(ark)}&start={start}&end={end}&group=0'


def _view(row):
    """One view of an API answer: its uuid and the addresses the archive serves it at."""
    uuid = row.get('uuid') if isinstance(row, dict) else None
    if not isinstance(uuid, str) or not UUID.fullmatch(uuid):
        raise ValueError('a view without a uuid: ' + repr(row))
    return {'uuid': uuid, 'url': row.get('url') or image_url(uuid), 'native': image_url(uuid)}


def views(base, *rest):
    """Every view of a unit, from the whole-list answer and the ranges that complete it.

    The whole-list answer carries `counts.media`, the true number of views, but its `media` array is cut at
    fifteen; a range answer is a flat object keyed by the index of each view. The views come in index order and
    the answer says how many are still missing, so a short list is never taken for the whole unit."""
    if not isinstance(base, dict) or not isinstance(base.get('media'), list):
        raise ValueError('the whole-list answer has no media array')
    rows = [_view(row) for row in base['media']]
    for answer in rest:
        if not isinstance(answer, dict):
            raise ValueError('a range answer is an object keyed by index')
        keys = sorted((key for key in answer if str(key).isdigit()), key=int)
        if not keys:
            raise ValueError('a range answer has no indexed views: it is not the answer to a start/end call')
        rows.extend(_view(answer[key]) for key in keys)
    total = (base.get('counts') or {}).get('media') if isinstance(base.get('counts'), dict) else None
    if not isinstance(total, int) or isinstance(total, bool):
        raise ValueError('the whole-list answer has no counts.media')
    seen, ordered = set(), []
    for row in rows:
        if row['uuid'] not in seen:
            seen.add(row['uuid'])
            ordered.append(row)
    for i, row in enumerate(ordered, 1):
        row['index'] = i
    return ordered, max(0, total - len(ordered))


def image_url(uuid):
    if not UUID.fullmatch(uuid):
        raise ValueError('an image id is a uuid: ' + uuid)
    return f'{HOST}/images/{uuid}.jpg'


def scan(count, every, width, height, strip):
    """The probe indices through a register (0, every, 2*every, ... up to the last image index) and the
    header-strip box: the top band of each image, where the year or section header is written, so a
    local crop reads the date of a probe without the whole page."""
    if count < 1 or every < 1 or width < 1 or height < 1 or not 1 <= strip <= 100:
        raise ValueError('count, every, width and height must be positive and the strip a percentage from 1 to 100')
    band = max(1, round(height * strip / 100))
    return {'probes': list(range(0, count + 1, every)), 'strip': (0, 0, width, band)}


def halves(width, height, target):
    """The two page boxes (left, top, right, bottom) of a double page, and the size to scale each to."""
    if width < 2 or height < 1 or target < 1:
        raise ValueError('width, height and target must be positive')
    middle = width // 2
    size = (target, round(height * target / middle))
    return {'left': (0, 0, middle, height), 'right': (middle, 0, width, height), 'size': size}

REQUIRED = ('cota', 'segmento', 'ark', 'titulo', 'anios', 'vistas')
OPTIONAL = ('serie_rango', 'pieza_fecha', 'ficha_hija')
DATE = re.compile(r'([0-9]{4})(?:-([0-9]{2})(?:-([0-9]{2}))?)?')


def _span(value):
    """A [first, last] pair of years, or None when it is not one."""
    if (isinstance(value, list) and len(value) == 2
            and all(isinstance(n, int) and not isinstance(n, bool) for n in value)
            and 1000 <= value[0] <= value[1] <= 2100):
        return value
    return None


def check_segments(rows):
    """The problems in a list of segments of a shelf mark; an empty list means the registry is well formed.

    A segment is {cota, segmento, ark, titulo, anios, vistas}: the shelf mark, the name of the piece (a
    volume, a quire), its ark, its title, [first, last] year and its image count. `serie_rango` is the year
    range the catalogue gives to the whole series and `pieza_fecha` the date of this one piece (YYYY,
    YYYY-MM or YYYY-MM-DD): two different things, never merged. `ficha_hija: true` marks a child record that
    carries its own shelf mark; it is a lead, not a reading of the original. Names this code does not know
    are reported, not ignored.
    """
    if not isinstance(rows, list) or not rows:
        return ['the registry is not a non-empty list of segments']
    out, arks, keys = [], {}, {}
    for i, row in enumerate(rows, 1):
        tag = f'segment {i}'
        if not isinstance(row, dict):
            out.append(f'{tag}: not an object')
            continue
        for k in REQUIRED:
            if k not in row:
                out.append(f'{tag}: missing {k}')
        for k in sorted(set(row) - set(REQUIRED) - set(OPTIONAL)):
            out.append(f'{tag}: unknown field {k}')
        for k in ('cota', 'segmento', 'titulo'):
            if k in row and not (isinstance(row[k], str) and row[k].strip()):
                out.append(f'{tag}: {k} must be a non-empty text')
        if 'ark' in row:
            if isinstance(row['ark'], str) and ARK.fullmatch(row['ark']):
                if row['ark'] in arks:
                    out.append(f"{tag}: ark {row['ark']} is already segment {arks[row['ark']]}")
                arks.setdefault(row['ark'], i)
            else:
                out.append(f'{tag}: ark must be 12 letters and digits')
        if 'anios' in row and _span(row['anios']) is None:
            out.append(f'{tag}: anios must be [first, last] years, first <= last')
        if 'vistas' in row and not (isinstance(row['vistas'], int) and not isinstance(row['vistas'], bool) and row['vistas'] >= 1):
            out.append(f'{tag}: vistas must be a whole number of at least 1')
        if 'serie_rango' in row and _span(row['serie_rango']) is None:
            out.append(f'{tag}: serie_rango must be [first, last] years, first <= last')
        if 'ficha_hija' in row and not isinstance(row['ficha_hija'], bool):
            out.append(f'{tag}: ficha_hija must be true or false')
        if 'pieza_fecha' in row:
            m = DATE.fullmatch(row['pieza_fecha']) if isinstance(row['pieza_fecha'], str) else None
            if m:
                try:
                    datetime.date(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1))
                except ValueError:
                    m = None
            if not m:
                out.append(f'{tag}: pieza_fecha must be YYYY, YYYY-MM or YYYY-MM-DD')
            elif _span(row.get('serie_rango')) and not _span(row['serie_rango'])[0] <= int(m.group(1)) <= _span(row['serie_rango'])[1]:
                out.append(f'{tag}: pieza_fecha is outside serie_rango')
        if isinstance(row.get('cota'), str) and isinstance(row.get('segmento'), str):
            key = (row['cota'].strip(), row['segmento'].strip())
            if key in keys:
                out.append(f'{tag}: {key[0]} / {key[1]} is already segment {keys[key]}')
            keys.setdefault(key, i)
    return out

ISO = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})')


def read_acts(rows):
    """The acts of a reading log as (image, date, line) and the problems found, from rows with `image` and `date`.

    `image` is the image number as counted on the viewer (a whole number from 0) and `date` is YYYY-MM-DD, a day
    that exists. A row that is not understood is reported with its line, never skipped without a word.
    """
    acts, problems = [], []
    for line, row in enumerate(rows, 2):
        image, date = (row.get('image') or '').strip(), (row.get('date') or '').strip()
        m = ISO.fullmatch(date)
        try:
            day = datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None
        except ValueError:
            day = None
        if not re.fullmatch(r'[0-9]+', image):
            problems.append(f'line {line}: image must be a whole number from 0: {image!r}')
        elif day is None:
            problems.append(f'line {line}: date must be a real day, YYYY-MM-DD: {date!r}')
        else:
            acts.append((int(image), day, line))
    return acts, problems


def find_gaps(acts, days=60):
    """The pairs of neighbouring acts, in image order, whose dates are more than `days` apart.

    A register runs forward in time, so a long gap between two acts means an act may have been skipped in
    between (a margin strip, a short act squeezed at the foot of a page, a missing quire), and a long jump back
    means loose quires out of order. Each result is (kind, from image, from date, to image, to date, days,
    images between), kind being 'gap' or 'back'. Acts on the same image keep the order they were listed in.
    """
    ordered = sorted(acts, key=lambda a: (a[0], a[2]))
    out = []
    for (i1, d1, _), (i2, d2, _) in zip(ordered, ordered[1:]):
        delta = (d2 - d1).days
        between = max(0, i2 - i1 - 1)
        if delta > days:
            out.append(('gap', i1, d1.isoformat(), i2, d2.isoformat(), delta, between))
        elif -delta > days:
            out.append(('back', i1, d1.isoformat(), i2, d2.isoformat(), -delta, between))
    return out


def cmd_register(args):
    print(register_url(args.ark))
    return 0


def cmd_list(args):
    print(list_url(args.ark, args.count))
    return 0


def cmd_units(args):
    """Print every view of a unit from the saved answers: index, uuid and the native image address."""
    base = json.loads(Path(args.base).read_text(encoding='utf-8'))
    rest = [json.loads(Path(path).read_text(encoding='utf-8')) for path in args.rest or []]
    rows, missing = views(base, *rest)
    for row in rows:
        print(f"{row['index']}\t{row['uuid']}\t{row['native']}")
    if missing:
        print(f'gwt-ad37: {missing} view(s) missing: the whole-list answer has {len(base["media"])} of '
              f'{base["counts"]["media"]} views; ask for the rest with a range and pass it as --rest',
              file=sys.stderr)
        return 1
    return 0


def cmd_vue(args):
    """The viewer counts views from 1, the API and the saved answers index them from 0."""
    if args.vue < 1:
        print('gwt-ad37: the viewer counts views from 1', file=sys.stderr)
        return 2
    index = args.vue - 1
    print(f'vue\t{args.vue}')
    print(f'api_index\t{index}')
    if not args.base:
        print(f'list\t{range_url(args.ark, index, index)}')
        return 0
    try:
        base, *rest = [json.loads(Path(p).read_text(encoding='utf-8-sig'))
                       for p in [args.base, *(args.rest or [])]]
        found = dict(enumerate(base['media']))
        for answer in rest:
            found.update({int(k): v for k, v in answer.items() if str(k).isdigit()})
        row = _view(found[index]) if index in found else None
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        print(f'gwt-ad37: cannot read the saved answers: {exc}', file=sys.stderr)
        return 2
    if row is None:
        print(f'gwt-ad37: view {args.vue} is not in the saved answers', file=sys.stderr)
        return 1
    print(f"uuid\t{row['uuid']}")
    print(f"image\t{row['native']}")
    return 0


def cmd_image(args):
    print(image_url(args.uuid))
    return 0


def cmd_scan(args):
    got = scan(args.count, args.every, args.width, args.height, args.strip)
    print('probes\t' + ' '.join(str(n) for n in got['probes']))
    print('strip\t' + ' '.join(str(n) for n in got['strip']))
    return 0


def cmd_segments(args):
    try:
        with open(args.file, encoding='utf-8-sig') as fh:
            rows = json.load(fh)
    except (OSError, ValueError) as exc:
        raise ValueError(f'cannot read {args.file}: {exc}')
    problems = check_segments(rows)
    for line in problems:
        print(line)
    if not problems:
        print(f'ok\t{len(rows)} segments')
    return 1 if problems else 0


def cmd_gaps(args):
    if args.days < 1:
        raise ValueError('--days is at least 1')
    try:
        with open(args.file, encoding='utf-8-sig', newline='') as fh:
            reader = csv.DictReader(fh)
            if not {'image', 'date'} <= set(reader.fieldnames or []):
                raise ValueError(f'{args.file} needs a header with image and date')
            rows = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ValueError(f'cannot read {args.file}: {exc}')
    acts, problems = read_acts(rows)
    for line in problems:
        print(line)
    for kind, i1, d1, i2, d2, n, between in find_gaps(acts, args.days):
        print(f'{kind}\t{i1} {d1}\t{i2} {d2}\t{n} days\t{between} images between')
    print(f'read\t{len(acts)} acts\t{len(problems)} rows not understood')
    bad = bool(problems)
    return 1 if bad else 0


def cmd_halves(args):
    got = halves(args.width, args.height, args.target)
    print('left\t' + ' '.join(str(n) for n in got['left']))
    print('right\t' + ' '.join(str(n) for n in got['right']))
    print(f"size\t{got['size'][0]} {got['size'][1]}")
    return 0


def _landing_locator(row):
    if (not isinstance(row, dict) or set(row) != {'register', 'view'}
            or not isinstance(row['register'], str) or not ARK.fullmatch(row['register'])
            or type(row['view']) is not int or not 1 <= row['view'] <= 100000):
        raise ValueError('invalid one-based viewer locator')
    return row['register'], row['view']


def landing_report(document):
    """Check a declared observation of the bookmark's initial landing, never open the bookmark."""
    if (not isinstance(document, dict) or set(document) != {'expected', 'observed', 'observation'}
            or document['observation'] not in SOURCES):
        raise ValueError('invalid landing observation')
    expected = _landing_locator(document['expected'])
    observed = document['observed']
    if observed is not None:
        observed = _landing_locator(observed)
    return compare_landing(expected, observed, document['observation'])



def landing_main(argv):
    class LandingParser(argparse.ArgumentParser):
        def error(self, _message):
            self.exit(2, 'gwt-ad37 check-landing: invalid arguments\n')

    parser = LandingParser(prog='gwt-ad37 check-landing', allow_abbrev=False)
    parser.add_argument('manifest', metavar='JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.manifest, 'rb') as stream:
            content = stream.read(4097)
        if len(content) > 4096:
            raise ValueError('landing observation too large')
        status = landing_report(json.loads(content.decode('utf-8'), object_pairs_hook=landing_objects))
    except (OSError, ValueError, RecursionError):
        print('gwt-ad37 check-landing: invalid or unreadable input', file=sys.stderr)
        return 2
    print(status)
    return 0 if status == 'same-view' else 1


MAX_CROP_WIDTH = 5800  # effective output width (fraction x image width x scale) above which the crop fails

CROP_JS = r"""(async () => {
  // gwt-ad37 crop-js: paste in the console of an archives.touraine.fr tab. One image, cut in the browser.
  const CFG = __CFG__;
  if (location.origin !== CFG.host) throw new Error('this tab is ' + location.origin + ': run it in a tab of ' + CFG.host);
  const res = await fetch(CFG.url, { credentials: 'same-origin' });
  if (res.status === 401 || res.status === 403) throw new Error('http ' + res.status + ': the session of this tab has ended (not a missing image); open the register again, then rerun. No retry.');
  if (res.status !== 200) throw new Error('http ' + res.status + ' for ' + CFG.url);
  if (!(res.headers.get('content-type') || '').startsWith('image/')) throw new Error('not an image: the session may have ended, or a challenge page');
  const img = await createImageBitmap(await res.blob());
  const [fx, fy, fw, fh] = CFG.region;
  const width = Math.round(fw * img.width * CFG.scale);
  if (width > CFG.max) throw new Error('the crop would be ' + width + ' px wide, above ' + CFG.max + ': use a scale of at most ' + (Math.floor(1000 * CFG.max / (fw * img.width)) / 1000));
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = Math.round(fh * img.height * CFG.scale);
  canvas.getContext('2d').drawImage(img, fx * img.width, fy * img.height, fw * img.width, fh * img.height, 0, 0, canvas.width, canvas.height);
  const link = document.createElement('a');
  link.href = canvas.toDataURL('image/jpeg', 0.92);
  link.download = CFG.name;
  link.click();
  return width + 'x' + canvas.height;
})();
"""


def crop_js(uuid, region, scale, width=None):
    """The console script for one crop. With `width` (the image's) the cap is checked here, before any request."""
    url = image_url(uuid)
    try:
        box = [float(p) for p in region.split(',')]
    except ValueError:
        box = []
    if len(box) != 4 or not (0 <= box[0] and 0 <= box[1] and box[2] > 0 and box[3] > 0
                             and box[0] + box[2] <= 1 and box[1] + box[3] <= 1):
        raise ValueError('--region is fx,fy,fw,fh as fractions of the image, inside 0..1')
    if not 0 < scale <= 20:
        raise ValueError('--scale is above 0 and at most 20')
    if width is not None:
        if width < 1:
            raise ValueError('--width is above 0')
        if round(box[2] * width * scale) > MAX_CROP_WIDTH:
            most = int(1000 * MAX_CROP_WIDTH / (box[2] * width)) / 1000
            raise ValueError(f'the crop would be wider than {MAX_CROP_WIDTH} px: the largest --scale that fits is {most}')
    cfg = {'host': HOST, 'url': url, 'region': box, 'scale': scale, 'max': MAX_CROP_WIDTH,
           'name': f'ad37-{uuid}-{"-".join(f"{v:g}" for v in box)}.jpg'}
    return CROP_JS.replace('__CFG__', json.dumps(cfg))


def cmd_crop_js(args):
    print(crop_js(args.uuid, args.region, args.scale, args.width))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['check-landing']:
        return landing_main(argv[1:])
    ap = argparse.ArgumentParser(prog='gwt-ad37', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    r = sub.add_parser('register', help='the page of a register, with its reference and image count')
    r.add_argument('--ark', required=True)
    r.set_defaults(fn=cmd_register)
    li = sub.add_parser('list', help='the address of the image list of a register: one entry per image, with its uuid')
    li.add_argument('--ark', required=True)
    li.add_argument('--count', type=int, default=400, help='the last image index, counted from 0; the API refuses an index past the end of the register, so ask in batches of 100 (default 400)')
    li.set_defaults(fn=cmd_list)
    un = sub.add_parser('units', help='every view of a unit from the saved API answers: index, uuid and the native image')
    un.add_argument('--base', required=True, help='the whole-list answer (no start or end): it carries counts.media and up to 15 views')
    un.add_argument('--rest', action='append', help='a range answer (start and end) for the views the whole-list answer cut; repeatable')
    un.set_defaults(fn=cmd_units)
    vu = sub.add_parser('vue', help='which API image is view N of the viewer (N counts from 1, the API from 0)')
    vu.add_argument('--ark', required=True)
    vu.add_argument('--vue', type=int, required=True, help='the view number the viewer shows, from 1')
    vu.add_argument('--base', help='saved whole-list answer: also prints the uuid and image address')
    vu.add_argument('--rest', action='append', help='saved range answers; repeatable')
    vu.set_defaults(fn=cmd_vue)
    im = sub.add_parser('image', help='the address of one full image')
    im.add_argument('--uuid', required=True)
    im.set_defaults(fn=cmd_image)
    cj = sub.add_parser('crop-js', help='a console script that cuts one image in the viewer tab (nothing is requested here)')
    cj.add_argument('--uuid', required=True)
    cj.add_argument('--region', required=True, help='fx,fy,fw,fh as fractions of the image')
    cj.add_argument('--scale', type=float, default=1.0)
    cj.add_argument('--width', type=int, help="the image's width, to check the 5800 px cap before pasting")
    cj.set_defaults(fn=cmd_crop_js)
    ha = sub.add_parser('halves', help='the boxes to cut a double page into its two pages')
    ha.add_argument('--width', type=int, required=True)
    ha.add_argument('--height', type=int, required=True)
    ha.add_argument('--target', type=int, default=1500, help='the width to scale each page to')
    ha.set_defaults(fn=cmd_halves)
    sc = sub.add_parser('scan', help='the probe indices through a register and the header-strip box, to find a year by reading a few strips')
    sc.add_argument('--count', type=int, required=True, help='the last image index, counted from 0')
    sc.add_argument('--every', type=int, required=True, help='look at one image in every N')
    sc.add_argument('--width', type=int, required=True)
    sc.add_argument('--height', type=int, required=True)
    sc.add_argument('--strip', type=int, default=12, help='the header strip as a percentage of the image height (default 12)')
    sc.set_defaults(fn=cmd_scan)
    sg = sub.add_parser('segments', help='check a JSON registry of the segments of a shelf mark (cota, segmento, ark, titulo, anios, vistas)')
    sg.add_argument('--file', required=True)
    sg.set_defaults(fn=cmd_segments)
    gp = sub.add_parser('gaps', help='flag the long date gaps between neighbouring acts of a reading log (image,date): an act may have been skipped')
    gp.add_argument('--file', required=True)
    gp.add_argument('--days', type=int, default=60, help='the gap in days above which two neighbouring acts are flagged (default 60)')
    gp.set_defaults(fn=cmd_gaps)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except ValueError as exc:
        print('gwt-ad37:', exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
