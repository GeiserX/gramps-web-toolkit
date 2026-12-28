#!/usr/bin/env python3
"""gwt-fsrestrict: the shared register of FamilySearch books with restricted access, and a warning when a source you need is one.

Several agents catalogue parish books on FamilySearch: which film and DGS each book is, and whether the images
open from home, only at a centre or affiliate library, or only as a microfilm in Salt Lake. They share one CSV;
this reads it and says, for the book you are about to need, whether FamilySearch will show it or not. Offline:
it reads the register and nothing else, never the site.

  gwt-fsrestrict --registro fs.csv                        every row, restricted first
  gwt-fsrestrict --registro fs.csv --pueblo Beniel --tipo Bautismos --year 1790
  gwt-fsrestrict --registro fs.csv --film 000000042              before opening a film
  gwt-fsrestrict --registro fs.csv --json
  gwt-fsrestrict apuntar --registro fs.csv --pueblo Beniel --parroquia San Bartolome --tipo Bautismos \
      --anos "1781-1863" --pelicula 123 --dgs 456 --acceso "abierto (indice e imagen)"
--pelicula is optional and defaults to --catalogo-fs, the number the FS catalog search already gives.

The CSV is the shared format: pueblo, parroquia, catalogo_fs, tipo_libro, anos, pelicula, dgs,
ubicacion_fisica, acceso, tipo_restriccion, comprobado_fecha (a header line; catalogo_fs, ubicacion_fisica and
comprobado_fecha may be left out, tipo_restriccion may be empty). --registro defaults to $GWT_FSRESTRICT or
./fs-restringidos.csv; a register that does not exist yet is an empty one (nothing checked), and `apuntar`
creates it with its header, so a lane without the shared copy keeps its own and the copies are merged by hand.
`anos` holds one or more year ranges ("1781-1863 (con lagunas)", "1767-1866 y 1893-1955"). A row is RESTRICTED
when its acceso starts with "restringido", open when it starts with "abierto", and unknown otherwise ("sin
comprobar"): the detail is in tipo_restriccion. --pueblo matches without case or accents, --tipo matches the
start of the kind, --year keeps the rows whose ranges hold it, and also the rows whose years cannot be read
("s.f.", "1790 a 1850"), marked YEARS-UNREADABLE: they may hold the year. Exit 1 when a restricted row
matches, 0 when none does (rows that are only UNKNOWN or open give 0, and a note on stderr counts the unknown
ones: 0 is "no known restriction", not "open"), 2 on bad input. Standard library only.
"""
import argparse, csv, datetime, json, os, re, sys, unicodedata

COLUMNS = ('pueblo', 'parroquia', 'catalogo_fs', 'tipo_libro', 'anos', 'pelicula', 'dgs',
           'ubicacion_fisica', 'acceso', 'tipo_restriccion', 'comprobado_fecha')

REQUIRED = ('pueblo', 'parroquia', 'tipo_libro', 'anos', 'pelicula', 'dgs', 'acceso')
RANGE = re.compile(r'(\d{4})\s*-\s*(\d{4})')
STATUS_ORDER = {'restricted': 0, 'unknown': 1, 'open': 2}


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text or '') if not unicodedata.combining(c)).lower().strip()


def status_of(row):
    acceso = fold(row.get('acceso'))
    if acceso.startswith('restringido'):
        return 'restricted'
    if acceso.startswith('abierto'):
        return 'open'
    return 'unknown'


def years_of(row):
    """Every (first, last) range the anos field names; notes like "(con lagunas)" are kept only in the text."""
    return [(int(a), int(b)) for a, b in RANGE.findall(row.get('anos') or '') if int(a) <= int(b)]


def read_register(path, *, strict=False):
    with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        rd = csv.DictReader(f)
        fields = rd.fieldnames or []
        missing = [c for c in REQUIRED if c not in fields]
        if missing:
            raise ValueError(f'{path}: missing columns: {", ".join(missing)}')
        if strict and len(fields) != len(set(fields)):
            raise ValueError('duplicate register columns')
        rows = list(rd)
        if strict and any(None in row or any(value is None for value in row.values()) for row in rows):
            raise ValueError('malformed register row')
    if not rows:
        raise ValueError(f'{path}: a header but no rows')
    return rows


