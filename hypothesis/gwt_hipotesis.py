#!/usr/bin/env python3
"""gwt-hipotesis: first-class hypotheses in the tree, offline, standard library only.

A hypothesis is a person who MIGHT be a relative: a reviewed change list tags it (default tag `Hipotesis`,
change it with --etiqueta), with a Research note saying the evidence and which act would confirm or refute it,
and leaves it unlinked. This tool lists them with their evidence, generates the change
list that loads them, and generates the change list that promotes one to a fact once its act is read.
Nothing here decides identity: a hypothesis stays a guess until an act confirms it, and a reviewer decides
whether to apply the change list.

  gwt-hipotesis listar --dump DUMP [--etiqueta Hipotesis] [--json]
  gwt-hipotesis cargar CANDIDATOS.tsv --ruling R [--etiqueta Hipotesis] > hipotesis.jsonl
  gwt-hipotesis promover --persona I0042 --acta REF --motivo "..." --ruling R [--etiqueta Hipotesis] > promocion.jsonl

listar reads a gwt-check dump and prints every tagged person: Gramps ID, name, years of their own birth, baptism
and death (a Witness or Godparent reference is someone else's event), evidence notes and the
act that would settle it (the note's "Acta que confirmaría:" line, the convention cargar writes). Flags:
SIN-NOTA (no evidence note: an ungrounded hypothesis) and ENLAZADA-COMO-PADRE (tagged but in a parent role:
against the convention, hypotheses are never parents). Exit 0 when it lists one, 1 when none, 2 on bad input.

cargar reads a TSV with header (columns first_name, surname, gender, evidencia, acta_que_confirma) and writes
the gwt-apply change list that loads each row as a hypothesis: add_person with the tag, then a Research note
on it with the evidence and the act that would settle it. Keys carry a digest of the row: two candidate files
with the same name never share a key, and running the same file again gives the same keys. Invented data only
in files meant for the repo.

promover writes the change list that turns one confirmed hypothesis into a fact: remove_tag (expect present,
so a person who lost the tag already is a conflict, never a silent pass) and a Research note "Confirmada por
<acta>: <motivo>" on the person. Linking as a child and raising citation confidence are separate operations, and the tool says so on stderr.
"""
import argparse, csv, gzip, hashlib, json, os, sys, zlib
from pathlib import Path

try:
    from gwt_folding import lower_trimmed as norm
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import lower_trimmed as norm

DEFAULT_TAG = 'Hipotesis'
ACTA_MARK = 'Acta que confirmaría:'

def objects_of(dump):
    objs = dump.get('objects', dump) if isinstance(dump, dict) else None
    if not isinstance(objs, dict):
        raise ValueError('expected a dump object')
    for cls, plural in (('Person', 'people'), ('Family', 'families'), ('Note', 'notes'), ('Tag', 'tags'),
                        ('Event', 'events')):
        if cls in objs and plural not in objs:
            objs[plural] = objs[cls]
    if not isinstance(objs.get('people'), list):
        raise ValueError('expected a people list')
    return objs

def handle_of(ref):
    return ref.get('ref') if isinstance(ref, dict) else ref

def note_string(note):
    text = note.get('text') or ''
    return text.get('string') if isinstance(text, dict) else text

def text_of(value):
    """A Gramps type or role as text: the API gives a string, some exports a {"string": ...} object."""
    return (value.get('string') or '') if isinstance(value, dict) else (value or '')

def own_role(ref):
    """True for the person's own event: role Primary or none. A Witness or Godparent reference is someone else's
    event. The role is a string or a {"string": ...} object, as Gramps exports give it."""
    role = ref.get('role')
    role = (role.get('string') or '') if isinstance(role, dict) else (role or '')
    return role in ('', 'Primary')

def years_of(person, events):
    years = []
    for r in person.get('event_ref_list') or []:
        if not own_role(r):
            continue
        e = events.get(r.get('ref')) or {}
        v = (e.get('date') or {}).get('dateval') or []
        if text_of(e.get('type')) in ('Birth', 'Baptism', 'Death') and len(v) > 2 and v[2]:
            years.append(v[2])
    return years

