#!/usr/bin/env python3
"""gwt-georef: coordinates for the places of the tree that have none, from a shared parish register.

Several agents catalogue where each parish and village sits; they share one CSV. This reads a `gwt-check`
dump, lists every place with no coordinates, and matches each one against the register by name, without
case or accents. It never invents a coordinate: a `propuesta` row only carries the latitude and longitude
the register writes, with its quality (exacta or aproximada) and its source. When several rows give the same coordinates and one
says aproximada, the proposal is aproximada: an approximate coordinate never comes out as an exact one. An explicit Province
limits the matches to that province. Conflicting provinces, a province mismatch or different coordinates
among the remaining rows give `ambiguo` with no coordinates; a name with no row is `sin-pista`. Offline and read-only:
it writes nothing and never changes the tree; a person reviews every propuesta before it is loaded.

  gwt-georef --dump dump.json[.gz] [--registro georef.csv] [--json]

The register CSV has a header: pueblo,provincia,parroquia,lat,lon,calidad,koha,nota (calidad is exacta or
aproximada; provincia, koha and nota may be empty). --registro defaults to $GWT_GEOREF or ./georef.csv; a register
that does not exist yet is an empty one. A register row whose coordinates do not parse is skipped with a
count on stderr. A place matches a row on the parish name or on the village name.

TSV `lugar handle lat lon calidad fuente estado`: `fuente` is the koha of the row, or its pueblo when the
koha is empty; for an ambiguo row it names the villages in play as pueblo (provincia). Exit 0 when a row is printed, 1 when
none, 2 on bad input. Standard library only."""
import argparse, csv, json, os, re, sys
from gwt_siblings import fold, load_dump


def name_of(place):
    """The name of a place object, or ''."""
    name = (place or {}).get('name')
    return ((name.get('value') if isinstance(name, dict) else name) or (place or {}).get('title') or '').strip()


def has_coords(place):
    """True when the place already writes a latitude and a longitude."""
    return all(place.get(key) is not None and str(place[key]).strip() for key in ('lat', 'long'))


def read_register(path):
    """(rows with valid coordinates, skipped): the register, or ([], 0) when it does not exist."""
    if not os.path.exists(path):
        return [], 0
    rows, skipped = [], 0
    with open(path, encoding='utf-8-sig', newline='') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
        for row in csv.DictReader(f, strict=True):
            try:
                lat, lon = float(row.get('lat') or ''), float(row.get('lon') or '')
            except ValueError:
                skipped += 1
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                skipped += 1
                continue
            rows.append(dict(row, lat=lat, lon=lon))
    return rows, skipped


def matches(rows, name):
    """The register rows whose parish or village names the place, folded."""
    folded = fold(name)
    return [r for r in rows if fold(r.get('parroquia')) == folded or fold(r.get('pueblo')) == folded]


def label_of(row):
    """pueblo (provincia): how an ambiguo row names each village in play."""
    pueblo = (row.get('pueblo') or '').strip()
    provincia = (row.get('provincia') or '').strip()
    return pueblo + ' (' + provincia + ')' if provincia else pueblo


def source_of(row):
    """The koha of the row, or its pueblo when the koha is empty."""
    return (row.get('koha') or '').strip() or (row.get('pueblo') or '').strip()


def tsv_field(value):
    """A value on one TSV cell: a tab or a line break in it becomes a space; JSON keeps the value as it is."""
    return re.sub(r'[\t\r\n]', ' ', str(value))


def province_names(place, by_handle):
    """Collect named Provinces across all parent paths, even through places with coordinates."""
    names, seen = set(), set()
    pending = [place]
    while pending:
        current = pending.pop()
        handle = current.get('handle')
        if handle in seen:
            continue
        seen.add(handle)
        kind = current.get('place_type') or current.get('type')
        if isinstance(kind, dict):
            kind = kind.get('string') or kind.get('value')
        if kind == 'Province' and name_of(current):
            names.add(fold(name_of(current)))
        for link in current.get('placeref_list') or []:
            ref = link.get('ref') if isinstance(link, dict) else None
            if isinstance(ref, str) and ref in by_handle:
                pending.append(by_handle[ref])
    return names


def ambiguous(place, found):
    return dict(lugar=name_of(place), handle=place.get('handle', ''), lat='', lon='', calidad='',
                fuente=';'.join(sorted({label_of(r) for r in found})), estado='ambiguo')


def proposals(places, rows):
    """One row per place with no coordinates: propuesta, ambiguo or sin-pista."""
    out = []
    by_handle = {p['handle']: p for p in places if isinstance(p.get('handle'), str) and p['handle']}
    for place in sorted(places, key=lambda p: fold(name_of(p))):
        name = name_of(place)
        if not name or has_coords(place):
            continue
        found = matches(rows, name)
        if found and (provinces := province_names(place, by_handle)):
            local = [r for r in found if fold(r.get('provincia')) in provinces]
            if len(provinces) > 1 or not local:
                out.append(ambiguous(place, found))
                continue
            found = local
        coords = {(r['lat'], r['lon']) for r in found}
        if len(coords) > 1:
            out.append(ambiguous(place, found))
        elif len(coords) == 1:
            row = found[0]
            calidad = 'aproximada' if any(fold(r.get('calidad')).startswith('aproximada') for r in found) else (row.get('calidad') or '').strip()
            out.append(dict(lugar=name, handle=place.get('handle', ''), lat=f"{row['lat']:.5f}", lon=f"{row['lon']:.5f}",
                            calidad=calidad, fuente=source_of(row), estado='propuesta'))
        else:
            out.append(dict(lugar=name, handle=place.get('handle', ''), lat='', lon='', calidad='', fuente='', estado='sin-pista'))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-georef', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--registro', default=os.environ.get('GWT_GEOREF') or './georef.csv')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        objs = load_dump(args.dump)
        rows, skipped = read_register(args.registro)
    except (OSError, ValueError, csv.Error) as exc:
        print(f'gwt-georef: {exc}', file=sys.stderr)
        return 2
    if skipped:
        print(f'gwt-georef: {skipped} register row(s) skipped, bad coordinates', file=sys.stderr)
    out = proposals(objs.get('places', []), rows)
    if args.json:
        print(json.dumps(dict(propuesta=True, rows=out), indent=1))
    else:
        print('lugar\thandle\tlat\tlon\tcalidad\tfuente\testado')
        for r in out:
            print('\t'.join(tsv_field(r[k]) for k in ('lugar', 'handle', 'lat', 'lon', 'calidad', 'fuente', 'estado')))
        n = len([r for r in out if r['estado'] == 'propuesta'])
        print(f'# {n} propuesta(s), {len(out)} place(s) without coordinates', file=sys.stderr)
    return 0 if out else 1


if __name__ == '__main__':
    sys.exit(main())
