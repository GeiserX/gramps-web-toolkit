#!/usr/bin/env python3
"""gwt-tablon: the shared branch board, one append-only TSV, offline, standard library only.

The agents do not share a disk, so the board is one append-only TSV in a shared folder (a Drive folder, or
handed round by main): nobody edits or deletes a row, everybody appends. Before starting, an agent reads the
board and does not touch a branch marked busy nor repeat what is already read. When it starts, it adds a row;
when it finishes, another row freeing the branch or marking the book read. No living people in the board.

  gwt-tablon leer [TABLON] [--rama X]
  gwt-tablon apuntar [TABLON] --agente A --rama R --estado ocupado|leido|libre [--nota N]

Rows are: hora (UTC, ISO) <tab> agente <tab> rama <tab> estado <tab> nota. The state of a branch is its last
row. The path defaults to $GWT_TABLON or ./tablon.tsv. Exit 0 on success, 2 on input it cannot use.
"""
import argparse, datetime, os, sys

ESTADOS = ('ocupado', 'leido', 'libre')
COLUMNS = ('hora', 'agente', 'rama', 'estado', 'nota')

def board_path(args):
    return args.tablon or os.environ.get('GWT_TABLON') or 'tablon.tsv'

def read_rows(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
        return [line.rstrip('\n').split('\t') for line in fh if line.strip()]

def clean(text):
    return (text or '').replace('\t', ' ').replace('\n', ' ').strip()

def state_by_branch(rows):
    board = {}
    for row in rows:
        if len(row) >= 4:
            board[row[2]] = row
    return board

def cmd_leer(args):
    board = state_by_branch(read_rows(board_path(args)))
    for rama in sorted(board):
        row = board[rama]
        if args.rama and rama != args.rama:
            continue
        nota = row[4] if len(row) > 4 else ''
        print(f'{rama}\t{row[3]}\t{row[1]}\t{row[0]}\t{nota}'.rstrip())
    return 0

def cmd_apuntar(args):
    if args.estado not in ESTADOS:
        print('estado: ocupado, leido o libre', file=sys.stderr)
        return 2
    if not clean(args.agente) or not clean(args.rama):
        print('agente y rama son obligatorios', file=sys.stderr)
        return 2
    hora = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    row = '\t'.join((hora, clean(args.agente), clean(args.rama), args.estado, clean(args.nota)))
    with open(board_path(args), 'a', encoding='utf-8') as fh:  # skipcq: PTC-W6004
        fh.write(row + '\n')
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(prog='gwt-tablon', description=__doc__.splitlines()[0])
    parser.add_argument('cmd', nargs='?', help='leer o apuntar')
    parser.add_argument('tablon', nargs='?', help='the board TSV (default $GWT_TABLON or ./tablon.tsv)')
    parser.add_argument('--rama')
    parser.add_argument('--agente')
    parser.add_argument('--estado')
    parser.add_argument('--nota', default='')
    args = parser.parse_args(argv)
    if args.cmd is None:
        parser.print_help()
        return 0
    commands = {'leer': cmd_leer, 'apuntar': cmd_apuntar}
    run = commands.get(args.cmd.lower())
    if run is None:
        print('comando desconocido: leer o apuntar', file=sys.stderr)
        return 2
    return run(args)

if __name__ == '__main__':
    sys.exit(main())
