#!/usr/bin/env python3
"""gwt-tablon: the shared branch board, one append-only TSV, offline, standard library only.

Use one shared board or merge separate copies. Each update appends a row. Before starting, an agent reads the
board and does not touch a branch marked busy nor repeat what is already read. When it starts, it adds a row;
when it finishes, another row freeing the branch or marking the book read. No living people in the board.

  gwt-tablon leer [TABLON] [--rama X] [--abiertos] [--caduca-minutos 60]
  gwt-tablon apuntar [TABLON] --agente A --rama R --estado ocupado|leido|libre [--nota N]
  gwt-tablon resumen [TABLON]
  gwt-tablon fusionar A.tsv B.tsv ... [--salida X.tsv]
  gwt-tablon nuevas TABLON --base OTRO.tsv

`fusionar` joins any
number of boards into one: identical rows once, ordered by hora (equal horas keep the order of the files), no row
ever dropped, so the last row of a branch still wins. `nuevas` prints only the rows of TABLON that BASE does not
have: the small file to send back instead of the whole board. `resumen` counts the branches by state and lists the
busy ones with who holds them and since when.

Rows are: hora (UTC, ISO) <tab> agente <tab> rama <tab> estado <tab> nota. The state of a branch is its last
row. The path defaults to $GWT_TABLON or ./tablon.tsv. Exit 0 on success, 2 on input it cannot use.

`leer --abiertos` prints only the branches nobody holds (leido or libre): the list a lane reads when it looks
for work. A busy row older than --caduca-minutos (default 60) is printed as `ocupado?`: the agent may have
died without freeing the branch, so verify the status before resuming work.
"""
import argparse, contextlib, datetime, fcntl, os, stat, sys, tempfile

ESTADOS = ('ocupado', 'leido', 'libre')
COLUMNS = ('hora', 'agente', 'rama', 'estado', 'nota')

def board_path(args):
    return (args.tablon[0] if args.tablon else None) or os.environ.get('GWT_TABLON') or 'tablon.tsv'

