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
import html
import json
import os
import re
import stat
import sys
import unicodedata
from pathlib import Path
from urllib.parse import quote

YEAR = re.compile(r'(?<!\d)(\d{4})(?!\d)')
BANNER = '> **BORRADOR**: no publicar sin autorización.'
READING_ID = re.compile(r'[\w.-]+')
MARK = re.compile(r'<!--\s*lectura:([^\s>]+)\s*-->')
READING_KEYS = ('id', 'texto', 'tipo', 'fecha', 'signatura', 'libro', 'imagen', 'ark', 'recorte', 'leyenda', 'nivel')
INDEX_KEYS = ('texto', 'leyenda', 'signatura', 'libro', 'imagen', 'ark', 'recorte')
LEVELS = ('alta', 'media', 'baja')
FENCE = re.compile(r' {0,3}(`{3,}|~{3,})')
LINK_TARGET = re.compile(r'\]\([^)]*\)|\]\[[^\]]*\]')


def fold(name):
    """A name without accents, case or extra spaces, so the living list matches either spelling."""
    flat = unicodedata.normalize('NFKD', str(name))
    return ' '.join(''.join(c for c in flat if not unicodedata.combining(c)).lower().split())


def years_in(text):
    """The four-digit years written in a date or free text."""
    # Markdown shows `19&#50;3` as 1923, so decode character references before reading years.
    return {int(y) for y in YEAR.findall(unicodedata.normalize('NFKC', html.unescape(str(text))))}


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate field in the find sheet')
        result[key] = value
    return result


def load_sheet(path):
    """The find sheet as a dict; ValueError with the reason on any bad input."""
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            sheet = json.load(fh, object_pairs_hook=unique_fields)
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


def mentions_living(text, living):
    """Check whole names even when Markdown or punctuation separates the words."""
    def words(value):
        # Markdown shows `&nbsp;` or `&#32;` as a space, so decode character references first.
        return ' '.join(re.findall(r'[^\W_]+', fold(html.unescape(str(value)))))

    # Markdown does not show a link's target, so `[Ficticia](#x) Ejemplo` reads as `Ficticia Ejemplo`.
    shown = [f' {words(t)} ' for t in (text, LINK_TARGET.sub(']', str(text)))]
    return any(f' {words(name)} ' in seen for name in living if words(name) for seen in shown)


def field_present(value):
    return (isinstance(value, str) and bool(value.strip())) or type(value) is int


def privacy_problems(rid, texts, personas, living, threshold):
    """The privacy problems of one reading: a date past the threshold in any of its texts, a named
    person on the living list, a person's date past the threshold."""
    out = []
    for text in texts:
        late = [y for y in years_in(text) if y > threshold]
        if late:
            out.append(f'{rid}: a text carries a date past {threshold} ({max(late)})')
        if mentions_living(text, living):
            out.append(f'{rid}: a text mentions someone on the living list')
    if not isinstance(personas, list):
        return out + [f'{rid}: personas must be a list']
    for person in personas:
        if not isinstance(person, dict) or not isinstance(person.get('nombre'), str) or not person['nombre'].strip() or not field_present(person.get('fecha')):
            out.append(f'{rid}: each person needs a name and date')
            continue
        name, date = person['nombre'], person['fecha']
        if mentions_living(name, living):
            out.append(f'{rid}: a person is on the living list')
        if mentions_living(date, living) or any(y > threshold for y in years_in(name)):
            out.append(f'{rid}: a person field fails the privacy filter')
        late_p = [y for y in years_in(date) if y > threshold]
        if late_p:
            out.append(f'{rid}: a person has a date past {threshold} ({max(late_p)})')
    return out


def regular_file(path):
    """True for a regular file that is not a symlink, False when nothing is there. Any other answer of the
    filesystem (a name too long, no permission) is raised as OSError: `Path.is_file` hides it from Python 3.14
    on, and a crop the tool could not look at is a fatal error, not a missing crop."""
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return False


def crop_problems(rid, item, keys, crops):
    """The problems of one reading or of the index crop: missing keys, a crop file that is not there."""
    out = [f'{rid}: lacks {key}' for key in keys
           if not field_present(item.get(key))]
    crop = str(item.get('recorte', ''))
    if not isinstance(item.get('recorte'), str) or Path(crop).name != crop or '\\' in crop or '\x00' in crop:
        out.append(f'{rid}: the crop must be a file name')
    elif not regular_file(crops / crop):
        out.append(f'{rid}: the crop is not a regular file in the crops directory')
    return out


