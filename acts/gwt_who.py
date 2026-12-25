#!/usr/bin/env python3
"""gwt-who: one question to the tree, offline and read-only. "Is this person, as an act or a clue names them, already
there, is it a namesake, and what do the parents and grandparents say?"

  gwt-who --dump DUMP.json[.gz] --given "Maria del Carmen" --surname Velmex --year 1859 --place Murcia \\
          [--father "Juan Velmex"] [--mother "Isabel Corbelan"] [--grandparents "Hugo Velmex; Ana Quenla"] [--json]
  gwt-acts who ...     (the same command)

The dump is a `gwt-check dump` file. It never writes to a tree and never fetches anything. It prints the date of the
dump and warns when it is more than 24 hours old, because an old dump says "new" about people added since.

Verdict of the best-scored candidate, then one block per candidate (name, years, parents, spouse and children with their
years, the grandparents):

  YA CONSTA           the full given name and the exact year agree, and no declared parent contradicts the tree
  POSIBLE DUPLICADO   a candidate agrees on the name but something is missing or weak
  HOMONIMO            the same name, but a declared parent differs from the tree's, or the years are more than 3 apart
  NUEVO               nobody in the tree agrees on the name

A surname also matches by sound and by common variants (Corbelan and Corvelan, Jorvel and Xorvel, Velmex, Belmex and Volmex),
marked "variante". A family of the tree whose parents match the declared ones is listed with its children, so a
child that is the same person under another year shows up. Possibly living people are never described: only
"ID (posiblemente vivo)".

Exit 0 when a candidate is found, 1 when the verdict is NUEVO, 2 on bad input. Standard library only.
"""
import argparse, datetime, json, os, re, sys

HERE = os.path.dirname(os.path.realpath(__file__))
for sibling in ('cross', 'kinship'):
    sys.path.insert(0, os.path.join(HERE, '..', sibling))
import gwt_cross as cross
import gwt_siblings as sib
from gwt_consulta import name_of

CANDIDATE, POSSIBLE, SAME = 5, 7, 10
YEAR_GAP = 3
MAX_DUMP_HOURS = 24
VOWELS = 'aeiou'
GIVEN_WHY = {'nombre', 'otro nombre', 'nombre~'}  # a surname and a year alone name nobody


def variant_key(text):
    """A loose spelling key: an initial X is a J, v is b, the vowels collapse and a final n or vowel drops, so
    Corbelan and Corvelan, Jorvel and Xorvel, Velmex, Belmex and Volmex share a key."""
    t = cross.norm(text)
    t = re.sub(r'^x', 'j', t)
    t = cross.phon(t)
    t = ''.join('a' if c in VOWELS else c for c in t)
    t = re.sub(r'[an]+$', '', t) if len(t) > 3 else t
    return t


def variant_of(surname, person):
    """The tree surname of the person that is the same name spelled another way, or None."""
    key = variant_key(surname)
    for s in person['surnames']:
        if key and key == variant_key(s):
            return s
    return None


def surname_hit(surname, person):
    """(points, label) of a surname against a person of the tree, or None."""
    hit = cross.surname_points(cross.norm(surname), person)
    if hit:
        return hit
    if variant_of(surname, person):
        return 2, 'apellido(variante)'
    return None


def score_person(row, person):
    """(score, why) of the row against one person; a surname known only as a variant counts 1 less."""
    s, why = cross.score(row, person)
    if s:
        return s, why
    sur = variant_of(row['surname'], person)
    if not sur:
        return 0, []
    s, why = cross.score(dict(row, surname=sur), person)
    return (s - 1, ['apellido(variante)'] + why[1:]) if s else (0, [])