@contextlib.contextmanager
def board_lock(path):
    """The lock every writer of one board takes, on `<board>.lock` beside it: never the board, whose inode
    fusionar --salida replaces, so an append and a merge into the same board wait for each other."""
    with open(path + '.lock', 'a', encoding='utf-8') as guard:  # skipcq: PTC-W6004
        fcntl.flock(guard, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(guard, fcntl.LOCK_UN)

def read_rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        return [line.rstrip('\n').split('\t') for line in fh if line.strip()]

def clean(text):
    text = (text or '').replace('\r', ' ')
    return (text or '').replace('\t', ' ').replace('\n', ' ').strip()

def state_by_branch(rows):
    board = {}
    for row in rows:
        if len(row) >= 4:
            board[row[2]] = row
    return board

def stale(row, minutos):
    if len(row) < 4 or row[3] != 'ocupado':
        return False
    try:
        hora = datetime.datetime.fromisoformat(row[0].replace('Z', '+00:00'))
    except ValueError:
        return False
    if hora.tzinfo is None:
        hora = hora.replace(tzinfo=datetime.timezone.utc)
    return (datetime.datetime.now(datetime.timezone.utc) - hora) > datetime.timedelta(minutes=minutos)

def cmd_leer(args):
    path = board_path(args)
    if not os.path.exists(path):
        print(f'gwt-tablon: {path}: no board yet (apuntar adds rows); nothing is busy', file=sys.stderr)
    board = state_by_branch(read_rows(path))
    for rama in sorted(board):
        row = board[rama]
        if args.rama and rama != args.rama:
            continue
        if args.abiertos and row[3] == 'ocupado':
            continue
        estado = 'ocupado?' if stale(row, args.caduca_minutos) else row[3]
        nota = row[4] if len(row) > 4 else ''
        print(f'{rama}\t{estado}\t{row[1]}\t{row[0]}\t{nota}'.rstrip())
    return 0

def cmd_apuntar(args):
    if args.estado not in ESTADOS:
        print('estado: ocupado, leido o libre', file=sys.stderr)
        return 2
    if not clean(args.agente) or not clean(args.rama):
        print('agente y rama son obligatorios', file=sys.stderr)
        return 2
    # microseconds: two quick updates of one branch never write the same row, so a merge keeps both
    hora = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%fZ')
    row = '\t'.join((hora, clean(args.agente), clean(args.rama), args.estado, clean(args.nota)))
    path = board_path(args)
    with board_lock(path), open(path, 'a+b') as fh:  # skipcq: PTC-W6004
        end = fh.seek(0, os.SEEK_END)
        if end:
            fh.seek(end - 1)
            if fh.read(1) != b'\n':  # a board whose last row has no newline: end that row first
                fh.write(b'\n')
        fh.write((row + '\n').encode('utf-8'))
    return 0

def instant(hora):
    """A sort key that orders horas in time: 12:00:00.5Z after 12:00:00Z. A hora that is no date sorts as written."""
    try:
        when = datetime.datetime.fromisoformat(hora.replace('Z', '+00:00'))
    except ValueError:
        return hora
    if when.tzinfo is None:
        when = when.replace(tzinfo=datetime.timezone.utc)
    return when.astimezone(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.%f')

def valid(rows, name, skipped):
    """The rows with at least hora, agente, rama and estado; the others are counted in skipped[name]."""
    good = [row for row in rows if len(row) >= 4]
    if len(good) != len(rows):
        skipped[name] = len(rows) - len(good)
    return good

def merged_rows(paths):
    """(rows, skipped): every valid row of every file once, stable-sorted by hora."""
    seen, rows, skipped = set(), [], {}
    for path in paths:
        if not os.path.exists(path):
            raise OSError(f'{path}: no such file')
        for row in valid(read_rows(path), path, skipped):
            key = tuple(row)
            if key not in seen:
                seen.add(key)
                rows.append(row)
    rows.sort(key=lambda row: instant(row[0]))
    return rows, skipped

def report_skipped(skipped):
    for path, count in skipped.items():
        print(f'gwt-tablon: {path}: {count} rows with fewer than 4 columns left out', file=sys.stderr)

def cmd_fusionar(args):
    if len(args.tablon) < 2:
        print('fusionar: dos tablones o mas', file=sys.stderr)
        return 2
    if not args.salida:
        return merge_to(args, sys.stdout)
    # Locked from before the boards are read until the rename: --salida may name one of them, and an apuntar into
    # it waits, so the merge never writes back a board read before that row was appended.
    with board_lock(args.salida):
        return merge_to(args, None)

def merge_to(args, out):
    """Merge the boards; write the text to out, or to --salida as a whole new file renamed into place."""
    try:
        rows, skipped = merged_rows(args.tablon)
    except OSError as exc:
        print(f'gwt-tablon: {exc}', file=sys.stderr)
        return 2
    report_skipped(skipped)
    text = ''.join('\t'.join(row) + '\n' for row in rows)
    if out:
        out.write(text)
        return 0
    # a full new file first, then the rename: --salida may name one of the boards being merged
    fd, tmp = tempfile.mkstemp(prefix='.gwt-tablon-', suffix='.tmp', dir=os.path.dirname(os.path.abspath(args.salida)))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:  # skipcq: PTC-W6004
            fh.write(text)
            if os.path.exists(args.salida):  # a shared board keeps its group and mode, or it is not replaced
                keep = os.stat(args.salida)
                if os.fstat(fh.fileno()).st_gid != keep.st_gid:
                    os.fchown(fh.fileno(), -1, keep.st_gid)
                os.fchmod(fh.fileno(), stat.S_IMODE(keep.st_mode))
        os.replace(tmp, args.salida)
    except BaseException:
        os.unlink(tmp)
        raise
    print(f'{len(rows)} rows in {args.salida}', file=sys.stderr)
    return 0

def cmd_nuevas(args):
    if not args.base:
        print('nuevas: --base OTRO.tsv', file=sys.stderr)
        return 2
    skipped = {}
    have = {tuple(row) for row in valid(read_rows(args.base), args.base, skipped)}
    mine = valid(read_rows(board_path(args)), board_path(args), skipped)
    report_skipped(skipped)
    for row in mine:
        if tuple(row) not in have:
            print('\t'.join(row))
    return 0

def cmd_resumen(args):
    board = state_by_branch(read_rows(board_path(args)))
    counts = {estado: 0 for estado in ESTADOS}
    for row in board.values():
        counts[row[3]] = counts.get(row[3], 0) + 1
    print('\t'.join(f'{estado}: {counts[estado]}' for estado in ESTADOS))
    for rama in sorted(board):
        row = board[rama]
        if row[3] == 'ocupado':
            print(f'ocupado\t{rama}\t{row[1]}\t{row[0]}')
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-tablon', description=__doc__.splitlines()[0],
        epilog='For separate boards use nuevas to list additions and fusionar to merge copies. '
               'A missing board reads as empty.')
    parser.add_argument('cmd', nargs='?', help='leer, apuntar, resumen, fusionar o nuevas')
    parser.add_argument('tablon', nargs='*', help='the board TSV (default $GWT_TABLON or ./tablon.tsv); fusionar takes several')
    parser.add_argument('--rama')
    parser.add_argument('--abiertos', action='store_true', help='leer: only branches nobody holds (leido or libre)')
    parser.add_argument('--caduca-minutos', type=int, default=60, help='leer: a busy row older than this prints as ocupado?')
    parser.add_argument('--agente')
    parser.add_argument('--estado')
    parser.add_argument('--nota', default='')
    parser.add_argument('--salida', help='fusionar: write the merged board here (default: standard output)')
    parser.add_argument('--base', help='nuevas: the board to compare with')
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return 0
    commands = {'leer': cmd_leer, 'apuntar': cmd_apuntar, 'resumen': cmd_resumen, 'fusionar': cmd_fusionar,
                'nuevas': cmd_nuevas}
    run = commands.get(args.cmd.lower())
    if run is None:
        print('comando desconocido: leer, apuntar, resumen, fusionar o nuevas', file=sys.stderr)
        return 2
    try:
        return run(args)
    except (OSError, ValueError, OverflowError) as exc:
        print(f'gwt-tablon: {exc}', file=sys.stderr)
        return 2

if __name__ == '__main__':
    sys.exit(main())