def select(rows, pueblo, tipo, year):
    out = []
    for row in rows:
        if pueblo and fold(row.get('pueblo')) != fold(pueblo):
            continue
        if tipo and not fold(row.get('tipo_libro')).startswith(fold(tipo)):
            continue
        ranges = years_of(row)
        if year and ranges and not any(a <= year <= b for a, b in ranges):
            continue
        out.append(row)
    return out


def ranked(rows):
    return sorted(rows, key=lambda r: (STATUS_ORDER[status_of(r)], fold(r.get('pueblo')),
                                       fold(r.get('tipo_libro')), years_of(r) or [(0, 0)]))


def line(row, year=None):
    mark = ('YEARS-UNREADABLE',) if year and not years_of(row) else ()
    return '\t'.join((row.get('pueblo', ''), row.get('parroquia', ''), row.get('tipo_libro', ''),
                      row.get('anos', ''), row.get('pelicula', ''), row.get('dgs', ''),
                      status_of(row).upper(), (row.get('tipo_restriccion') or '').strip()) + mark)


def entry(row, year=None):
    return dict(years_unreadable=bool(year and not years_of(row)), pueblo=row.get('pueblo', ''), parroquia=row.get('parroquia', ''), tipo=row.get('tipo_libro', ''),
                anos=row.get('anos', ''), pelicula=row.get('pelicula', ''), dgs=row.get('dgs', ''),
                acceso=row.get('acceso', ''), status=status_of(row),
                restriccion=(row.get('tipo_restriccion') or '').strip(),
                comprobado=(row.get('comprobado_fecha') or '').strip())


def cmd_apuntar(args, path):
    row = {'pueblo': args.pueblo.strip(), 'parroquia': args.parroquia.strip(),
           'catalogo_fs': args.catalogo_fs.strip(), 'tipo_libro': args.tipo.strip(), 'anos': args.anos.strip(),
           'pelicula': args.pelicula.strip() or args.catalogo_fs.strip(), 'dgs': args.dgs.strip(),
           'ubicacion_fisica': args.ubicacion_fisica.strip(), 'acceso': args.acceso.strip(),
           'tipo_restriccion': args.tipo_restriccion.strip(),
           'comprobado_fecha': args.comprobado_fecha.strip() or datetime.date.today().isoformat()}
    missing = [c for c in REQUIRED if not row[c]]
    if missing:
        print(f'gwt-fsrestrict: empty required field(s): {", ".join(missing)}', file=sys.stderr)
        return 2
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004 - a command line tool writes the file its user names
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)
    print(line(row))
    return 0


STRICT_DAY = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
EXACT_RANGE = re.compile(r'[0-9]{4}\s*-\s*[0-9]{4}(?:\s+(?:y|and)\s+[0-9]{4}\s*-\s*[0-9]{4})*', re.I)


def _exact_day(text):
    if not isinstance(text, str) or not STRICT_DAY.fullmatch(text):
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def _demand_scope(demand):
    if not isinstance(demand, dict) or type(demand.get('pending')) is not bool or type(demand.get('scope_verified')) is not bool:
        raise ValueError('demand must explicitly attest pending status and verified scope')
    dgs, film, parish, kind = (demand.get(key) for key in ('dgs', 'film', 'parish', 'kind'))
    lo, hi = demand.get('from_year'), demand.get('to_year')
    if (not isinstance(dgs, str) or not re.fullmatch(r'[0-9]{9}', dgs)
            or not isinstance(film, str) or not re.fullmatch(r'[0-9]{1,16}', film)
            or any(not isinstance(v, str) or not v.strip() or len(v) > 96 or not v.isprintable() for v in (parish, kind))
            or type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi <= 9999):
        raise ValueError('demand must identify film, DGS, parish, kind and a full year span')
    return (dgs, film, fold(parish), fold(kind)), lo, hi


def _matching_check(records, lo, hi, as_of):
    hits = []
    for row in records:
        literal = row.get('anos', '').strip()
        ranges = years_of(row)
        if not EXACT_RANGE.fullmatch(literal) or sum(1 for _ in RANGE.finditer(literal)) != len(ranges) or any(a == 0 for a, _ in ranges):
            return None
        overlaps = [(a, b) for a, b in ranges if a <= hi and lo <= b]
        if not overlaps:
            continue
        if len(overlaps) != 1 or not any(a <= lo <= hi <= b for a, b in overlaps):
            return None
        date = _exact_day(row.get('comprobado_fecha', '').strip())
        if date is None or date > as_of:
            return None
        status = status_of(row)
        if status == 'unknown' and fold(row.get('acceso')) != 'sin comprobar':
            return None
        hits.append((tuple(ranges), date, status, (row.get('tipo_restriccion') or '').strip(), row))
    if not hits or len({ranges for ranges, _, _, _, _ in hits}) != 1:
        return None
    latest = max(date for _, date, _, _, _ in hits)
    same_day = [(status, detail, row) for _, date, status, detail, row in hits if date == latest]
    if len({(status, detail) for status, detail, _ in same_day}) != 1:
        return None
    status, _, row = same_day[0]
    return latest, status, row


