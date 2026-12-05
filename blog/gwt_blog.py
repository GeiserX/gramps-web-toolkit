"""gwt-blog: from a find to a draft post, with its crops and citations checked.

An agent fills a find sheet (a JSON file) with three blocks: what was looked for (`buscaba`), what was read
(`leido`: the sources, each with shelf mark, book, images and ark) and what was found (`descubierto`: the
readings). Each reading carries its text, kind, date, level of reading (`nivel`: alta, media or baja),
citation (shelf mark, book, image, ark), the file name of its crop in the crops directory, its caption and the
people it names (each with a name and a date). An optional `indice` block holds the crop of the index entry, for
the stories where the index and the act disagree, with the same citation rules.

  gwt-blog borrador --ficha hallazgo.json --recortes dir/ --salida borrador.md [--vivos vivos.txt] [--umbral 1900]
  gwt-blog revisar  --ficha hallazgo.json --recortes dir/ borrador.md [--vivos vivos.txt] [--umbral 1900]

`borrador` writes the draft; `revisar` re-checks a draft after a human edited it. Both refuse (exit 1, listing
every problem) when a reading lacks its level, its crop, its crop file or its ark/image/shelf mark, when the
draft drops a reading's crop or marker, or when the privacy filter fires: a date past the threshold (default
1900) on a named person, on a reading, or anywhere in the free text of the sheet or the draft, or a person on
the living list. Nothing is ever published: the tool writes a local draft
marked BORRADOR and stops. Offline, standard library only.
"""
import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

YEAR = re.compile(r'\b(1[5-9]\d\d|20\d\d)\b')
MARK = re.compile(r'<!--\s*lectura:([^\s>]+)\s*-->')
READING_KEYS = ('id', 'texto', 'tipo', 'fecha', 'signatura', 'libro', 'imagen', 'ark', 'recorte', 'leyenda', 'nivel')
INDEX_KEYS = ('texto', 'leyenda', 'signatura', 'libro', 'imagen', 'ark', 'recorte')
LEVELS = ('alta', 'media', 'baja')


def fold(name):
    """A name without accents, case or extra spaces, so the living list matches either spelling."""
    flat = unicodedata.normalize('NFKD', str(name))
    return ' '.join(''.join(c for c in flat if not unicodedata.combining(c)).lower().split())


def years_in(text):
    """The four-digit years (1500-2099) written in a date or free text."""
    return {int(y) for y in YEAR.findall(str(text))}


def load_sheet(path):
    """The find sheet as a dict; ValueError with the reason on any bad input."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            sheet = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f'cannot read the find sheet: {exc}')
    if not isinstance(sheet, dict):
        raise ValueError('the find sheet is not a JSON object')
    for block in ('titulo', 'buscaba', 'leido', 'descubierto'):
        if block not in sheet:
            raise ValueError(f'the find sheet lacks the block: {block}')
    if not isinstance(sheet['leido'], list) or not isinstance(sheet['descubierto'], list):
        raise ValueError('leido and descubierto must be lists')
    return sheet


def load_living(path):
    """The folded names of the living list, one per line; empty when no list is given."""
    if not path:
        return set()
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            return {fold(line) for line in fh if line.strip()}
    except OSError as exc:
        raise ValueError(f'cannot read the living list: {exc}')


def privacy_problems(rid, texts, personas, living, threshold):
    """The privacy problems of one reading: a date past the threshold in any of its texts, a named
    person on the living list, a person's date past the threshold."""
    out = []
    for text in texts:
        late = [y for y in years_in(text) if y > threshold]
        if late:
            out.append(f'{rid}: a text carries a date past {threshold} ({max(late)})')
    for person in personas:
        name, date = person.get('nombre', ''), person.get('fecha', '')
        if fold(name) in living:
            out.append(f'{rid}: {name} is on the living list')
        late_p = [y for y in years_in(date) if y > threshold]
        if late_p:
            out.append(f'{rid}: {name} has a date past {threshold} ({max(late_p)})')
    return out


def crop_problems(rid, item, keys, crops):
    """The problems of one reading or of the index crop: missing keys, a crop file that is not there."""
    out = [f'{rid}: lacks {key}' for key in keys
           if item.get(key) is None or not str(item.get(key, '')).strip()]
    crop = str(item.get('recorte', ''))
    if crop and not (crops / crop).is_file():
        out.append(f'{rid}: the crop {crop} is not in the crops directory')
    return out


def reading_problems(reading, crops, living, threshold):
    """The problems of one reading: missing keys or citation, a missing crop file, the privacy filter."""
    if not isinstance(reading, dict):
        return ['a reading in descubierto is not an object']
    rid = reading.get('id', '?')
    out = crop_problems(rid, reading, READING_KEYS, crops)
    if str(reading.get('nivel', '')).strip() and reading.get('nivel') not in LEVELS:
        out.append(f'{rid}: the level must be one of {"/".join(LEVELS)}')
    texts = (reading.get('fecha', ''), reading.get('texto', ''), reading.get('leyenda', ''))
    return out + privacy_problems(rid, texts, reading.get('personas', []), living, threshold)


