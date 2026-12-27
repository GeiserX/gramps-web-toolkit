"""Turn the catalogue notes the toolkit left in `catalogue.tsv` into the two things a wrong ficha needs: the
correction for the Atlas (`fuentes.json`) and the notice to send to the archive that published it.

Nothing here touches the network and nothing is sent: it writes drafts into `--out` and prints what it wrote, so a
person reads the words before they leave. A lacuna another copy already covers is not a correction and gets no
notice. A field the notes do not prove (the archive, the municipality, the INE code) is left empty and named in
`faltan`, never guessed: an Atlas row that invents its archive is worse than no row.

    gwt-catalogue drafts [--state-dir DIR] [--out DIR] [--today YYYY-MM-DD] [--json]
"""
import argparse
import datetime
import json
import os
import re
import sys

CATALOGUE = 'catalogue.tsv'
FIELDS = ('ts', 'kind', 'book', 'declared', 'seen', 'images', 'url')
NOT_A_CORRECTION = 'lacuna'
# what the notes cannot prove about an Atlas row: the person fills them from the archive's own ficha. They come
# out as empty strings, never as null and never invented, and every one is named in the row's `faltan`
UNPROVEN = ('codigo_territorio', 'ine', 'archivo', 'nivel', 'acceso', 'relacion_territorial', 'siguiente_paso',
            'municipio', 'punto')


def state_dir():
    return os.environ.get('GWT_STATE_DIR') or os.path.join(os.path.expanduser('~'), '.local', 'state', 'gwt')


def read_notes(path):
    """(rows, unreadable) of a catalogue.tsv: a row is a dict of the seven fields the toolkit writes, its images a
    list. A line the notes cannot hold is counted, never guessed at."""
    rows, unreadable = [], 0
    if not os.path.exists(path):
        return rows, unreadable
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh:
            parts = line.rstrip('\n').split('\t')
            if len(parts) != len(FIELDS) or not parts[2].strip():
                if line.strip():
                    unreadable += 1
                continue
            row = dict(zip(FIELDS, (p.strip() for p in parts)))
            row['images'] = [i for i in row['images'].split(',') if i.strip()]
            rows.append(row)
    return rows, unreadable


def _span(text):
    """(first, last) years of a span like `1743-1746` or `1750`, or None when it is not one: a value the notes
    cannot read as years is refused, never turned into a default."""
    found = re.fullmatch(r'\s*(\d{3,4})\s*(?:[-–]\s*(\d{3,4})\s*)?', str(text or ''))
    if not found:
        return None
    first = int(found.group(1))
    last = int(found.group(2)) if found.group(2) else first
    if first <= 0 or last <= 0 or last < first:
        return None
    return first, last


def corrections(rows, today):
    """(proposals, refusals) for the rows whose declared span the readings contradict. The last note for a book
    and url wins, so a rerun never doubles a correction."""
    proposals, refusals, order = {}, [], []
    for row in rows:
        if row['kind'] == NOT_A_CORRECTION:
            continue  # another copy covers it: nothing to correct
        declared, seen = _span(row['declared']), _span(row['seen'])
        if not declared or not seen:
            refusals.append({'book': row['book'], 'declared': row['declared'], 'seen': row['seen'],
                             'why': f"los años de «{row['book']}» no se leen como años "
                                    f"(ficha «{row['declared']}», lecturas «{row['seen']}»)"})
            continue
        if declared == seen:
            continue  # the readings agree with the ficha: no correction to write
        key = (row['book'], row['url'])
        if key not in proposals:
            order.append(key)
        prop = {
            'signatura': row['book'], 'url': row['url'],
            'desde': str(seen[0]), 'hasta': str(seen[1]),
            'precision_fecha': 'anual',
            # a span read from images is not a declared continuous coverage, so it never filters as one
            'fecha_apta_para_filtro': False, 'fecha_cotejo': today,
            'antes': {'desde': str(declared[0]), 'hasta': str(declared[1])},
            'imagenes': list(row['images']),
            'nota': (f"El catálogo declara {declared[0]}-{declared[1]} y las imágenes leídas muestran "
                     f"{seen[0]}-{seen[1]}" + (f" (vistas {', '.join(row['images'])})" if row['images'] else '')
                     + ". Corregir el intervalo de la ficha, no la signatura."),
            'faltan': list(UNPROVEN),
        }
        for field in UNPROVEN:  # empty strings, never null: a loader that wants text never chokes on this row
            prop[field] = ''
        proposals[key] = prop
    return [proposals[k] for k in order], refusals


