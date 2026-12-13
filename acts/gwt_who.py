#!/usr/bin/env python3
"""gwt-who: one question to the tree, offline and read-only. "Is this person, as an act or a clue names them, already
there, is it a namesake, and what do the parents and grandparents say?"

  gwt-who --dump DUMP.json[.gz] --given "Elena" --surname Sample --year 1850 --place Villazul \\
          [--father "Juan Sample"] [--mother "Isabel Example"] [--grandparents "Hugo Sample; Ana Example"] [--json]
  gwt-acts who ...     (the same command)

The dump is a `gwt-check dump` file. It never writes to a tree and never fetches anything. It prints the date of the
dump and warns when it is more than 24 hours old, because an old dump says "new" about people added since. With
--json the stamp and that warning are in the "dump" key.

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
import argparse, datetime, json, os, re, sys, zlib

HERE = os.path.dirname(os.path.realpath(__file__))
for sibling in ('cross', 'kinship'):
    sys.path.insert(0, os.path.join(HERE, '..', sibling))
import gwt_cross as cross
import gwt_siblings as sib
from gwt_consulta import name_of
from gwt_acts import exact_years, tree_dates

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
        dates = tree_dates(objs)
        self.people = {p['id']: exact_years(p, dates) for p in cross.tree_people(objs)}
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

    def parent_pairs(self, pid):
        """Keep each parent family together when checking a declared pair."""
        for h in (self.person(pid) or {}).get('parent_family_list') or []:
            fam = self.tree.families.get(h) or {}
            out = []
            for role, key in (('padre', 'father_handle'), ('madre', 'mother_handle')):
                pid2 = self.tree.by_handle.get(fam.get(key) or '')
                if pid2:
                    out.append((role, pid2))
            if out:
                yield out

    def parents(self, pid):
        return [parent for pair in self.parent_pairs(pid) for parent in pair]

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
        checks = [self.check_pair(dict(pair), father, mother) for pair in self.parent_pairs(pid)]
        if not checks:
            return self.check_pair({}, father, mother)
        return min(checks, key=lambda check: ('ok', 'unknown', 'conflict').index(check[0]))

    def check_pair(self, have, father, mother):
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
    warning = None
    if age is None:
        warning = ('sello ilegible: el volcado no trae una fecha que se pueda leer, no se sabe si esta al dia; '
                   'crea uno nuevo con gwt-check dump')
    elif age > MAX_DUMP_HOURS:
        warning = (f'el volcado tiene {round(age)} h (mas de {MAX_DUMP_HOURS}): crea uno nuevo '
                   'con gwt-check dump; lo anadido despues no aparece')
    if warning:
        lines.append('AVISO: ' + warning)
    data['dump'] = {'stamp': stamp, 'warning': warning}  # --json keeps the freshness warning too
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
            hidden = w.living(pid)  # a possibly living person is never described, nor their parents
            if hidden:
                lines.append(f'{role} declarado "{text}" = {w.label(pid)}')
                continue
            gps = ', '.join(f'{r}: {w.label(g)}' for r, g in w.parents(pid)) or 'sin padres en el arbol'
            lines.append(f'{role} declarado "{text}" = {w.label(pid)}; sus padres: {gps}')
    data['verdict'] = best
    data['also_ya_consta'] = also
    return best, lines, data


def main(argv=None):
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
            with open(args.dump, 'rb') as fh:
                raw = fh.read()
            raw = gzip.decompress(raw) if raw[:2] == b'\x1f\x8b' else raw
            meta = json.loads(raw.decode('utf-8'))
        except (OSError, ValueError):
            meta = {}
        if not objs.get('events'):
            raise ValueError('the dump has no events (it is not a full gwt-check dump)')
        best, lines, data = run(Who(objs), args, meta)
    except (OSError, ValueError, LookupError, TypeError, AttributeError, EOFError, zlib.error) as e:
        print(f'gwt-who: cannot read the dump: {e}', file=sys.stderr)
        return 2
    print(json.dumps(data, ensure_ascii=True) if args.json else '\n'.join(lines))
    return 1 if best == 'NUEVO' else 0


if __name__ == '__main__':
    sys.exit(main())