class Who:
    def __init__(self, objs):
        self.tree = sib.Tree(objs)
        self.people = {p['id']: p for p in cross.tree_people(objs)}
        self.children_of = {}
        for fam in self.tree.families.values():
            for ref in fam.get('child_ref_list') or []:
                self.children_of.setdefault(fam['handle'], []).append(ref.get('ref'))

    def person(self, pid):
        return self.tree.people.get(pid)

    def living(self, pid):
        p = self.person(pid)
        return p is None or self.tree.living(p)

    def label(self, pid):
        if self.living(pid):
            return f'{pid} (posiblemente vivo)'
        years = self.years(pid)
        return f'{pid} {name_of(self.person(pid))}' + (f' ({years})' if years else '')

    def years(self, pid):
        info = self.people.get(pid) or {}
        b, d = info.get('births') or [], info.get('deaths') or []
        return '-'.join(x for x in (str(min(b)) if b else '', str(min(d)) if d else '') if x) if (b or d) else ''

    def parents(self, pid):
        """[(role, parent id)] father then mother, over every family the person is a child of."""
        out = []
        for h in (self.person(pid) or {}).get('parent_family_list') or []:
            fam = self.tree.families.get(h) or {}
            for role, key in (('padre', 'father_handle'), ('madre', 'mother_handle')):
                pid2 = self.tree.by_handle.get(fam.get(key) or '')
                if pid2:
                    out.append((role, pid2))
        return out

    def spouses_children(self, pid):
        spouses, kids = [], []
        for fam in self.tree.spouse_families(self.person(pid) or {}):
            for key in ('father_handle', 'mother_handle'):
                other = self.tree.by_handle.get(fam.get(key) or '')
                if other and other != pid:
                    spouses.append(other)
            kids += [self.tree.by_handle.get(r) for r in self.children_of.get(fam['handle'], []) if self.tree.by_handle.get(r)]
        return spouses, kids

    def match_name(self, text, pid):
        """True when 'Given Surname...' written as a parent matches the person: the first word is any of the person's given names (Maria or Jose left out, or in another order) and a surname agrees."""
        words = cross.norm(text).split()
        info = self.people.get(pid)
        if not words or not info:
            return False
        given = words[0]
        rest = ' '.join(words[1:])
        ok_given = any(given == g or cross.close(given, g) for g in info['given'].split())
        return bool(ok_given and (not rest or surname_hit(rest, info)))

    def find_named(self, text):
        return [pid for pid in self.people if self.match_name(text, pid)]

    def families_with(self, father, mother):
        """Family handles whose parents match the declared ones (a missing declared parent matches anything)."""
        out = []
        for fam in self.tree.families.values():
            f = self.tree.by_handle.get(fam.get('father_handle') or '')
            m = self.tree.by_handle.get(fam.get('mother_handle') or '')
            if (father and not (f and self.match_name(father, f))) or (mother and not (m and self.match_name(mother, m))):
                continue
            if father or mother:
                out.append(fam)
        return out

    def parent_check(self, pid, father, mother):
        """('ok'|'conflict'|'unknown', notes): the declared parents against the ones the tree has for the candidate."""
        have = dict(self.parents(pid))
        notes, state = [], 'unknown'
        for role, text in (('padre', father), ('madre', mother)):
            if not text:
                continue
            tree_pid = have.get(role)
            if not tree_pid:
                notes.append(f'{role} del acta: el arbol no tiene {role} para este candidato')
            elif self.match_name(text, tree_pid):
                notes.append(f'{role} del acta: coincide con {self.label(tree_pid)}')
                state = 'ok' if state != 'conflict' else state
            else:
                notes.append(f'{role} del acta: el acta dice "{text}", el arbol dice {self.label(tree_pid)}')
                state = 'conflict'
        return state, notes

    def grandparents(self, pid):
        out = []
        for role, par in self.parents(pid):
            for role2, gp in self.parents(par):
                out.append((f'{role2} de {role}', gp))
        return out


def parse_row(a):
    year = a.year
    return {'surname': cross.norm(a.surname), 'given': cross.norm(a.given), 'place': cross.norm(a.place), 'year': year}


def dump_age(dump_meta):
    """(dump stamp, age in hours) from the dump's own stamp; (None, None) when it has none or it cannot be read."""
    stamp = (dump_meta or {}).get('taken') or (dump_meta or {}).get('dumped_at')
    try:
        when = datetime.datetime.strptime(str(stamp), '%Y-%m-%dT%H:%M:%S%z')
    except ValueError:
        return None, None
    return stamp, (datetime.datetime.now(when.tzinfo) - when).total_seconds() / 3600


def candidates(w, row):
    out = []
    for pid, info in w.people.items():
        s, why = score_person(row, info)
        if s >= CANDIDATE and (not row['given'] or GIVEN_WHY & set(why)):
            out.append((s, pid, why))
    return sorted(out, key=lambda x: (-x[0], x[1]))


def judge(w, s, pid, why, row, father, mother):
    """(verdict, reasons) of one candidate."""
    state, notes = w.parent_check(pid, father, mother)
    gap = [abs(row['year'] - y) for y in (w.people[pid]['births'] or []) if row['year']]
    far = bool(gap) and min(gap) > YEAR_GAP
    reasons = list(notes)
    if state == 'conflict':
        return 'HOMONIMO', reasons + ['los padres del acta no son los del arbol']
    if far:
        return 'HOMONIMO', reasons + [f'el ano del acta ({row["year"]}) esta a {min(gap)} anos del del arbol']
    if s >= SAME and 'nombre completo' in why and 'ano exacto' in why:
        return 'YA CONSTA', reasons
    return 'POSIBLE DUPLICADO', reasons + ['falta el nombre completo o el ano exacto para decir que es la misma persona']