def notice(prop):
    """The draft a person sends to the archive, in Spanish and in their own voice. It asks for one thing and
    carries no personal data: no name, no tree, no reading."""
    images = f" (vistas {', '.join(prop['imagenes'])})" if prop['imagenes'] else ''
    return (f"<!-- BORRADOR: revisar y firmar antes de enviar. No se envía solo. -->\n"
            f"Asunto: corrección del intervalo de años de la ficha {prop['signatura']}\n\n"
            f"Estimados señores:\n\n"
            f"Al preparar mis propios índices con la signatura {prop['signatura']}, las imágenes que he abierto "
            f"muestran años fuera del intervalo que anuncia la ficha.\n\n"
            f"- La ficha declara: {prop['antes']['desde']}-{prop['antes']['hasta']}\n"
            f"- Las imágenes leídas muestran: {prop['desde']}-{prop['hasta']}{images}\n"
            + (f"- Ficha: {prop['url']}\n" if prop['url'] else '')
            + f"\nNo pido nada del fondo: solo que se revise el intervalo de años de la descripción, si lo "
              f"consideran procedente. No incluyo ningún dato personal en este aviso.\n\n"
              f"Un saludo,\n<firma>\n")


def _slug(book):
    return re.sub(r'[^0-9A-Za-z._-]+', '-', book).strip('-') or 'libro'


def _slugs(proposals):
    """One file name per correction, keyed by book and url: a book with two fichas gets one notice each, and two
    labels that fold to the same slug ("MS/12" and "MS 12") never overwrite each other."""
    seen, out = {}, {}
    for prop in proposals:
        key, base = (prop['signatura'], prop['url']), _slug(prop['signatura'])
        seen[base] = seen.get(base, 0) + 1
        out[key] = base if seen[base] == 1 else f'{base}-{seen[base]}'
    return out


def drafts(state, out, today):
    """Write the drafts under `out` and return (proposals, refusals, unreadable, written paths)."""
    rows, unreadable = read_notes(os.path.join(state, CATALOGUE))
    proposals, refusals = corrections(rows, today)
    lacunae = [r for r in rows if r['kind'] == NOT_A_CORRECTION]
    written = []
    if proposals or lacunae:
        os.makedirs(out, exist_ok=True)
    if proposals:
        path = os.path.join(out, 'atlas-fuentes-propuesta.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(proposals, fh, ensure_ascii=False, indent=2)
            fh.write('\n')
        written.append(path)
    slugs = _slugs(proposals)
    for prop in proposals:
        path = os.path.join(out, f"aviso-{slugs[(prop['signatura'], prop['url'])]}.md")
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(notice(prop))
        written.append(path)
    if lacunae:
        path = os.path.join(out, 'lacunas.md')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('# Lagunas que otra copia cubre: no son correcciones\n\n')
            for row in lacunae:
                fh.write(f"- {row['book']}: la ficha declara {row['declared']}, las lecturas dan "
                         f"{row['seen']}. Lo cubre otra copia: no se avisa a la web de origen.\n")
        written.append(path)
    return proposals, refusals, unreadable, written


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    p = argparse.ArgumentParser(prog='gwt-catalogue', description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest='command', required=True)
    d = sub.add_parser('drafts', help='write the Atlas correction and the archive notice from the notes')
    d.add_argument('--state-dir', help='where catalogue.tsv is (default: $GWT_STATE_DIR, else the usual state dir)')
    d.add_argument('--out', required=True, help='folder for the drafts')
    d.add_argument('--today', help='date to stamp as fecha_cotejo (default: today)')
    d.add_argument('--json', action='store_true', help='print the drafts as JSON')
    a = p.parse_args(argv)

    today = a.today or datetime.date.today().isoformat()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', today):
        print(f"gwt-catalogue: --today wants a date as yyyy-mm-dd, not «{today}»", file=sys.stderr)
        return 2
    proposals, refusals, unreadable, written = drafts(a.state_dir or state_dir(), a.out, today)
    if a.json:
        print(json.dumps({'proposals': proposals, 'refusals': refusals, 'unreadable': unreadable,
                          'written': written}, ensure_ascii=False, indent=1))
        return 0
    for prop in proposals:
        print(f"{prop['signatura']}\t{prop['antes']['desde']}-{prop['antes']['hasta']} -> "
              f"{prop['desde']}-{prop['hasta']}\t{prop['url'] or '-'}")
    for refusal in refusals:
        print(f"gwt-catalogue: {refusal['why']}: no hay aviso para esa fila", file=sys.stderr)
    if unreadable:
        print(f'gwt-catalogue: {unreadable} líneas de {CATALOGUE} no se pudieron leer', file=sys.stderr)
    if not proposals and not refusals:
        print('gwt-catalogue: no hay nada que corregir en las notas')
    else:
        print(f"gwt-catalogue: {len(proposals)} correcciones, {len(refusals)} sin aviso -> {a.out}")
    return 0


if __name__ == '__main__':
    sys.exit(main())