def reading_problems(reading, crops, living, threshold, number):
    """The problems of one reading: missing keys or citation, a missing crop file, the privacy filter."""
    if not isinstance(reading, dict):
        return ['a reading in descubierto is not an object']
    rid = f'reading {number}'
    out = crop_problems(rid, reading, READING_KEYS, crops)
    if str(reading.get('nivel', '')).strip() and reading.get('nivel') not in LEVELS:
        out.append(f'{rid}: the level must be one of {"/".join(LEVELS)}')
    key = str(reading.get('id', ''))
    if not READING_ID.fullmatch(key) or key == 'indice':
        out.append(f'{rid}: invalid or reserved reading id')
    texts = [reading.get(k, '') for k in READING_KEYS]
    return out + privacy_problems(rid, texts, reading.get('personas'), living, threshold)


def problems(sheet, crops, living, threshold):
    """Every problem of the sheet: the list is empty when the draft may be written."""
    out = []
    if not crops.is_dir():
        out.append(f'the crops directory does not exist: {crops}')
        return out
    for key in ('titulo', 'buscaba'):
        if not isinstance(sheet[key], str) or not sheet[key].strip():
            out.append(f'{key} must be nonempty text')
    if not sheet['leido'] or not sheet['descubierto']:
        out.append('at least one source and one reading are required')
    out.extend(privacy_problems('sheet', [sheet['titulo'], sheet['buscaba']], [], living, threshold))
    for i, source in enumerate(sheet['leido']):
        if isinstance(source, dict):
            out.extend(privacy_problems(f'source {i + 1}', source.values(), [], living, threshold))
        for key in ('signatura', 'libro', 'imagenes', 'ark'):
            if not isinstance(source, dict) or not field_present(source.get(key)):
                out.append(f'source {i + 1} of leido lacks {key}')
    for i, reading in enumerate(sheet['descubierto'], 1):
        out.extend(reading_problems(reading, crops, living, threshold, i))
    indice = sheet.get('indice')
    if indice is not None:
        if not isinstance(indice, dict):
            out.append('the indice block is not an object')
        else:
            out.extend(crop_problems('indice', indice, INDEX_KEYS, crops))
            out.extend(privacy_problems('indice', [indice.get(k, '') for k in INDEX_KEYS],
                                        indice.get('personas', []), living, threshold))
    ids = [str(r.get('id')) for r in sheet['descubierto'] if isinstance(r, dict)]
    if len(ids) != len(set(ids)):
        out.append('two readings share an id')
    return out


def crop_link(item, directory):
    return quote(f"{directory}/{item['recorte']}")


def render(sheet, directory='recortes'):
    """The draft as Markdown: BORRADOR banner, the three blocks, each reading with crop and citation."""
    lines = [f"# {sheet['titulo']}", '',
             BANNER, '',
             '## Qué se buscaba', '', str(sheet['buscaba']), '',
             '## Qué se leyó', '']
    for source in sheet['leido']:
        lines.append(f"- {source['signatura']}, {source['libro']}, imágenes {source['imagenes']}, ark {source['ark']}")
    lines += ['', '## Qué se descubrió', '']
    for r in sheet['descubierto']:
        lines += [str(r['texto']), '',
                  f"![{r['leyenda']}]({crop_link(r, directory)})", '',
                  f"{r['tipo']}, {r['fecha']}. Nivel de lectura: {r['nivel']}. Signatura {r['signatura']}, {r['libro']}, "
                  f"imagen {r['imagen']}, ark {r['ark']}. <!-- lectura:{r['id']} -->", '']
    indice = sheet.get('indice')
    if indice:
        lines += ['## El índice', '', str(indice['texto']), '',
                  f"![{indice['leyenda']}]({crop_link(indice, directory)})", '',
                  f"Signatura {indice['signatura']}, {indice['libro']}, imagen {indice['imagen']}, "
                  f"ark {indice['ark']}. <!-- lectura:indice -->", '']
    return '\n'.join(lines)


