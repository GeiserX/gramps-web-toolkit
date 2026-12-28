"""Registro de fricción del toolkit: cada agente anota lo que le pasó en el momento.

Una nota es una línea JSONL con el comando, lo que se esperaba y lo que pasó. Cada agente escribe en su
propio fichero (`<almacén>/<agente>.jsonl`), así dos agentes que trabajan a la vez nunca se pisan. `dump`
vuelca las notas a la página del backlog sin duplicar: cada entrada que escribe lleva un marcador
`<!-- feedback:<id> -->`, y una nota cuyo marcador ya está en la página no se repite, la haya volcado quien
la haya volcado. El id es la huella del contenido, así que dos agentes que anotan la misma fricción con las
mismas palabras producen una sola entrada. Una entrada escrita a mano en la página no lleva marcador: se
reconoce por su texto (el comando y lo que pasó, juntos en la misma entrada) y tampoco se repite.

Offline, biblioteca estándar, nunca toca la red.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

KINDS = ('fallo', 'hueco', 'mejora')
COSTS = ('S', 'M', 'L')
DEFAULT_AGENT = 'local'
MARKER = '<!-- feedback:%s -->'
_MARKER_RE = re.compile(r'<!-- feedback:([0-9a-f]{12}) -->')
_HEADING_RE = re.compile(r'^## (\d+)\. ', re.MULTILINE)
_REQUIRED = ('id', 'ts', 'agent', 'command', 'expected', 'got')
SKIPPED_FILE = 'saltadas.jsonl'


class FeedbackError(ValueError):
    """Entrada inválida: la nota no se escribe."""


def _clean(text):
    """Una nota es una línea: los saltos y los espacios de más se juntan."""
    return ' '.join(str(text).split())


def store_dir(explicit=None):
    """El almacén: `--store`, o `GWT_FEEDBACK_DIR`, o el estado del usuario."""
    if explicit:
        return Path(explicit)
    env = os.environ.get('GWT_FEEDBACK_DIR')
    if env:
        return Path(env)
    base = os.environ.get('XDG_STATE_HOME') or os.path.join(os.path.expanduser('~'), '.local', 'state')
    return Path(base) / 'gwt-feedback'


def fingerprint(command, expected, got):
    """El id de una nota: lo que la hace la misma nota aunque la escriba otro agente."""
    raw = '\x1f'.join(_clean(part).casefold() for part in (command, expected, got))
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]


def make_note(command, expected, got, *, agent=DEFAULT_AGENT, kind='fallo', cost='S', case='', now=None):
    """La nota validada y con su id. Cualquier campo vacío o fuera de lista es un error, no una nota a medias."""
    command, expected, got = _clean(command), _clean(expected), _clean(got)
    agent = _clean(agent) or DEFAULT_AGENT
    if not command:
        raise FeedbackError('la nota necesita el comando que falló (--command)')
    if not expected:
        raise FeedbackError('la nota necesita lo que se esperaba (--expected)')
    if not got:
        raise FeedbackError('la nota necesita lo que pasó (--got)')
    if kind not in KINDS:
        raise FeedbackError('tipo desconocido: %s (vale %s)' % (kind, ', '.join(KINDS)))
    if cost and cost not in COSTS:
        raise FeedbackError('coste desconocido: %s (vale %s, o vacío)' % (cost, ', '.join(COSTS)))
    stamp = now or datetime.now(timezone.utc)
    return {
        'id': fingerprint(command, expected, got),
        'ts': stamp.astimezone(timezone.utc).replace(microsecond=0).isoformat(),
        'agent': agent,
        'command': command,
        'expected': expected,
        'got': got,
        'kind': kind,
        'cost': cost,
        'case': _clean(case),
    }


def agent_file(store, agent):
    """El fichero de un agente, con el nombre saneado: ni barras ni nada que salga del almacén."""
    name = re.sub(r'[^A-Za-z0-9._-]+', '-', _clean(agent)).strip('.-') or DEFAULT_AGENT
    return Path(store) / (name + '.jsonl')


def read_file(path):
    """Las notas de un fichero y las líneas que no se pudieron leer. Una línea mala no borra las buenas."""
    path = Path(path)
    notes, bad = [], []
    if not path.exists():
        return notes, bad
    with open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad.append('%s:%d no es JSON' % (path.name, number))
                continue
            if not isinstance(row, dict) or any(not row.get(key) for key in _REQUIRED):
                bad.append('%s:%d no es una nota (faltan %s)' % (path.name, number, '/'.join(_REQUIRED)))
                continue
            notes.append(row)
    return notes, bad


def add_note(store, note):
    """Escribe la nota al final del fichero de su agente. Si ya está, no la repite: devuelve False."""
    path = agent_file(store, note['agent'])
    existing, _ = read_file(path)
    if any(row['id'] == note['id'] for row in existing):
        return False
    store = Path(store)
    store.mkdir(parents=True, exist_ok=True, mode=0o700)
    line = json.dumps(note, ensure_ascii=False, sort_keys=True) + '\n'
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as handle:
        handle.write(line)
    return True


def read_skipped(store):
    """Las notas que alguien ya miró y no van a la página, con su motivo y las líneas ilegibles."""
    path = Path(store) / SKIPPED_FILE
    skipped, bad = {}, []
    if not path.exists():
        return skipped, bad
    with open(path, encoding='utf-8') as handle:
        for number, line in enumerate(handle, 1):
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad.append('%s:%d no es JSON' % (SKIPPED_FILE, number))
                continue
            if not isinstance(row, dict) or not row.get('id'):
                bad.append('%s:%d no dice qué nota salta' % (SKIPPED_FILE, number))
                continue
            skipped[row['id']] = row
    return skipped, bad


def skip_note(store, note_id, porque, *, agent=DEFAULT_AGENT, now=None):
    """Apunta que una nota ya está en la página o no va: la siguiente pasada de `dump` no la escribe."""
    note_id = _clean(note_id).lower()
    porque = _clean(porque)
    if not re.fullmatch(r'[0-9a-f]{12}', note_id):
        raise FeedbackError('el id de una nota son 12 dígitos hexadecimales: %s' % (note_id or '(vacío)'))
    if not porque:
        raise FeedbackError('di por qué salta (--porque): lo leerá quien vuelva a la nota')
    path = Path(store) / SKIPPED_FILE
    Path(store).mkdir(parents=True, exist_ok=True, mode=0o700)
    already, _ = read_skipped(store)
    if note_id in already:
        return False
    row = {'id': note_id, 'porque': porque, 'agent': _clean(agent) or DEFAULT_AGENT,
           'ts': (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(microsecond=0).isoformat()}
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, 'a', encoding='utf-8') as handle:
        handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + '\n')
    return True


def collect(store):
    """Todas las notas del almacén, una por id, con los agentes que la anotaron y las líneas ilegibles."""
    notes, bad = {}, []
    for path in sorted(Path(store).glob('*.jsonl')):
        if path.name == SKIPPED_FILE:
            continue
        rows, broken = read_file(path)
        bad.extend(broken)
        for row in rows:
            if row['id'] in notes:
                if row['agent'] not in notes[row['id']]['agents']:
                    notes[row['id']]['agents'].append(row['agent'])
                continue
            row = dict(row)
            row['agents'] = [row['agent']]
            notes[row['id']] = row
    skipped, broken = read_skipped(store)
    bad.extend(broken)
    for note_id in skipped:
        notes.pop(note_id, None)
    return sorted(notes.values(), key=lambda row: (row['ts'], row['id'])), bad


def _day(note):
    return note['ts'][:10]


def section(note, number):
    """Una nota como entrada del backlog, con su marcador para no volver a escribirla."""
    agents = ', '.join(note.get('agents') or [note['agent']])
    cost = note.get('cost') or '?'
    kind = note.get('kind') or 'fallo'
    return (
        '## {number}. {command}: {expected}\n'
        '{marker}\n'
        '\n'
        '**Qué pasa.** {got}\n'
        '\n'
        '**Cómo comprobarlo.** `{command}`\n'
        '\n'
        '**Coste.** {cost}\n'
        '\n'
        '**Origen.** Nota de {agents}, {day} ({kind}).\n'
    ).format(
        number=number, command=note['command'], expected=note['expected'],
        marker=MARKER % note['id'], got=note['got'], cost=cost,
        agents=agents, day=_day(note), kind=kind,
    )


def _flat(text):
    """El texto comparable de una entrada: sin espaciado de más, sin acentos de formato ni mayúsculas."""
    return _clean(text).casefold().replace('`', '').replace('*', '')


def _page_blocks(page_text):
    """Las entradas que la página ya tiene, como texto comparable, sin su número de cabecera."""
    return [_flat(part) for part in re.split(r'^## ', page_text, flags=re.MULTILINE)[1:]]


def _already_on_page(note, blocks):
    """Si una entrada de la página, escrita a mano o volcada antes, ya cuenta esta misma fricción.

    Se pide el comando y lo que pasó en la misma entrada: el comando solo lo comparten muchas notas del
    mismo programa, y el relato solo puede aparecer en otra entrada por casualidad.
    """
    command = _flat(note['command'])
    got = _flat(note['got'])
    return any(command in block and got in block for block in blocks)


def next_number(page_text):
    """El número que sigue al último `## N.` de la página, para no repetir la numeración."""
    found = [int(match) for match in _HEADING_RE.findall(page_text)]
    return max(found) + 1 if found else 1


def merge(page_text, notes):
    """Añade a la página las notas que no están ya. Devuelve el texto nuevo, las añadidas y las saltadas."""
    seen = set(_MARKER_RE.findall(page_text))
    on_page = _page_blocks(page_text)
    number = next_number(page_text)
    added, skipped, blocks = [], [], []
    for note in notes:
        if note['id'] in seen or _already_on_page(note, on_page):
            skipped.append(note)
            continue
        seen.add(note['id'])
        block = section(note, number)
        blocks.append(block)
        on_page.append(_flat(block))
        added.append(note)
        number += 1
    text = page_text.rstrip('\n')
    if blocks:
        text = text + '\n\n' + '\n\n'.join(block.rstrip('\n') for block in blocks)
    return text + '\n', added, skipped


def _write_page(path, text):
    path = Path(path)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(text, encoding='utf-8')
    os.replace(tmp, path)


def _cmd_add(args):
    agent = getattr(args, 'agent', None) or os.environ.get('GWT_AGENT') or DEFAULT_AGENT
    note = make_note(args.command, args.expected, args.got, agent=agent,
                     kind=args.kind, cost=args.cost, case=args.case)
    store = store_dir(getattr(args, 'store', None))
    if add_note(store, note):
        print('nota %s en %s' % (note['id'], agent_file(store, note['agent'])))
    else:
        print('ya estaba: nota %s (sin cambios)' % note['id'])
    return 0


def _cmd_skip(args):
    store = store_dir(getattr(args, 'store', None))
    agent = getattr(args, 'agent', None) or os.environ.get('GWT_AGENT') or DEFAULT_AGENT
    notes, _ = collect(store)
    known = {note['id'] for note in notes}
    if skip_note(store, args.id, args.porque, agent=agent):
        aviso = '' if args.id in known else ' (no está en el almacén: la nota que llegue con ese id tampoco irá a la página)'
        print('saltada %s%s' % (args.id, aviso))
    else:
        print('ya estaba saltada: %s (sin cambios)' % args.id)
    return 0


def _cmd_list(args):
    store = store_dir(getattr(args, 'store', None))
    notes, bad = collect(store)
    for line in bad:
        print('aviso: %s' % line, file=sys.stderr)
    agent = getattr(args, 'agent', None)
    if agent:
        notes = [note for note in notes if agent in note['agents']]
    if args.limit:
        notes = notes[-args.limit:]
    if args.json:
        print(json.dumps({'count': len(notes), 'notes': notes}, ensure_ascii=False, indent=2))
    else:
        if not notes:
            print('sin notas en %s' % store)
        for note in notes:
            print('%s  %s  %s  %s  ->  %s' % (
                note['id'], _day(note), ','.join(note['agents']), note['command'], note['expected']))
    return 0


def _cmd_dump(args):
    store = store_dir(getattr(args, 'store', None))
    notes, bad = collect(store)
    if bad:
        for line in bad:
            print('aviso: %s' % line, file=sys.stderr)
        print('no se toca la página: hay %d línea(s) ilegible(s) en el almacén' % len(bad), file=sys.stderr)
        return 2
    saltadas, _ = read_skipped(store)
    page = Path(args.page)
    text = page.read_text(encoding='utf-8') if page.exists() else ''
    new_text, added, skipped = merge(text, notes)
    if args.dry_run:
        if added:
            print('\n'.join(section(note, next_number(text) + index) for index, note in enumerate(added)))
        print('%d nota(s) nueva(s), %d ya estaban, %d saltadas' % (len(added), len(skipped), len(saltadas)), file=sys.stderr)
        return 0
    if added:
        _write_page(page, new_text)
    print('%d nota(s) nueva(s) en %s, %d ya estaban, %d saltadas' % (len(added), page, len(skipped), len(saltadas)))
    return 0


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--store', default=argparse.SUPPRESS,
                        help='almacén de notas (por defecto GWT_FEEDBACK_DIR o el estado del usuario)')
    common.add_argument('--agent', default=argparse.SUPPRESS,
                        help='quién anota, o de quién se listan (por defecto GWT_AGENT o "%s")' % DEFAULT_AGENT)
    parser = argparse.ArgumentParser(
        prog='gwt-feedback', parents=[common],
        description='Anota la fricción del toolkit en el momento y vuelca las notas al backlog sin duplicar.')
    sub = parser.add_subparsers(dest='command_name', required=True)

    add = sub.add_parser('add', parents=[common], help='anota una fricción ahora que la tienes delante')
    add.add_argument('--command', required=True, help='el comando que falló o faltó, con sus argumentos')
    add.add_argument('--expected', required=True, help='lo que esperabas que hiciera')
    add.add_argument('--got', required=True, help='lo que pasó de verdad')
    add.add_argument('--kind', default='fallo', choices=KINDS, help='fallo, hueco o mejora')
    add.add_argument('--cost', default='S', help='coste estimado: S, M o L')
    add.add_argument('--case', default='', help='el caso que la motiva, si lo hay')
    add.set_defaults(handler=_cmd_add)

    skip = sub.add_parser('skip', parents=[common], help='apunta que una nota no va a la página, con el motivo')
    skip.add_argument('id', help='el id de la nota (el que imprimió add)')
    skip.add_argument('--porque', required=True, help='por qué salta: ya está en la página, es un fallo del sitio...')
    skip.set_defaults(handler=_cmd_skip)

    listing = sub.add_parser('list', parents=[common], help='las notas del almacén, la más vieja primero')
    listing.add_argument('--json', action='store_true', help='salida JSON')
    listing.add_argument('--limit', type=int, default=0, help='solo las N más recientes')
    listing.set_defaults(handler=_cmd_list)

    dump = sub.add_parser('dump', parents=[common], help='vuelca al backlog las notas que la página no tiene ya')
    dump.add_argument('--page', default='docs/backlog.md', help='la página del backlog')
    dump.add_argument('--dry-run', action='store_true', help='enseña lo que escribiría, sin tocar la página')
    dump.set_defaults(handler=_cmd_dump)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except FeedbackError as error:
        print('error: %s' % error, file=sys.stderr)
        return 2
    except OSError as error:
        print('error: %s' % error, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
