#!/usr/bin/env python3
"""gwt-noise: which surname hits are probably noise, and which are worth a deep re-read.

  gwt-noise classify --rules R.json --in hits.tsv      hits.tsv has `surname` and `context` columns
  gwt-noise classify --rules R.json --surname Zorvolo --context "madrina Maria, de Villazul"
  gwt-noise mixed --rules R.json "Fouquet and Foucher in one finding"    names the tree must keep apart

The rules file is JSON: {"families": [{"name": "Zorvalo", "noise": ["Zorvolo", "Zorbolo"], "anchors": ["Balmora", "Villazul"]}],
"distinct": [["Fouquet", "Foucher"]]}. A hit whose surname is in a family's `noise` list is `noise` unless one of the
family's `anchors` stands in its context, and then it is `deep-read`. The family's own name is `keep`. Any other
surname is `unknown`. A reading the reader marked doubtful (`T_var`, `Zorvalo?`) is never noise: if it fits a family it is `deep-read`
near an anchor and `doubtful` elsewhere. Names are compared without case or accents, as whole words. A verdict is a lead for the
reader; the tool reads text it is given and nothing else.
"""
import argparse, csv, json, re, sys, unicodedata


def fold(text):
    s = unicodedata.normalize('NFKD', str(text or ''))
    return ' '.join(''.join(c for c in s if not unicodedata.combining(c)).lower().split())


def phrase_in(phrase, text_folded):
    """The folded phrase stands in the folded text as whole words: `Saint-Exemple` in "de Saint-Exemple", never
    `Anchorton` in "Anchortonville". Letters of any script count as word letters."""
    p = fold(phrase)
    if not p:
        return False
    return re.search(r'(?<!\w)' + re.escape(p) + r'(?!\w)', text_folded) is not None


def load_rules(path):
    try:
        with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a command line tool reads the file its user names
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f'{path}: {e}') from None
    if not isinstance(data, dict):
        raise ValueError(f'{path}: the rules are a JSON object')
    fams, distinct = data.get('families', []), data.get('distinct', [])
    if not isinstance(fams, list) or not isinstance(distinct, list):
        raise ValueError(f'{path}: families and distinct are lists')
    for fam in fams:
        if not isinstance(fam, dict) or not fam.get('name'):
            raise ValueError(f'{path}: every family needs a name')
        for k in ('noise', 'anchors'):
            if not isinstance(fam.get(k, []), list):
                raise ValueError(f'{path}: {fam["name"]}: {k} is a list')
    for grp in distinct:
        if not isinstance(grp, list) or len(grp) < 2:
            raise ValueError(f'{path}: each distinct group lists at least two names')
    return {'families': fams, 'distinct': distinct}


def doubtful(surname):
    """A reading the reader marked as uncertain: letters left as `_` or `*`, or a closing `?`.
    Returns (pattern or None, uncertain)."""
    raw = str(surname or '').strip()
    unsure = raw.endswith('?') or '_' in raw or '*' in raw
    text = fold(raw.rstrip('?').strip())
    if not unsure:
        return None, False
    return Wildcard(text), True


class Wildcard:
    """A reading with `_` (one letter) and `*` (any letters), matched in time linear in the stars, never by a
    backtracking regex: a reading with many stars cannot stall the run."""

    def __init__(self, text):
        self.text = text

    def fullmatch(self, s):
        p, i, j, star, mark = self.text, 0, 0, -1, 0
        while i < len(s):
            if j < len(p) and p[j] != '*' and (p[j] == '_' or p[j] == s[i]):
                i, j = i + 1, j + 1
            elif j < len(p) and p[j] == '*':
                star, mark, j = j, i, j + 1
            elif star >= 0:
                mark += 1
                i, j = mark, star + 1
            else:
                return False
        return all(c == '*' for c in p[j:])


def _doubtful_verdict(rules, pattern, ctx_f):
    fallback = None
    for fam in rules['families']:
        names = [fam['name']] + list(fam.get('noise', []))
        if any(pattern.fullmatch(fold(n)) for n in names):
            near = [a for a in fam.get('anchors', []) if phrase_in(a, ctx_f)]
            if near:
                return 'deep-read', f'a doubtful reading that fits {fam["name"]}, near {", ".join(near)}'
            fallback = fallback or ('doubtful', f'a doubtful reading that fits {fam["name"]}: read it again, do not drop it')
    return fallback


def classify(rules, surname, context=''):
    """(verdict, why): keep, noise, deep-read, doubtful or unknown. A reading marked doubtful (`T_var`,
    `Zorvalo?`) is never noise: it is `deep-read` near an anchor and `doubtful` elsewhere, when it fits a family.
    A family's own name is `keep` even when another family lists it as noise; the order of the rules never
    changes a verdict."""
    ctx_f = fold(context)
    pattern, unsure = doubtful(surname)
    if unsure:
        got = _doubtful_verdict(rules, pattern, ctx_f)
        return got or ('unknown', 'a doubtful reading that fits no family of the rules')
    s = fold(surname)
    for fam in rules['families']:
        if s == fold(fam['name']):
            return 'keep', f'the name of the {fam["name"]} family'
    noise = None
    for fam in rules['families']:
        if s in [fold(n) for n in fam.get('noise', [])]:
            found = [a for a in fam.get('anchors', []) if phrase_in(a, ctx_f)]
            if found:
                return 'deep-read', f'read as {surname}, near {", ".join(found)} ({fam["name"]})'
            noise = noise or ('noise', f'a known misreading of {fam["name"]}, no anchor in the context')
    return noise or ('unknown', 'in no family of the rules')


def mixed(rules, text):
    """Names of one `distinct` group that stand together in the text."""
    f = fold(text)
    out = []
    for grp in rules['distinct']:
        hit = [n for n in grp if phrase_in(n, f)]
        if len(hit) >= 2:
            out.append(hit)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-noise', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('classify')
    c.add_argument('--rules', required=True)
    c.add_argument('--in', dest='infile')
    c.add_argument('--surname')
    c.add_argument('--context', default='')
    m = sub.add_parser('mixed')
    m.add_argument('--rules', required=True)
    m.add_argument('text')
    a = ap.parse_args(argv)
    try:
        rules = load_rules(a.rules)
    except ValueError as e:
        print(f'gwt-noise: {e}', file=sys.stderr)
        return 2
    return _cmd_mixed(a, rules) if a.cmd == 'mixed' else _cmd_classify(a, rules)


def _cmd_mixed(a, rules):
    groups = mixed(rules, a.text)
    for g in groups:
        print('mixed: ' + ' and '.join(g) + ' are declared different')
    return 1 if groups else 0


def _hits(a):
    if a.surname:
        return [{'surname': a.surname, 'context': a.context}]
    with open(a.infile, encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f, delimiter='\t'))
    if not rows or 'surname' not in rows[0]:
        raise ValueError('the file needs a header with a `surname` column (and `context`)')
    for n, r in enumerate(rows, 2):
        if r.get('surname') is None:
            raise ValueError(f'row {n} has no surname cell')
    return rows


def _cmd_classify(a, rules):
    if bool(a.infile) == bool(a.surname):
        print('gwt-noise: give --in FILE or --surname NAME', file=sys.stderr)
        return 2
    try:
        rows = _hits(a)
    except (OSError, ValueError, csv.Error) as e:
        print(f'gwt-noise: {e}', file=sys.stderr)
        return 2
    for r in rows:
        verdict, why = classify(rules, r.get('surname', ''), r.get('context', ''))
        print('\t'.join(x.replace('\t', ' ').replace('\n', ' ') for x in (r.get('surname', ''), verdict, why)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
