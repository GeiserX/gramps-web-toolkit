#!/usr/bin/env python3
"""gwt-fsrestrict: the shared register of FamilySearch books with restricted access, and a warning when a source you need is one.

Several agents catalogue parish books on FamilySearch: which film and DGS each book is, and whether the images
open from home, only at a centre or affiliate library, or only as a microfilm in Salt Lake. They share one CSV;
this reads it and says, for the book you are about to need, whether FamilySearch will show it or not. Offline:
it reads the register and nothing else, never the site.

  gwt-fsrestrict --registro fs.csv                        every row, restricted first
  gwt-fsrestrict --registro fs.csv --pueblo Exampleville --tipo Bautismos --year 1790
  gwt-fsrestrict --registro fs.csv --json
  gwt-fsrestrict apuntar --registro fs.csv --pueblo Exampleville --parroquia Demo Parish --tipo Bautismos \
      --anos "1781-1863" --pelicula 123 --dgs 456 --acceso "abierto (indice e imagen)"
--pelicula is optional and defaults to --catalogo-fs, the number the FS catalog search already gives.

The CSV is the shared format: pueblo, parroquia, catalogo_fs, tipo_libro, anos, pelicula, dgs,
ubicacion_fisica, acceso, tipo_restriccion, comprobado_fecha (a header line; catalogo_fs, ubicacion_fisica and
comprobado_fecha may be left out, tipo_restriccion may be empty). --registro defaults to $GWT_FSRESTRICT or
./fs-restringidos.csv; a register that does not exist yet is an empty one (nothing checked), and `apuntar`
creates it with its header (under a file lock, so two agents adding at once write one header), so a lane without the shared copy keeps its own and the copies are merged by hand.
`anos` holds one or more year ranges ("1781-1863 (con lagunas)", "1767-1866 y 1893-1955"). A row is RESTRICTED
when its acceso starts with "restringido", open when it starts with "abierto", and unknown otherwise ("sin
comprobar"): the detail is in tipo_restriccion. --pueblo matches without case or accents, --tipo matches the
start of the kind, --year keeps the rows whose ranges hold it, and also the rows whose years cannot all be read
("s.f.", "1790 a 1850", "1781-1863 y 1900 a 1910"), marked YEARS-UNREADABLE: they may hold the year. Exit 1 when a restricted row
matches, 0 when none does (rows that are only UNKNOWN or open give 0, and a note on stderr counts the unknown
ones: 0 is "no known restriction", not "open"), 2 on bad input. Standard library only.
"""
import argparse, csv, datetime, json, os, re, sys, unicodedata

from gwt_books import lock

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


def years_unreadable(row):
    """True when part of the anos field cannot be read as a range: no range at all ("s.f."), a year left over
    ("1781-1863 y 1900 a 1910") or a backwards range. Such a row may hold any year."""
    text = row.get('anos') or ''
    backwards = any(int(a) > int(b) for a, b in RANGE.findall(text))
    return not years_of(row) or backwards or bool(re.search(r'\d', RANGE.sub('', text)))


def holds(row, year):
    return any(a <= year <= b for a, b in years_of(row))


def register_data(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        rd = csv.DictReader(f, strict=True)
        fields = rd.fieldnames or []
        missing = [c for c in REQUIRED if c not in fields]
        if missing:
            raise ValueError(f'{path}: missing columns: {", ".join(missing)}')
        if len(set(fields)) != len(fields):
            raise ValueError(f'{path}: duplicate columns')
        rows = list(rd)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError(f'{path}: row does not match the header')
    return fields, rows


def read_register(path):
    _, rows = register_data(path)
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
        if year and not holds(row, year) and not years_unreadable(row):
            continue
        out.append(row)
    return out


def ranked(rows):
    return sorted(rows, key=lambda r: (STATUS_ORDER[status_of(r)], fold(r.get('pueblo')),
                                       fold(r.get('tipo_libro')), years_of(r) or [(0, 0)]))


def line(row, year=None):
    mark = ('YEARS-UNREADABLE',) if year and not holds(row, year) else ()  # kept only for its unreadable years
    return '\t'.join((row.get('pueblo', ''), row.get('parroquia', ''), row.get('tipo_libro', ''),
                      row.get('anos', ''), row.get('pelicula', ''), row.get('dgs', ''),
                      status_of(row).upper(), (row.get('tipo_restriccion') or '').strip()) + mark)


def entry(row, year=None):
    return dict(years_unreadable=bool(year and not holds(row, year)), pueblo=row.get('pueblo', ''), parroquia=row.get('parroquia', ''), tipo=row.get('tipo_libro', ''),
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
    with open(path, 'a', encoding='utf-8', newline='') as f:
        lock(f)  # held from the empty-file check to the append: two agents never both write a header
        new = os.fstat(f.fileno()).st_size == 0
        fields = COLUMNS
        separator = ''
        if not new:
            fields, _ = register_data(path)
            with open(path, 'rb') as existing:
                existing.seek(-1, os.SEEK_END)
                if existing.read(1) not in (b'\n', b'\r'):
                    separator = '\n'
        w = csv.DictWriter(f, fieldnames=fields)
        if new:
            w.writeheader()
        f.write(separator)
        w.writerow({key: row.get(key, '') for key in fields})
    print(line(row))
    return 0


def main(argv=None):
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--registro', help='the shared CSV register (default $GWT_FSRESTRICT or ./fs-restringidos.csv)')
    p = argparse.ArgumentParser(prog='gwt-fsrestrict', description=__doc__.splitlines()[0], parents=[common])
    p.add_argument('--pueblo')
    p.add_argument('--tipo')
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
    args = p.parse_args(argv)
    registro = args.registro or os.environ.get('GWT_FSRESTRICT') or 'fs-restringidos.csv'
    if args.cmd == 'apuntar':
        try:
            return cmd_apuntar(args, registro)
        except (OSError, ValueError, csv.Error) as exc:
            print(f'gwt-fsrestrict: {exc}', file=sys.stderr)
            return 2
    try:
        rows = read_register(registro)
    except FileNotFoundError:
        print(f'gwt-fsrestrict: {registro}: no register yet (apuntar adds rows); exit 0 means no known restriction', file=sys.stderr)
        rows = []
    except (OSError, ValueError, csv.Error) as e:
        print(f'gwt-fsrestrict: {e}', file=sys.stderr)
        return 2
    found = ranked(select(rows, args.pueblo, args.tipo, args.year))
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