def unfenced(text):
    """The text with every line inside a fenced code block blanked, so positions still match.
    Markdown shows a fenced image line as literal text, never as the image."""
    out, fence = [], None
    for line in text.splitlines(keepends=True):
        body = line.rstrip('\r\n')
        opened = FENCE.match(body)
        if fence is None and opened and not (opened.group(1)[0] == '`' and '`' in body[opened.end():]):
            fence = opened.group(1)
        elif fence is not None:
            closing = FENCE.match(body)
            if closing and closing.group(1)[0] == fence[0] and len(closing.group(1)) >= len(fence) \
                    and not body[closing.end():].strip():
                fence = None
        else:
            out.append(line)
            continue
        out.append(' ' * len(body) + line[len(body):])
    return ''.join(out)


def draft_problems(text, sheet, threshold, living=(), directory='recortes'):
    """The problems of an edited draft: a reading lost its marker or its crop, a marker is unknown,
    or a date past the threshold slipped into the free text."""
    out = []
    known = {str(r.get('id')): r for r in sheet['descubierto'] if isinstance(r, dict)}
    if isinstance(sheet.get('indice'), dict):
        known['indice'] = sheet['indice']
    if BANNER not in text.splitlines():
        out.append('the draft lost its BORRADOR banner')
    if mentions_living(text, living):
        out.append('the draft mentions someone on the living list')
    # A reading's marker ends its block. Checking all images together would allow
    # swapping two crops while leaving every file name and marker in the draft.
    marks = set()
    previous = 0
    visible = unfenced(text)
    for marker in MARK.finditer(text):
        rid = marker.group(1)
        block = visible[previous:marker.start()]
        previous = marker.end()
        if rid not in known:
            out.append('the draft cites an unknown reading')
            continue
        if rid in marks:
            out.append('the draft repeats a reading marker')
        marks.add(rid)
        images = re.findall(r'^!\[.*?\]\(([^()\n]+)\)\s*$', block, re.MULTILINE)
        link = crop_link(known[rid], directory)
        if link not in images:
            out.append('the draft lost a crop or moved it to another reading')
    for rid in known:
        if rid not in marks:
            out.append('the draft lost a reading marker')
    late = [y for y in years_in(MARK.sub('', text)) if y > threshold]
    if late:
        out.append(f'the draft text carries a date past {threshold} ({max(late)})')
    return out


def checked(args):
    """The loaded (sheet, living, problems); ValueError with the reason on bad input."""
    sheet, living = load_sheet(args.ficha), load_living(args.vivos)
    try:
        return sheet, living, problems(sheet, Path(args.recortes), living, args.umbral)
    except OSError as exc:  # a crop name the filesystem refuses, such as one too long
        raise ValueError(f'cannot check the crops: {exc}')


def report(bad):
    """Print every problem and return 1, or say nothing and return 0."""
    for one in bad:
        print('gwt-blog: ' + one, file=sys.stderr)
    return 1 if bad else 0


def cmd_borrador(args):
    try:
        sheet, living, bad = checked(args)
    except ValueError as exc:
        print(f'gwt-blog: {exc}', file=sys.stderr)
        return 2
    if bad:
        return report(bad)
    try:
        target = Path(args.salida)
        directory = os.path.relpath(args.recortes, target.parent)
        draft = render(sheet, directory)
        bad = draft_problems(draft, sheet, args.umbral, living, directory)
        if bad:
            return report(bad)
        try:
            draft.encode('utf-8')  # before opening the file, so a bad sheet never empties an old draft
        except UnicodeEncodeError:
            print('gwt-blog: the find sheet holds text that is not valid UTF-8', file=sys.stderr)
            return 2
        target.write_text(draft, encoding='utf-8')
    except OSError as exc:
        print(f'gwt-blog: cannot write the draft: {exc}', file=sys.stderr)
        return 2
    print(args.salida)
    return 0


def cmd_revisar(args):
    try:
        sheet, living, bad = checked(args)
    except ValueError as exc:
        print(f'gwt-blog: {exc}', file=sys.stderr)
        return 2
    if bad:
        return report(bad)
    try:
        text = Path(args.borrador).read_text(encoding='utf-8')
    except (OSError, UnicodeError) as exc:
        print(f'gwt-blog: cannot read the draft: {exc}', file=sys.stderr)
        return 2
    directory = os.path.relpath(args.recortes, Path(args.borrador).parent)
    return report(draft_problems(text, sheet, args.umbral, living, directory))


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