def recheck_candidates(rows, raw, as_of, days):
    if (not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1
            or not isinstance(raw.get('demands'), list) or len(raw['demands']) > 1000
            or type(as_of) is not datetime.date or type(days) is not int or days < 1):
        raise ValueError('expected recheck schema_version 1, valid as-of day, and a positive age threshold')
    index = {}
    for row in rows:
        key = (row.get('dgs', '').strip(), row.get('pelicula', '').strip(),
               fold(row.get('parroquia')), fold(row.get('tipo_libro')))
        index.setdefault(key, []).append(row)
    candidates = {}
    for demand in raw['demands']:
        key, lo, hi = _demand_scope(demand)
        if not demand['pending'] or not demand['scope_verified']:
            continue
        selected = _matching_check(index.get(key, ()), lo, hi, as_of)
        if selected is None:
            continue
        checked, recorded, row = selected
        if recorded != 'open' and (as_of - checked).days > days:
            code, film, parish, kind = key
            candidates[key + (tuple(years_of(row)), checked)] = dict(dgs=code, film=film,
                parish=row['parroquia'], kind=row['tipo_libro'], checked_on=checked.isoformat(), recorded_status=recorded)
    return dict(schema_version=1, as_of=as_of.isoformat(), older_than_days=days, candidates=list(candidates.values()),
                scope='recorded access only; no live access verified')


def _json_unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate pending JSON key')
        obj[key] = value
    return obj