def run(w, args, meta):
    row = parse_row(args)
    cands = candidates(w, row)
    lines, data = [], {'candidates': [], 'families': []}
    stamp, age = dump_age(meta)
    lines.append(f'volcado: {stamp or "sello ilegible"}')
    if age is None:
        lines.append('AVISO: sello ilegible: el volcado no trae una fecha que se pueda leer, no se sabe si esta al dia; '
                     'pide uno nuevo a Servidor con gwt-check dump')
    elif age > MAX_DUMP_HOURS:
        lines.append(f'AVISO: el volcado tiene {round(age)} h (mas de {MAX_DUMP_HOURS}): pide uno nuevo a Servidor '
                     'con gwt-check dump; lo anadido despues no aparece')
    verdicts = []
    for s, pid, why in cands:
        verdict, reasons = judge(w, s, pid, why, row, args.father, args.mother)
        verdicts.append(verdict)
        block = [f'{verdict}\t{w.label(pid)}\tscore {s} ({"+".join(why)})']
        if w.living(pid):
            lines += block
            data['candidates'].append({'id': pid, 'verdict': verdict, 'score': s})
            continue
        block += ['\t' + r for r in reasons]
        for role, par in w.parents(pid):
            block.append(f'\t{role} en el arbol: {w.label(par)}')
        spouses, kids = w.spouses_children(pid)
        block += [f'\tpareja: {w.label(x)}' for x in spouses] + [f'\thijo/a: {w.label(x)}' for x in kids]
        gps = w.grandparents(pid)
        block += [f'\tabuelo/a ({role}): {w.label(gp)}' for role, gp in gps]
        for text in args.grandparents:
            hit = [gp for _, gp in gps if w.match_name(text, gp)]
            block.append(f'\tabuelo declarado "{text}": ' + (f'coincide con {w.label(hit[0])}' if hit else 'no coincide con ningun abuelo del arbol'))
        lines += block
        data['candidates'].append({'id': pid, 'verdict': verdict, 'score': s, 'why': why, 'reasons': reasons})
    best = verdicts[0] if verdicts else 'NUEVO'  # the verdict of the best-scored candidate
    others = [c[1] for c, v in zip(cands, verdicts) if v == 'YA CONSTA']
    also = others if best != 'YA CONSTA' else []
    shown = best + (f' (hay otro candidato YA CONSTA: {", ".join(also)})' if also else '')
    lines.insert(1, f'VEREDICTO: {shown}' + ('' if cands else ' (nadie con ese apellido y nombre)'))
    for fam in w.families_with(args.father, args.mother):
        kids = [w.tree.by_handle.get(r) for r in w.children_of.get(fam['handle'], [])]
        kids = [k for k in kids if k]
        dad = w.tree.by_handle.get(fam.get('father_handle') or '')
        mom = w.tree.by_handle.get(fam.get('mother_handle') or '')
        lines.append('FAMILIA CON ESOS PADRES: ' + ' y '.join(w.label(x) for x in (dad, mom) if x)
                     + ('; hijos: ' + ', '.join(w.label(k) for k in kids) if kids else '; sin hijos en el arbol'))
        data['families'].append({'father': dad, 'mother': mom, 'children': kids})
    for role, text in (('padre', args.father), ('madre', args.mother)):
        if not text:
            continue
        found = w.find_named(text)
        if not found:
            lines.append(f'{role} declarado "{text}": no esta en el arbol')
        for pid in found[:5]:
            gps = ', '.join(f'{r}: {w.label(g)}' for r, g in w.parents(pid)) or 'sin padres en el arbol'
            lines.append(f'{role} declarado "{text}" = {w.label(pid)}; sus padres: {gps}')
    data['verdict'] = best
    data['also_ya_consta'] = also
    return best, lines, data


DISCRIMINANT_FIELDS = ('father', 'mother', 'spouse', 'father-occupation', 'mother-occupation',
                       'father-origin', 'mother-origin', 'birth-place')
OPAQUE_CHECK_KEY = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}')


def _check_key(value):
    if not isinstance(value, str) or not OPAQUE_CHECK_KEY.fullmatch(value):
        raise ValueError('expected opaque identifier')
    return value