def hypotheses(objs, tag_name):
    tags = {t['handle']: t.get('name', '') for t in objs.get('tags', [])}
    notes = {n['handle']: note_string(n) for n in objs.get('notes', [])}
    events = {e['handle']: e for e in objs.get('events', [])}
    parents = set()
    for f in objs.get('families', []):
        for k in ('father_handle', 'mother_handle'):
            if f.get(k):
                parents.add(f[k])
    wanted = norm(tag_name)
    out = []
    for p in objs.get('people', []):
        mine = [tags.get(handle_of(r), '') for r in p.get('tag_list') or []]
        if wanted not in [norm(t) for t in mine]:
            continue
        texts = [notes.get(handle_of(r), '') for r in p.get('note_list') or []]
        texts = [t for t in texts if t and t.strip()]
        acta = ''
        for t in texts:
            for line in t.splitlines():
                if line.strip().startswith(ACTA_MARK):
                    acta = line.strip()[len(ACTA_MARK):].strip()
        name = p.get('primary_name') or {}
        surs = ' '.join(s.get('surname', '') for s in name.get('surname_list') or [])
        flags = []
        if not texts:
            flags.append('SIN-NOTA')
        if p.get('handle') in parents:
            flags.append('ENLAZADA-COMO-PADRE')
        out.append({'id': p.get('gramps_id', ''), 'nombre': f"{name.get('first_name', '')} {surs}".strip(),
                    'anos': sorted(years_of(p, events)), 'notas': texts, 'acta_que_confirma': acta,
                    'avisos': flags})
    return out

def cmd_listar(args):
    if not os.path.exists(args.dump):
        print(f'gwt-hipotesis: {args.dump}: no such file', file=sys.stderr)
        return 2
    try:
        opener = gzip.open if str(args.dump).endswith('.gz') else open
        with opener(args.dump, 'rt', encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
            found = hypotheses(objects_of(json.load(fh)), args.etiqueta)
    except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, AttributeError):
        print(f'gwt-hipotesis: {args.dump}: unreadable or malformed dump', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({'etiqueta': args.etiqueta, 'hipotesis': found}, ensure_ascii=False, indent=2))
    else:
        for h in found:
            anos = f" ({'-'.join(str(y) for y in h['anos'])})" if h['anos'] else ''
            avisos = f" [{' '.join(h['avisos'])}]" if h['avisos'] else ''
            print(f"{h['id']}\t{h['nombre']}{anos}{avisos}")
            for t in h['notas']:
                print(f"  nota: {' / '.join(t.splitlines())}")
            if h['acta_que_confirma']:
                print(f"  acta que confirma: {h['acta_que_confirma']}")
    return 0 if found else 1

def note_text(evidencia, acta):
    return f"HIPÓTESIS. Evidencia: {evidencia.strip()}\n{ACTA_MARK} {acta.strip()}"