def cmd_recheck(args, registro):
    try:
        rows = read_register(registro, strict=True)
        with open(args.pending, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            out = recheck_candidates(rows, json.load(fh, object_pairs_hook=_json_unique), _exact_day(args.as_of), args.older_than_days)
    except (OSError, ValueError, csv.Error) as exc:
        print(f'gwt-fsrestrict recheck: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return 0


ARK_COLUMNS = ('ref', 'estado', 'comprobado_fecha', 'nota')
ARK = re.compile(r'[123]:[12]:[A-Z0-9]{2,}(?:-[A-Z0-9]+)*', re.I)


def ref_key(text):
    """The ark inside an address, else the text itself (a waypoint id)."""
    found = ARK.search(text or '')
    return found.group(0).upper() if found else (text or '').strip()


def arks_path(args, registro):
    return args.arks or os.path.splitext(registro)[0] + '-arks.csv'


def cmd_ark(args, registro):
    """What was last noted about one ark or waypoint. Exit 1 when restricted."""
    path, ref = arks_path(args, registro), ref_key(args.ark)
    if not ref:
        print('gwt-fsrestrict: empty --ark', file=sys.stderr)
        return 2
    rows = []
    if os.path.exists(path):
        with open(path, encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004
            rd = csv.DictReader(f)
            if not set(ARK_COLUMNS) <= set(rd.fieldnames or []):
                print(f'gwt-fsrestrict: {path}: want the columns {", ".join(ARK_COLUMNS)}', file=sys.stderr)
                return 2
            rows = [r for r in rd if ref_key(r['ref']) == ref]
    if not rows:
        print(f'{ref}\tUNKNOWN\t\t')
        print('gwt-fsrestrict: never checked; after opening it, note it with apuntar-ark', file=sys.stderr)
        return 0
    row = rows[-1]
    status = status_of({'acceso': row['estado']})
    print(f'{ref}\t{status.upper()}\t{row["comprobado_fecha"]}\t{row["nota"]}')
    return 1 if status == 'restricted' else 0


def cmd_apuntar_ark(args, registro):
    path = arks_path(args, registro)
    day = args.comprobado_fecha.strip() or datetime.date.today().isoformat()
    ref = ref_key(args.ark)
    if not ref or status_of({'acceso': args.estado}) == 'unknown' or _exact_day(day) is None:
        print('gwt-fsrestrict: want an ark or waypoint, --estado "restringido ..." or "abierto ...", a YYYY-MM-DD date',
              file=sys.stderr)
        return 2
    fresh = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8', newline='') as f:  # skipcq: PTC-W6004
        w = csv.writer(f)
        if fresh:
            w.writerow(ARK_COLUMNS)
        w.writerow((ref, args.estado.strip(), day, args.nota.strip()))
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--registro', help='the shared CSV register (default $GWT_FSRESTRICT or ./fs-restringidos.csv)')
    p = argparse.ArgumentParser(prog='gwt-fsrestrict', description=__doc__.splitlines()[0], parents=[common])
    p.add_argument('--pueblo')
    p.add_argument('--tipo')
    p.add_argument('--film', help='only rows with this film or DGS number: ask before opening it')
    p.add_argument('--ark', help='an ark or waypoint: is it restricted? ask before opening it')
    p.add_argument('--arks', help='the register of arks (default: the register name plus -arks.csv)')
    p.add_argument('--year', type=int)
    p.add_argument('--json', action='store_true')
    sub = p.add_subparsers(dest='cmd')
    subcommon = argparse.ArgumentParser(add_help=False)
    subcommon.add_argument('--registro', default=argparse.SUPPRESS,
                           help='same as above; SUPPRESS keeps a --registro given before the subcommand')
    a = sub.add_parser('apuntar', parents=[subcommon], help='add a checked book to the register; creates the file when missing')
    a.add_argument('--pueblo', required=True)
    a.add_argument('--parroquia', required=True)
    a.add_argument('--tipo', required=True, help='the kind of book (tipo_libro)')
    a.add_argument('--anos', required=True, help='one or more year ranges, free text')
    a.add_argument('--pelicula', default='', help='default: the FS catalog number (--catalogo-fs)')
    a.add_argument('--dgs', required=True)
    a.add_argument('--acceso', required=True, help='"abierto ...", "restringido ..." or "sin comprobar ..."')
    a.add_argument('--catalogo-fs', default='')
    a.add_argument('--ubicacion-fisica', default='')
    a.add_argument('--tipo-restriccion', default='')
    a.add_argument('--comprobado-fecha', default='', help='default today')
    ap = sub.add_parser('apuntar-ark', parents=[subcommon], help='note whether an ark or waypoint opened')
    ap.add_argument('--ark', required=True, default=argparse.SUPPRESS)
    ap.add_argument('--arks', default=argparse.SUPPRESS)
    ap.add_argument('--estado', required=True, help='"restringido ..." or "abierto ..."')
    ap.add_argument('--nota', default='')
    ap.add_argument('--comprobado-fecha', default='', help='default today')
    recheck = sub.add_parser('recheck', parents=[subcommon], help='list documented access checks worth rechecking offline')
    recheck.add_argument('--pending', required=True, metavar='JSON')
    recheck.add_argument('--as-of', required=True, metavar='YYYY-MM-DD')
    recheck.add_argument('--older-than-days', required=True, type=int)
    args = p.parse_args(argv)
    registro = args.registro or os.environ.get('GWT_FSRESTRICT') or 'fs-restringidos.csv'
    if args.cmd == 'recheck':
        return cmd_recheck(args, registro)
    if args.cmd == 'apuntar':
        return cmd_apuntar(args, registro)
    if args.cmd == 'apuntar-ark':
        return cmd_apuntar_ark(args, registro)
    if args.ark:
        return cmd_ark(args, registro)
    try:
        rows = read_register(registro)
    except FileNotFoundError:
        print(f'gwt-fsrestrict: {registro}: no register yet (apuntar adds rows); exit 0 means no known restriction', file=sys.stderr)
        rows = []
    except (OSError, ValueError) as e:
        print(f'gwt-fsrestrict: {e}', file=sys.stderr)
        return 2
    found = ranked(select(rows, args.pueblo, args.tipo, args.year))
    if args.film:
        wanted = args.film.strip().lstrip('0')
        found = [r for r in found
                 if wanted in ((r.get('pelicula') or '').strip().lstrip('0'), (r.get('dgs') or '').strip().lstrip('0'))]
    if args.json:
        print(json.dumps([entry(r, args.year) for r in found], ensure_ascii=False, indent=1))
    else:
        for row in found:
            print(line(row, args.year))
    if any(status_of(r) == 'restricted' for r in found):
        return 1
    unknown = sum(status_of(r) == 'unknown' for r in found)
    if unknown:
        print(f'gwt-fsrestrict: {unknown} unknown row(s): not checked, so exit 0 means no known restriction', file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