def discriminant(raw):
    """Choose the least image work among verified, comparable single-field checks; never choose a person."""
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ValueError('expected discriminant schema_version 1')
    people, checks, known = (raw.get(key) for key in ('candidates', 'checks', 'known_fields'))
    if (not isinstance(people, list) or not 2 <= len(people) <= 32 or not isinstance(checks, list) or len(checks) > 256
            or not isinstance(known, list) or any(field not in DISCRIMINANT_FIELDS for field in known)):
        raise ValueError('expected competing candidates, checks and known fields')
    by_candidate = {}
    for person in people:
        if not isinstance(person, dict):
            raise ValueError('expected candidate object')
        key = _check_key(person.get('candidate_id'))
        facts = person.get('facts')
        if key in by_candidate or not isinstance(facts, dict):
            raise ValueError('duplicate candidate or missing facts')
        row = {}
        for field, claim in facts.items():
            if field not in DISCRIMINANT_FIELDS or not isinstance(claim, dict) or type(claim.get('verified')) is not bool:
                raise ValueError('invalid fact field or verification flag')
            value = _check_key(claim.get('value_id'))
            if claim['verified']:
                row[field] = value
        by_candidate[key] = row
    options, seen = [], {}
    for check in checks:
        if not isinstance(check, dict):
            raise ValueError('expected a check object')
        field, images = check.get('field'), check.get('images')
        key = _check_key(check.get('source_key'))
        verified, comparable = check.get('locator_verified'), check.get('comparable')
        if (field not in DISCRIMINANT_FIELDS or type(images) is not int or not 1 <= images <= 10000
                or type(verified) is not bool or type(comparable) is not bool):
            raise ValueError('invalid check field, image count or attestation')
        measurement = (images, verified, comparable)
        if (field, key) in seen:
            if seen[(field, key)] != measurement:
                raise ValueError('conflicting descriptions of the same check')
            continue
        seen[(field, key)] = measurement
        if field in known or not verified or not comparable:
            continue
        values = {row.get(field) for row in by_candidate.values()}
        if None not in values and len(values) == len(people):
            options.append((images, field, key))
    best = min((n for n, _, _ in options), default=None)
    return dict(schema_version=1, status='check-field' if options else 'no-single-verified-check',
                candidate_count=len(people), checks=[dict(field=field, source_key=key, images=n)
                for n, field, key in sorted(options) if n == best], scope='next checks only; no identity verdict')


def _discriminant_json(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate key in discriminant JSON')
        obj[key] = value
    return obj


def _discriminant_main(argv):
    p = argparse.ArgumentParser(prog='gwt-who discriminant', description='Find the next useful field to check among rival candidates.')
    p.add_argument('manifest', metavar='JSON')
    args = p.parse_args(argv)
    try:
        with open(args.manifest, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            result = discriminant(json.load(fh, object_pairs_hook=_discriminant_json))
    except (OSError, ValueError) as exc:
        print(f'gwt-who discriminant: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ['discriminant']:
        return _discriminant_main(argv[1:])
    ap = argparse.ArgumentParser(prog='gwt-who', description=__doc__.split('\n')[0])
    ap.add_argument('--dump', required=True, help='a gwt-check dump (JSON, gzipped or not)')
    ap.add_argument('--given', required=True)
    ap.add_argument('--surname', required=True)
    ap.add_argument('--year', type=int, default=None)
    ap.add_argument('--place', default='')
    ap.add_argument('--father', default='')
    ap.add_argument('--mother', default='')
    ap.add_argument('--grandparents', default='', help='declared grandparents, separated by ;')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    args.grandparents = [g.strip() for g in args.grandparents.split(';') if g.strip()]
    try:
        objs = sib.load_dump(args.dump)
        meta = {}
        try:
            import gzip
            raw = open(args.dump, 'rb').read()
            raw = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
            meta = json.loads(raw.decode('utf-8'))
        except (OSError, ValueError):
            meta = {}
        if not objs.get('events'):
            raise ValueError('the dump has no events (it is not a full gwt-check dump)')
        best, lines, data = run(Who(objs), args, meta)
    except (OSError, ValueError, KeyError) as e:
        print(f'gwt-who: cannot read the dump: {e}', file=sys.stderr)
        return 2
    print(json.dumps(data, ensure_ascii=True) if args.json else '\n'.join(lines))
    return 1 if best == 'NUEVO' else 0


if __name__ == '__main__':
    sys.exit(main())