def problems(sheet, crops, living, threshold):
    """Every problem of the sheet: the list is empty when the draft may be written."""
    out = []
    if not crops.is_dir():
        out.append(f'the crops directory does not exist: {crops}')
        return out
    for i, source in enumerate(sheet['leido']):
        for key in ('signatura', 'libro', 'imagenes', 'ark'):
            if not isinstance(source, dict) or not str(source.get(key, '')).strip():
                out.append(f'source {i + 1} of leido lacks {key}')
    for reading in sheet['descubierto']:
        out.extend(reading_problems(reading, crops, living, threshold))
    indice = sheet.get('indice')
    if indice is not None:
        if not isinstance(indice, dict):
            out.append('the indice block is not an object')
        else:
            out.extend(crop_problems('indice', indice, INDEX_KEYS, crops))
            out.extend(privacy_problems('indice', (indice.get('texto', ''), indice.get('leyenda', '')),
                                        indice.get('personas', []), living, threshold))
    late_b = [y for y in years_in(sheet.get('buscaba', '')) if y > threshold]
    if late_b:
        out.append(f'buscaba carries a date past {threshold} ({max(late_b)})')
    ids = [r.get('id') for r in sheet['descubierto'] if isinstance(r, dict)]
    if len(ids) != len(set(ids)):
        out.append('two readings share an id')
    return out


def render(sheet):
    """The draft as Markdown: BORRADOR banner, the three blocks, each reading with crop and citation."""
    lines = [f"# {sheet['titulo']}", '',
             '> **BORRADOR**: no publicar sin el OK de Marco.', '',
             '## Qué se buscaba', '', str(sheet['buscaba']), '',
             '## Qué se leyó', '']
    for source in sheet['leido']:
        lines.append(f"- {source['signatura']}, {source['libro']}, imágenes {source['imagenes']}, ark {source['ark']}")
    lines += ['', '## Qué se descubrió', '']
    for r in sheet['descubierto']:
        lines += [str(r['texto']), '',
                  f"![{r['leyenda']}](recortes/{r['recorte']})", '',
                  f"{r['tipo']}, {r['fecha']}. Nivel de lectura: {r['nivel']}. Signatura {r['signatura']}, {r['libro']}, "
                  f"imagen {r['imagen']}, ark {r['ark']}. <!-- lectura:{r['id']} -->", '']
    indice = sheet.get('indice')
    if indice:
        lines += ['## El índice', '', str(indice['texto']), '',
                  f"![{indice['leyenda']}](recortes/{indice['recorte']})", '',
                  f"Signatura {indice['signatura']}, {indice['libro']}, imagen {indice['imagen']}, "
                  f"ark {indice['ark']}. <!-- lectura:indice -->", '']
    return '\n'.join(lines)


def draft_problems(text, sheet, threshold):
    """The problems of an edited draft: a reading lost its marker or its crop, a marker is unknown,
    or a date past the threshold slipped into the free text."""
    out = []
    known = {str(r.get('id')): r for r in sheet['descubierto'] if isinstance(r, dict)}
    if isinstance(sheet.get('indice'), dict):
        known['indice'] = sheet['indice']
    marks = MARK.findall(text)
    for rid in marks:
        if rid not in known:
            out.append(f'the draft cites an unknown reading: {rid}')
    for rid, reading in known.items():
        if rid not in marks:
            out.append(f'{rid}: the draft lost the reading marker')
        if str(reading.get('recorte', '')) not in text:
            out.append(f'{rid}: the draft lost the crop {reading.get("recorte")}')
    late = [y for y in years_in(MARK.sub('', text)) if y > threshold]
    if late:
        out.append(f'the draft text carries a date past {threshold} ({max(late)})')
    return out


def checked(args):
    """The loaded (sheet, living); ValueError with the reason on bad input."""
    return load_sheet(args.ficha), load_living(args.vivos)


def report(bad):
    """Print every problem and return 1, or say nothing and return 0."""
    for one in bad:
        print('gwt-blog: ' + one, file=sys.stderr)
    return 1 if bad else 0


def cmd_borrador(args):
    try:
        sheet, living = checked(args)
    except ValueError as exc:
        print(f'gwt-blog: {exc}', file=sys.stderr)
        return 2
    bad = problems(sheet, Path(args.recortes), living, args.umbral)
    if bad:
        return report(bad)
    try:
        Path(args.salida).write_text(render(sheet), encoding='utf-8')
    except OSError as exc:
        print(f'gwt-blog: cannot write the draft: {exc}', file=sys.stderr)
        return 2
    print(args.salida)
    return 0


def cmd_revisar(args):
    try:
        sheet, living = checked(args)
    except ValueError as exc:
        print(f'gwt-blog: {exc}', file=sys.stderr)
        return 2
    bad = problems(sheet, Path(args.recortes), living, args.umbral)
    try:
        text = Path(args.borrador).read_text(encoding='utf-8')
    except OSError as exc:
        print(f'gwt-blog: cannot read the draft: {exc}', file=sys.stderr)
        return 2
    return report(bad + draft_problems(text, sheet, args.umbral))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-blog', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    bo = sub.add_parser('borrador', help='write the draft of a find sheet; refuses on any problem')
    bo.add_argument('--ficha', required=True)
    bo.add_argument('--recortes', required=True)
    bo.add_argument('--salida', required=True)
    bo.add_argument('--vivos')
    bo.add_argument('--umbral', type=int, default=1900)
    bo.set_defaults(fn=cmd_borrador)
    re_ = sub.add_parser('revisar', help='re-check an edited draft against its find sheet')
    re_.add_argument('--ficha', required=True)
    re_.add_argument('--recortes', required=True)
    re_.add_argument('borrador')
    re_.add_argument('--vivos')
    re_.add_argument('--umbral', type=int, default=1900)
    re_.set_defaults(fn=cmd_revisar)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