def cmd_cargar(args):
    if not os.path.exists(args.candidatos):
        print(f'gwt-hipotesis: {args.candidatos}: no such file', file=sys.stderr)
        return 2
    try:
        with open(args.candidatos, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
            rows = list(csv.DictReader(fh, delimiter='\t', strict=True))
    except (OSError, UnicodeError, csv.Error):
        print(f'gwt-hipotesis: {args.candidatos}: unreadable TSV', file=sys.stderr)
        return 2
    if not rows:
        print(f'gwt-hipotesis: {args.candidatos}: header without rows', file=sys.stderr)
        return 2
    needed = ('first_name', 'surname', 'gender', 'evidencia', 'acta_que_confirma')
    missing = [c for c in needed if c not in rows[0]]
    if missing:
        print(f'gwt-hipotesis: {args.candidatos}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return 2
    ops = []
    for i, row in enumerate(rows, 1):
        if None in row or any(row[c] is None for c in needed):
            print(f'gwt-hipotesis: row {i}: wrong column count', file=sys.stderr)
            return 2
        row = {k: row[k].strip() for k in needed}
        if not (row['first_name'] or row['surname']) or row['gender'] not in ('', 'M', 'F', 'U'):
            print(f'gwt-hipotesis: row {i}: supply a name and use M, F, U or blank for gender', file=sys.stderr)
            return 2
        if not row['evidencia'] or not row['acta_que_confirma']:
            print(f'gwt-hipotesis: row {i}: missing evidence or confirming act', file=sys.stderr)
            return 2
        # The digest of the row keeps two candidate files with the same name apart, and a retried file the same.
        digest = hashlib.sha256('\t'.join(row[c] for c in needed).encode()).hexdigest()[:10]
        key = f'hipotesis-{i}-{norm(row["first_name"])}-{norm(row["surname"])}-{digest}'.replace(' ', '-')
        ops.append({'op': 'add_person', 'key': key, 'ruling': args.ruling, 'tag': args.etiqueta,
                    'first_name': row['first_name'], 'surname': row['surname'],
                    'gender': row['gender'] or 'U'})
        ops.append({'op': 'add_note', 'key': f'{key}-nota', 'ruling': args.ruling, 'type': 'Research',
                    'text': note_text(row['evidencia'], row['acta_que_confirma']),
                    'attach': [{'person': f'key:{key}'}]})
    for op in ops:
        print(json.dumps(op, ensure_ascii=False))
    return 0

def cmd_promover(args):
    ops = [{'op': 'remove_tag', 'key': f'promocion-{args.persona}-tag', 'ruling': args.ruling,
            'target': {'person': args.persona}, 'name': args.etiqueta, 'expect': 'present'},
           {'op': 'add_note', 'key': f'promocion-{args.persona}-nota', 'ruling': args.ruling,
            'type': 'Research', 'text': f'Confirmada por {args.acta.strip()}: {args.motivo.strip()}',
            'attach': [{'person': args.persona}]}]
    for op in ops:
        print(json.dumps(op, ensure_ascii=False))
    print('gwt-hipotesis: revise por separado el enlace como hijo y la confianza de las citas '
          'con gwt-apply (link_child / update_child_ref confirm_probable / update_citation).', file=sys.stderr)
    return 0

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-hipotesis', description=__doc__.splitlines()[0])
    p.add_argument('cmd', nargs='?', help='listar, cargar o promover')
    p.add_argument('candidatos', nargs='?', help='cargar: the candidates TSV')
    p.add_argument('--dump', help='listar: a gwt-check dump')
    p.add_argument('--etiqueta', default=DEFAULT_TAG, help=f'the hypothesis tag (default {DEFAULT_TAG})')
    p.add_argument('--persona', help='promover: the Gramps ID')
    p.add_argument('--acta', help='promover: the act that confirms it')
    p.add_argument('--motivo', help='promover: why the act confirms it')
    p.add_argument('--ruling', help='cargar/promover: the decision id every op carries')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    if args.cmd is None:
        p.print_help()
        return 0
    args.etiqueta = args.etiqueta.strip()  # cargar and promover must name the same tag gwt-apply strips
    if not args.etiqueta:
        print('gwt-hipotesis: --etiqueta cannot be blank', file=sys.stderr)
        return 2
    if args.cmd == 'listar':
        if not args.dump:
            print('gwt-hipotesis: listar needs --dump', file=sys.stderr)
            return 2
        return cmd_listar(args)
    if args.cmd == 'cargar':
        if not args.candidatos or not (args.ruling or '').strip():
            print('gwt-hipotesis: cargar needs CANDIDATOS.tsv and --ruling', file=sys.stderr)
            return 2
        return cmd_cargar(args)
    if args.cmd == 'promover':
        if not all(v and v.strip() for v in (args.persona, args.acta, args.motivo, args.ruling)):
            print('gwt-hipotesis: promover needs --persona, --acta, --motivo and --ruling', file=sys.stderr)
            return 2
        return cmd_promover(args)
    print('gwt-hipotesis: unknown command: listar, cargar o promover', file=sys.stderr)
    return 2

if __name__ == '__main__':
    sys.exit(main())
