import copy, io, json, os, re, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_report as R

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, 'fixtures')
CLI = os.path.join(HERE, 'gwt-report')
KIN = os.path.join(FIX, 'kin-tree.json')
OLD, NEW = os.path.join(FIX, 'digest-old.json'), os.path.join(FIX, 'digest-new.json')

# (A, B, English, Spanish, French): what B is to A. Line A is sons, line B daughters (see fixtures/make_fixtures.py)
NAMES = [
    ('A1', 'B1', 'sister', 'hermana', 'sœur'),
    ('A2', 'B2', 'first cousin', 'prima hermana', 'cousine germaine'),
    ('A3', 'B3', 'second cousin', 'prima segunda', 'cousine issue de germain'),
    ('A4', 'B4', 'third cousin', 'prima tercera', "cousine issue d'issue de germain"),
    ('A2', 'B3', 'first cousin once removed', 'sobrina segunda', 'cousine germaine, une génération au-dessous'),
    ('B3', 'A2', 'first cousin once removed', 'tío segundo', 'cousin germain, une génération au-dessus'),
    ('A2', 'B4', 'first cousin twice removed', 'sobrina nieta segunda', 'cousine germaine, deux générations au-dessous'),
    ('B4', 'A2', 'first cousin twice removed', 'tío abuelo segundo', 'cousin germain, deux générations au-dessus'),
    ('A3', 'B4', 'second cousin once removed', 'sobrina tercera', 'cousine issue de germain, une génération au-dessous'),
    ('B5', 'A3', 'second cousin twice removed', 'tío abuelo tercero', 'cousin issu de germain, deux générations au-dessus'),
    ('A4', 'B5', 'third cousin once removed', 'sobrina cuarta',
     "cousine issue d'issue de germain, une génération au-dessous"),
    ('A4', 'B6', 'third cousin twice removed', 'sobrina nieta cuarta',
     "cousine issue d'issue de germain, deux générations au-dessous"),
    ('A1', 'B2', 'niece', 'sobrina', 'nièce'),
    ('B2', 'A1', 'uncle', 'tío', 'oncle'),
    ('A1', 'B3', 'great-niece', 'sobrina nieta', 'petite-nièce'),
    ('B3', 'A1', 'great-uncle', 'tío abuelo', 'grand-oncle'),
    ('B4', 'A1', 'great-great-uncle', 'tío bisabuelo', 'arrière-grand-oncle'),
    ('A1', 'H1', 'half-sister', 'media hermana', 'demi-sœur'),
    ('A2', 'H2', 'half first cousin', 'medio primo hermano', 'demi-cousin germain'),
    ('A3', 'H1', 'half great-aunt', 'media tía abuela', 'demi-grand-tante'),
    ('A2', 'I1', 'grandfather', 'abuelo', 'grand-père'),
    ('B3', 'I1', 'great-grandfather', 'bisabuelo', 'arrière-grand-père'),
    ('B4', 'I2', 'great-great-grandmother', 'tatarabuela', 'arrière-arrière-grand-mère'),
    ('B6', 'I1', '4x great-grandfather', 'antepasado en 6 generaciones', 'ancêtre à la 6e génération'),
    ('I1', 'B6', '4x great-granddaughter', 'descendiente en 6 generaciones', 'descendante à la 6e génération'),
    ('I1', 'A2', 'grandson', 'nieto', 'petit-fils'),
    ('A2', 'A2', 'same person', 'la misma persona', 'la même personne'),
]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = R.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def unlink(T, child, family):
    """Take a child out of a family in memory, both sides."""
    f = T['people'][child]
    f['parent_family_list'] = [h for h in f['parent_family_list'] if h != family]
    fam = T['families'][family]
    fam['child_ref_list'] = [c for c in fam['child_ref_list'] if c['ref'] != child]


def tree(**families):
    """An invented tree in memory from family=(father, mother, child, ...); None is a parent not recorded."""
    T = {t: {} for t in ('people', 'families', 'tags', 'notes', 'citations')}
    for fh, (father, mother, *children) in families.items():
        for p in filter(None, (father, mother, *children)):
            T['people'].setdefault(p, {'handle': p, 'gramps_id': p, 'parent_family_list': []})
        for c in children:
            T['people'][c]['parent_family_list'].append(fh)
        T['families'][fh] = {'handle': fh, 'father_handle': father, 'mother_handle': mother,
                             'child_ref_list': [{'ref': c} for c in children]}
    return T


def big_pedigree(path, gens=11, drop=()):
    """An invented full pedigree with no implex: P1 and every ancestor up to `gens` generations (Ahnentafel ids
    P2, P3, ...), plus Cf, a son of a brother of P1's father, and Cm, a son of a sister of P1's mother. Ids in
    `drop` are left out. Written as a gwt-apply snapshot."""
    people, families = {}, []

    def add(gid, gender):
        people[gid] = {'handle': 'h' + gid, 'gramps_id': gid, 'gender': gender,
                       'primary_name': {'first_name': gid, 'surname_list': []}, 'parent_family_list': []}

    def fam(gid, father, mother, children):
        families.append({'handle': 'h' + gid, 'gramps_id': gid, 'father_handle': 'h' + father,
                         'mother_handle': 'h' + mother,
                         'child_ref_list': [{'ref': 'h' + c, 'frel': 'Birth', 'mrel': 'Birth'} for c in children]})
        for c in children:
            people[c]['parent_family_list'].append('h' + gid)
    for n in range(1, 2 ** (gens + 1)):
        add(f'P{n}', n % 2 if n > 1 else 1)
    for gid, g in (('UF', 1), ('Cf', 1), ('WF', 0), ('UM', 0), ('Cm', 1), ('HM', 1)):
        add(gid, g)
    for n in range(1, 2 ** gens):
        kids = [f'P{n}'] + (['UF'] if n == 2 else ['UM'] if n == 3 else [])
        fam(f'F{n}', f'P{2 * n}', f'P{2 * n + 1}', kids)
    fam('FUF', 'UF', 'WF', ['Cf'])
    fam('FUM', 'HM', 'UM', ['Cm'])
    people = [p for gid, p in people.items() if gid not in drop]
    keep = {p['handle'] for p in people}
    for f in families:
        f['child_ref_list'] = [c for c in f['child_ref_list'] if c['ref'] in keep]
    snap = {'format': 'gwt-apply-snapshot/1', 'tree': 'example', 'taken': '2026-01-01T00:00:00+00:00',
            'objects': {'Person': people, 'Family': families}}
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(snap, fh)
    return path


class KinTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.T = R.load(KIN)

    def kin(self, a, b, T=None):
        T = T or self.T
        return R.kin(T, R.person_handle(T, a), R.person_handle(T, b))

    def test_names_in_three_languages(self):
        for a, b, en, es, fr in NAMES:
            rels = self.kin(a, b)['relationships']
            self.assertTrue(rels, (a, b))
            self.assertEqual(rels[0]['name'], {'en': en, 'es': es, 'fr': fr}, (a, b))

    def test_second_cousins_share_a_couple_with_ahnentafel_numbers(self):
        r = self.kin('A3', 'B3')['relationships']
        self.assertEqual(len(r), 1)
        self.assertEqual(list(r[0]['ancestors']), [('hI1', 8, 14), ('hI2', 9, 15)])
        self.assertEqual(r[0]['generations'], [3, 3])
        self.assertFalse(r[0]['half'])
        # a direct line is one relationship, never one more per ancestor above the nearer person
        self.assertEqual(len(self.kin('A4', 'A2')['relationships']), 1)
        self.assertEqual(len(self.kin('B3', 'I1')['relationships']), 1)

    def test_link_marks_are_counted_per_path(self):
        r = self.kin('A3', 'B3')['relationships'][0]
        # A3 tagged Hipótesis (weak), A2's link [probable], B2's link cited at confidence 3, three plain
        self.assertEqual(r['links'], {'confirmed': 1, 'probable': 1, 'weak': 1, 'unmarked': 3})

    def test_removing_one_parent_link_leaves_no_blood_path(self):
        self.assertEqual(self.kin('A3', 'B3')['relationships'][0]['name']['en'], 'second cousin')
        T = copy.deepcopy(self.T)
        unlink(T, 'hA2', 'hFA1')
        self.assertEqual(self.kin('A3', 'B3', T)['relationships'], [])
        self.assertIn('second cousin', run('kin', KIN, 'A3', 'B3')[1])

    def test_in_laws_and_stepchildren_are_not_blood(self):
        for a, b in (('A2', 'HB3'), ('B1', 'HB2'), ('A1', 'S1'), ('A1', 'WA2'), ('A1', 'WA3')):
            self.assertEqual(self.kin(a, b)['relationships'], [], (a, b))
        code, out, _ = run('kin', KIN, 'A2', 'HB3')
        self.assertEqual(code, 0)
        self.assertIn('no blood path', out)

    def test_adoption_is_followed_and_flagged(self):
        r = self.kin('A1', 'K1')['relationships'][0]
        self.assertEqual(r['name']['en'], 'son')
        self.assertTrue(r['adopted'])
        self.assertFalse(self.kin('A1', 'A2')['relationships'][0]['adopted'])
        self.assertIn('through an adoption', run('kin', KIN, 'A1', 'K1')[1])

    def test_one_recorded_parent_is_not_half(self):
        T = copy.deepcopy(self.T)
        T['people']['hK1']['parent_family_list'].append('hFC')  # a second child of a family with a father only
        T['families']['hFC']['child_ref_list'].append({'ref': 'hK1', 'frel': 'Birth', 'mrel': 'Birth'})
        r = self.kin('C2', 'K1', T)['relationships']
        self.assertEqual(r[0]['name']['en'], 'brother')
        self.assertFalse(r[0]['half'])
        # Adam's child in a family with no mother recorded, against A1 of Adam and Eve: two families, so half
        T['people']['hN9'] = dict(T['people']['hK1'], handle='hN9', gramps_id='N9', parent_family_list=['hFN'])
        T['families']['hFN'] = {'handle': 'hFN', 'gramps_id': 'FN', 'father_handle': 'hI1', 'mother_handle': None,
                                'child_ref_list': [{'ref': 'hN9', 'frel': 'Birth', 'mrel': 'Birth'}]}
        self.assertEqual(self.kin('hN9', 'A1', T)['relationships'][0]['name']['en'], 'half-brother')

    def test_implex_couple_with_ahnentafel_numbers(self):
        rep = self.kin('X1', 'A1')
        self.assertEqual(rep['implex']['a'], [{'people': ['hI1', 'hI2'], 'numbers': [[8, 9], [14, 15]]}])
        self.assertEqual(rep['implex']['b'], [])
        # X1's parents are first cousins, so A1 is X1's great-uncle once, through C1, and also through B1
        self.assertEqual(self.kin('A3', 'B3')['implex'], {'a': [], 'b': []})
        out = run('kin', KIN, 'X1', 'A1')[1]
        self.assertIn('8-9, 14-15', out)
        T = copy.deepcopy(self.T)  # Adam's parents are then reached twice too, but only the lowest couple is listed
        T['people']['hI3']['parent_family_list'] = []
        T['people']['hI1']['parent_family_list'].append('hF2')
        T['families']['hF2']['child_ref_list'].append({'ref': 'hI1', 'frel': 'Birth', 'mrel': 'Birth'})
        T['families']['hF2']['father_handle'] = 'hHV'
        self.assertEqual(self.kin('X1', 'A1', T)['implex']['a'],
                         [{'people': ['hI1', 'hI2'], 'numbers': [[8, 9], [14, 15]]}])

    def test_implex_gives_one_relationship_per_line_of_descent(self):
        rels = self.kin('A1', 'X1')['relationships']
        self.assertEqual(sorted(r['name']['en'] for r in rels), ['great-niece', 'great-niece'])
        self.assertEqual(sorted(tuple(r['path_b'][:2]) for r in rels), [('hX1', 'hC2'), ('hX1', 'hE2')])

    def test_double_cousins_have_both_relationships(self):
        # DA's line to Gil and Gwen runs through Pete, a nearer common ancestor; DB's does not, so it counts
        rels = self.kin('DA', 'DB')['relationships']
        self.assertEqual([r['name'] for r in rels], [
            {'en': 'first cousin', 'es': 'prima hermana', 'fr': 'cousine germaine'},
            {'en': 'second cousin', 'es': 'prima segunda', 'fr': 'cousine issue de germain'}])
        self.assertEqual(list(rels[1]['ancestors']), [('hG1', 8, 14), ('hG2', 9, 15)])
        self.assertFalse(any(r['half'] for r in rels))

    def test_own_ancestor_loop_ends(self):
        T = copy.deepcopy(self.T)
        T['people']['hI3']['parent_family_list'].append('hF3')  # Lilith recorded as her own grandchild: bad data
        T['families']['hF3']['child_ref_list'].append({'ref': 'hI3', 'frel': 'Birth', 'mrel': 'Birth'})
        rels = self.kin('A2', 'H2', T)['relationships']
        self.assertEqual([r['name']['en'] for r in rels], ['half first cousin'])

    def test_weak_tag_option(self):
        out = run('kin', KIN, 'A3', 'B3', '--json', '--weak-tag', 'nothing-like-it')[1]
        self.assertEqual(json.loads(out)['relationships'][0]['links']['weak'], 0)

    def test_spanish_and_french_weak_words_are_defaults(self):
        for name in ('r1-débil', 'Lien faible'):
            T = copy.deepcopy(self.T)
            T['tags']['htag1']['name'] = name
            self.assertEqual(self.kin('A3', 'B3', T)['relationships'][0]['links']['weak'], 1, name)

    def test_paths_stop_at_30_generations(self):
        T = {'people': {}, 'families': {}}
        for n in range(32):  # L0 is the child of L1, ... L31
            T['people'][f'hL{n}'] = {'handle': f'hL{n}', 'gramps_id': f'L{n}',
                                     'parent_family_list': [f'hFL{n}'] if n < 31 else []}
            if n < 31:
                T['families'][f'hFL{n}'] = {'handle': f'hFL{n}', 'father_handle': f'hL{n + 1}',
                                            'child_ref_list': [{'ref': f'hL{n}'}]}
        paths, _ = R.ancestor_paths(T, 'hL0')
        self.assertIn('hL30', paths)
        self.assertNotIn('hL31', paths)

    def test_json_and_lang(self):
        data = json.loads(run('kin', KIN, 'A3', 'B4', '--json')[1])
        self.assertEqual(data['relationships'][0]['name']['es'], 'sobrina tercera')
        self.assertEqual(data['relationships'][0]['ancestors'][0]['id'], 'I1')
        self.assertEqual(data['relationships'][0]['path_b'], ['B4', 'B3', 'B2', 'B1', 'I1'])
        self.assertIn('cousine issue de germain', run('kin', KIN, 'A3', 'B4', '--lang', 'fr')[1])

    def test_unknown_person_and_bad_file_exit_2(self):
        self.assertEqual(run('kin', KIN, 'A3', 'Z9')[0], 2)
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as fh:
            fh.write('{"objects": {"people": []}}')
        try:
            code, _, err = run('kin', fh.name, 'A1', 'B1')
        finally:
            os.unlink(fh.name)
        self.assertEqual(code, 2)
        self.assertIn('no families list', err)

    def test_a_big_pedigree_keeps_both_sides(self):
        # 11 full generations hold more than 2,000 ancestor paths: the cut drops the most distant, never one side
        with tempfile.TemporaryDirectory() as td:
            T = R.load(big_pedigree(os.path.join(td, 'ped.json')))
        for cousin in ('Cf', 'Cm'):
            rep = self.kin('P1', cousin, T)
            self.assertEqual([r['name']['en'] for r in rep['relationships']], ['first cousin'], cousin)
            self.assertTrue(rep['truncated'])

    def test_every_ancestor_past_the_cap_keeps_one_path(self):
        with tempfile.TemporaryDirectory() as td:
            T = R.load(big_pedigree(os.path.join(td, 'ped.json'), gens=5))
        full, cut = R.ancestor_paths(T, 'hP1')
        self.assertEqual((len(full), cut), (63, False))
        capped, cut = R.ancestor_paths(T, 'hP1', max_paths=4)
        self.assertEqual((capped, cut), (full, True))
        self.assertFalse(R.ancestor_paths(T, 'hP1', max_paths=62)[1])  # exactly as many paths as the cap: none past it

    def test_the_cap_drops_only_more_paths_to_an_ancestor_already_reached(self):
        # C's parents M and N are half-siblings through G, whose father is GF: two paths each to G and GF
        T = tree(FC=('M', 'N', 'C'), FM=('G', 'W1', 'M'), FN=('G', 'W2', 'N'), FG=('GF', 'GM', 'G'))
        full, cut = R.ancestor_paths(T, 'C')
        self.assertEqual((len(full['G']), len(full['GF']), cut), (2, 2, False))
        capped, cut = R.ancestor_paths(T, 'C', max_paths=4)
        self.assertEqual({p: len(v) for p, v in capped.items()}, dict.fromkeys(full, 1))
        self.assertTrue(cut)

    def test_a_dropped_path_alone_sets_truncated(self):
        T = tree(FC=('M', 'N', 'C'), FM=('G', 'W1', 'M'), FN=('G', None, 'N'))  # the second path to G is the last step
        self.assertEqual(R.ancestor_paths(T, 'C', max_paths=5)[1], False)
        capped, cut = R.ancestor_paths(T, 'C', max_paths=4)
        self.assertEqual((len(capped['G']), cut), (1, True))

    def test_a_loop_past_the_cap_ends(self):
        T = tree(F1=('P', 'Q', 'C'), F2=('C', 'R', 'P'))  # C is recorded as the father of their own father
        capped, cut = R.ancestor_paths(T, 'C', max_paths=1)
        self.assertEqual(({p: len(v) for p, v in capped.items()}, cut), (dict.fromkeys('CPQR', 1), True))

    def test_a_deep_relation_is_found_past_the_cap(self):
        # the shared couple is 11 generations up, past the 2,000 paths of a full pedigree
        with tempfile.TemporaryDirectory() as td:
            T = R.load(big_pedigree(os.path.join(td, 'ped.json')))
        T['people']['hZ'] = {'handle': 'hZ', 'gramps_id': 'Z', 'parent_family_list': ['hF2047']}
        T['families']['hF2047']['child_ref_list'].append({'ref': 'hZ', 'frel': 'Birth', 'mrel': 'Birth'})
        rep = R.kin(T, 'hP1', 'hZ')
        self.assertEqual([(r['generations'], r['half']) for r in rep['relationships']], [([11, 1], False)])
        self.assertTrue(rep['truncated'])
        self.assertEqual(R.relationships(T, 'hP1', 'hZ', max_paths=4)[0][0]['generations'], [11, 1])

    def test_a_couple_with_one_path_dropped_is_not_called_half(self):
        # X is A's father and also a great-grandfather through P. B is a grandchild of the couple X and Y
        T = tree(F1=('X', 'P', 'A'), F2=('C1', 'W1', 'P'), F3=('X', 'Y', 'C1', 'C2'), F4=('C2', 'W2', 'B'))
        for cap in (R.MAX_PATHS, 4):
            rels, cut = R.relationships(T, 'A', 'B', max_paths=cap)
            self.assertEqual([(r['generations'], r['half']) for r in rels], [([1, 2], True), ([3, 2], False)], cap)
            self.assertEqual(cut, cap == 4)

    def test_wrapper_runs(self):
        out = subprocess.run([sys.executable, CLI, 'kin', KIN, 'A3', 'B3', '--lang', 'es'], capture_output=True,
                             text=True, check=True).stdout
        self.assertIn('prima segunda', out)


class DigestTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.told = os.path.join(self.td.name, 'told.tsv')

    def tearDown(self):
        self.td.cleanup()

    def digest(self, *extra):
        code, out, err = run('digest', '--from', OLD, '--to', NEW, *extra)
        self.assertEqual(code, 0, err)
        return out

    def test_new_objects_grouped_by_side_and_distance(self):
        out = self.digest('--root', 'I1', '--base-url', 'https://gramps.example.org/')
        sides = [l for l in out.splitlines() if l.startswith('## ')]
        self.assertEqual(sides, ["## father's side", "## mother's side", '## not blood kin'])
        people = [l.split(' (')[0][4:] for l in out.splitlines() if l.startswith('### ')]
        self.assertEqual(people, ['Paul Gale', 'Lena Gale', 'Rosa Pine', 'Tim Reed'])  # grandfather (2) before cousin (4)
        self.assertIn('Paul Gale (I5), grandfather (path: 0 confirmed, 0 probable, 0 weak, 2 unmarked links) https://gramps.example.org/person/I5', out)
        self.assertIn('new event: Baptism, 1890, Greenford https://gramps.example.org/event/E1 '
                      'https://archive.example.org/register/12.jpg', out)
        self.assertIn('new media: Register page 12 https://gramps.example.org/media/O1', out)
        self.assertIn('new person: Rosa Pine [weak]', out)
        self.assertIn('1 weak', out)

    def test_path_counts_show_unless_every_link_is_confirmed(self):
        tree = R.load(NEW)

        def render(links, lang='en', fmt='md'):
            groups = [{'person': 'hI5', 'items': [], 'side': "father's side",
                       'kin': R.names(2, 0, False, 1), 'distance': 2, 'links': links, 'truncated': False}]
            return R.render(tree, groups, '', lang, fmt)

        for doubt in ('probable', 'weak', 'unmarked'):
            links = dict(confirmed=1, probable=0, weak=0, unmarked=0)
            links[doubt] = 1
            for lang in ('en', 'es', 'fr'):
                for fmt in ('md', 'html'):
                    with self.subTest(doubt=doubt, lang=lang, fmt=fmt):
                        self.assertIn(R.s(lang, 'path_line') % tuple(links[k] for k in R.LINK_CLASSES),
                                      render(links, lang, fmt))
        self.assertNotIn('(path:', render(dict(confirmed=2, probable=0, weak=0, unmarked=0)))
        self.assertNotIn('(path:', render(None))

    def test_old_objects_and_private_people_stay_out(self):
        out = self.digest('--root', 'I1')
        for gone in ('Otto', 'Ugo', 'Mia', 'Ivo'):
            self.assertNotIn(gone, out)
        self.assertIn('Ivo', self.digest('--include-private'))

    def test_private_event_and_private_person_stay_out(self):
        old, new = R.load(OLD), R.load(NEW)
        new['events']['hE2'] = dict(new['events']['hE1'], handle='hE2', gramps_id='E2', private=True)
        new['people']['hI5']['event_ref_list'].append({'ref': 'hE2', 'role': 'Primary'})
        new['events']['hE3'] = dict(new['events']['hE1'], handle='hE3', gramps_id='E3', citation_list=[])
        new['people']['hI9']['event_ref_list'].append({'ref': 'hE3', 'role': 'Primary'})

        def seen(include):
            groups = R.digest(old, new, include_private=include)
            return {(g['person'], it['id']) for g in groups for it in g['items']}
        self.assertFalse({('hI5', 'E2'), ('hI9', 'E3')} & seen(False))
        self.assertLessEqual({('hI5', 'E2'), ('hI9', 'E3')}, seen(True))

    def test_told_file_suppresses_what_that_audience_heard(self):
        with open(self.told, 'w', encoding='utf-8') as fh:
            fh.write('audience\tobject\tdate\nfamily\tI12\t2026-01-05\nfamily\tE1\t2026-01-05\nfriends\tI8\t2026-01-05\n')
        out = self.digest('--root', 'I1', '--told', self.told, '--audience', 'family')
        self.assertNotIn('Lena', out)
        self.assertNotIn('new event', out)
        self.assertIn('Rosa Pine', out)           # told to another audience only
        self.assertIn('new citation', out)

    def test_mark_appends_and_a_second_run_is_empty(self):
        self.digest('--root', 'I1', '--told', self.told, '--audience', 'family', '--mark')
        with open(self.told, encoding='utf-8') as fh:
            rows = [l.split('\t')[:2] for l in fh.read().splitlines()]
        self.assertEqual(rows[0], ['audience', 'object'])
        self.assertEqual(sorted(r[1] for r in rows[1:]), ['C1', 'E1', 'I11', 'I12', 'I8', 'O1'])
        out = self.digest('--root', 'I1', '--told', self.told, '--audience', 'family')
        self.assertIn('Nothing new.', out)
        self.assertIn('Lena', self.digest('--root', 'I1', '--told', self.told, '--audience', 'others'))

    def test_mark_starts_a_new_line_when_the_file_lacks_one(self):
        with open(self.told, 'w', encoding='utf-8') as fh:
            fh.write('audience\tobject\tdate\nfamily\tE1\t2026-02-03')  # edited by hand, no last newline
        self.digest('--root', 'I1', '--told', self.told, '--audience', 'family', '--mark')
        self.assertEqual(R.read_told(self.told, 'family'), {'C1', 'E1', 'I11', 'I12', 'I8', 'O1'})

    def test_unreadable_or_unwritable_told_file_exits_2(self):
        with open(self.told, 'wb') as fh:
            fh.write('family\tI12\tmarz\xe9\n'.encode('latin-1'))
        folder = os.path.join(self.td.name, 'folder')
        os.mkdir(folder)
        for told, extra in ((self.told, ()), (folder, ()), (os.path.join(self.td.name, 'none', 'x.tsv'), ('--mark',))):
            code, _, err = run('digest', '--from', OLD, '--to', NEW, '--told', told, '--audience', 'family', *extra)
            self.assertEqual(code, 2, told)
            self.assertIn('told file', err)

    def test_two_different_trees_exit_2_and_swapped_snapshots_warn(self):
        other = os.path.join(self.td.name, 'other.json')
        with open(NEW, encoding='utf-8') as fh:
            data = json.load(fh)
        data['tree'] = 'another'
        with open(other, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        code, out, err = run('digest', '--from', OLD, '--to', other)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('two different trees', err)
        code, out, err = run('digest', '--from', NEW, '--to', OLD)
        self.assertEqual(code, 0)
        self.assertIn('are they swapped?', err)
        self.assertNotIn('swapped', run('digest', '--from', OLD, '--to', NEW)[2])
        del data['tree']  # a dump that names no tree is not a different tree
        with open(other, 'w', encoding='utf-8') as fh:
            json.dump(data, fh)
        self.assertEqual(run('digest', '--from', OLD, '--to', other)[0], 0)

    def test_told_needs_audience(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            R.main(['digest', '--from', OLD, '--to', NEW, '--told', self.told])
        self.assertEqual(cm.exception.code, 2)

    def test_bad_told_row_exits_2(self):
        with open(self.told, 'w', encoding='utf-8') as fh:
            fh.write('family\n')
        code, _, err = run('digest', '--from', OLD, '--to', NEW, '--told', self.told, '--audience', 'family')
        self.assertEqual(code, 2)
        self.assertIn('line 1', err)

    def test_html_uses_only_inline_tags_chat_apps_take(self):
        out = self.digest('--root', 'I1', '--format', 'html', '--base-url', 'https://g.example.org', '--lang', 'es')
        self.assertIn('<b>Lena Gale (I12), prima hermana (camino: confirmados 0, probables 0, débiles 0, sin marcar 4)</b> <a href="https://g.example.org/person/I12">', out)
        self.assertIn('<b><u>rama paterna</u></b>', out)
        self.assertLessEqual(set(re.findall(r'</?([a-z0-9]+)', out)), {'b', 'u', 'i', 'a'})
        old, new = R.load(OLD), R.load(NEW)
        new['people']['hI12']['primary_name']['first_name'] = 'Lena <x> & Co'
        out = R.render(new, R.digest(old, new), 'https://g.example.org/?t=1&u=2', 'en', 'html')
        self.assertIn('Lena &lt;x&gt; &amp; Co', out)
        self.assertIn('<a href="https://g.example.org/?t=1&amp;u=2/person/I12">', out)

    def test_spanish_digest_strings(self):
        out = self.digest('--root', 'I1', '--lang', 'es')
        self.assertIn('# Novedades en el árbol desde el ', out)
        self.assertIn('## rama paterna', out)
        self.assertIn('## rama materna', out)
        self.assertIn('## sin parentesco de sangre', out)
        self.assertIn('- evento nuevo: Baptism, 1890, Greenford', out)
        self.assertIn('- cita nueva: Greenford parish register, folio 12, confianza 3', out)
        self.assertIn('- persona nueva: Rosa Pine [débil]', out)
        # label before number, so a count of 1 reads right
        self.assertIn('(camino: confirmados 0, probables 0, débiles 1, sin marcar 2)', out)
        self.assertNotIn('new person', out)
        self.assertIn('- archivo nuevo: Register page 12', out)

    def test_untyped_event_word_follows_lang(self):
        old, new = R.load(OLD), R.load(NEW)
        ev = next(o for o in new['events'].values() if o.get('gramps_id') not in
                  {x.get('gramps_id') for x in old['events'].values()})
        ev['type'] = ''
        self.assertTrue(R.describe(new, 'events', ev, 'es').startswith('evento nuevo: evento, '))
        self.assertTrue(R.describe(new, 'events', ev, 'fr').startswith('nouvel événement : événement, '))
        self.assertTrue(R.describe(new, 'events', ev).startswith('new event: event, '))

    def test_born_mark_per_lang(self):
        T = {'events': {'hE': {'date': {'year': 1901}}}}
        p = {'primary_name': {'first_name': 'Ada'}, 'event_ref_list': [{'ref': 'hE'}], 'birth_ref_index': 0}
        self.assertEqual(R.describe(T, 'people', p, 'fr'), 'nouvelle personne : Ada, ° 1901')
        self.assertEqual(R.describe(T, 'people', p, 'es'), 'persona nueva: Ada, n. 1901')
        self.assertEqual(R.describe(T, 'people', p), 'new person: Ada, born 1901')

    def test_digest_strings_cover_every_lang_and_key(self):
        self.assertEqual(set(R.DIGEST_I18N), set(R.NAMERS))
        en = R.DIGEST_I18N['en']
        for lang, table in R.DIGEST_I18N.items():
            self.assertEqual(set(table), set(en), lang)
            for k, v in table.items():
                self.assertEqual(re.findall(r'%[ds]', v), re.findall(r'%[ds]', en[k]), (lang, k))
        self.assertLessEqual(set(R.SIDE_KEY.values()), set(en))
        for side, k in R.SIDE_KEY.items():  # English side headings stay the side names
            self.assertEqual(en[k], side)
        with self.assertRaises(KeyError):  # no silent English for a language without a table
            R.s('de', 'title')
        with self.assertRaises(KeyError):  # a side with no heading raises, never prints as "other"
            R.render({}, [{'side': 'cousins', 'person': None, 'items': [], 'truncated': False}], '', 'es', 'md')

    def test_empty_unattached_and_cut_lines_follow_lang(self):
        g = [{'side': 'other', 'person': None, 'items': [], 'truncated': True}]
        es, fr = R.render({}, g, '', 'es', 'text'), R.render({}, g, '', 'fr', 'text')
        self.assertIn('### no ligado a una persona', es)
        self.assertIn('(los caminos de parentesco se cortaron en %d por persona para 1 ' % R.MAX_PATHS, es)
        self.assertIn('### non rattaché à une personne', fr)
        self.assertIn('(les chemins de parenté ont été coupés à %d par personne pour 1 ' % R.MAX_PATHS, fr)
        self.assertIn('Nada nuevo.', R.render({}, [], '', 'es', 'text'))
        self.assertIn('Rien de nouveau.', R.render({}, [], '', 'fr', 'text'))

    def test_french_digest_strings_and_english_default(self):
        out = self.digest('--root', 'I1', '--lang', 'fr')
        self.assertIn("## côté paternel", out)
        self.assertIn('- nouvelle personne : Rosa Pine [faible]', out)
        self.assertIn('confiance 3', out)
        self.assertIn('(chemin : confirmés 0, probables 0, faibles 1, non marqués 2)', out)
        out = self.digest('--root', 'I1')
        self.assertIn("## father's side", out)
        self.assertIn('- new person: Rosa Pine [weak]', out)

    def test_a_link_already_in_the_item_text_is_not_repeated(self):
        # a citation whose page text already carries the act's url: the digest shows the url once, not twice
        old, new = R.load(OLD), R.load(NEW)
        new['citations']['hC7'] = dict(new['citations']['hC1'], handle='hC7', gramps_id='C7',
                                       page='see https://archive.example.org/b/7.')
        out = R.render(new, R.digest(old, new), '', 'en', 'md')
        self.assertEqual(out.count('https://archive.example.org/b/7'), 1)  # once, in the page text, not again as a link

    def test_a_link_is_kept_when_the_text_only_holds_a_longer_address(self):
        # whole addresses are compared: .../b/1 in a note is not the .../b/10 of the page, nor C7 the C70 of the page
        old, new = R.load(OLD), R.load(NEW)
        new['notes']['hN7'] = dict(new['notes']['hN1'], handle='hN7', gramps_id='N7',
                                   text={'string': 'https://archive.example.org/b/1'})
        new['citations']['hC7'] = dict(new['citations']['hC1'], handle='hC7', gramps_id='C7', note_list=['hN7'],
                                       page='see https://archive.example.org/b/10 and https://g.example.org/citation/C70')
        out = R.render(new, R.digest(old, new), 'https://g.example.org', 'en', 'md')
        line = next(x for x in out.splitlines() if 'b/10' in x)
        self.assertIn(' https://archive.example.org/b/1', line.replace('b/10', ''))
        self.assertIn(' https://g.example.org/citation/C7', line.replace('C70', ''))

    def test_html_links_an_address_in_the_item_text_where_it_stands(self):
        # html keeps <a href> for every link: the address in the page is linked in place, the trailing dot outside
        old, new = R.load(OLD), R.load(NEW)
        new['citations']['hC7'] = dict(new['citations']['hC1'], handle='hC7', gramps_id='C7',
                                       page='see https://archive.example.org/b/7?a=1&b=2.')
        out = R.render(new, R.digest(old, new), '', 'en', 'html')
        a = '<a href="https://archive.example.org/b/7?a=1&amp;b=2">https://archive.example.org/b/7?a=1&amp;b=2</a>'
        self.assertIn('see %s., confidence' % a, out)
        self.assertEqual(out.count('https://archive.example.org/b/7'), 2)  # the href and the anchor text, once

    def test_one_address_held_by_two_citations_of_an_event_is_listed_once(self):
        old, new = R.load(OLD), R.load(NEW)
        new['citations']['hC8'] = dict(new['citations']['hC1'], handle='hC8', gramps_id='C8')
        new['events']['hE1'] = dict(new['events']['hE1'], citation_list=['hC1', 'hC8'])
        out = R.render(new, R.digest(old, new), '', 'en', 'md')
        line = next(x for x in out.splitlines() if x.startswith('- new event: Baptism'))
        self.assertEqual(line.count('https://archive.example.org/register/12.jpg'), 1)

    def test_who_owns_what(self):
        old, new = R.load(OLD), R.load(NEW)
        # a family event belongs to both spouses; a citation on a parent link belongs to the child alone
        new['events']['hE7'] = dict(new['events']['hE1'], handle='hE7', gramps_id='E7', citation_list=[],
                                    date={'year': 1921})
        new['families']['hF3']['event_ref_list'] = [{'ref': 'hE7'}]
        new['citations']['hC7'] = dict(new['citations']['hC1'], handle='hC7', gramps_id='C7', note_list=[],
                                       media_list=[], confidence=1, page='see https://archive.example.org/b/7.')
        child = next((c for c in new['families']['hF3']['child_ref_list'] if c['ref'] == 'hI12'), None)
        self.assertIsNotNone(child)
        child['citation_list'] = ['hC7']
        groups = R.digest(old, new)

        def owners(gid):
            return sorted(g['person'] for g in groups for it in g['items'] if it['id'] == gid)

        def item(gid):
            found = next((it for g in groups for it in g['items'] if it['id'] == gid), None)
            self.assertIsNotNone(found, gid)
            return found
        self.assertEqual(owners('E7'), ['hI4', 'hI6'])
        self.assertEqual(owners('C7'), ['hI12'])
        self.assertIn('Baptism, 1921', item('E7')['text'])                     # a date with only a year
        self.assertEqual(item('C7')['urls'], ['https://archive.example.org/b/7'])  # sentence dot left out
        self.assertTrue(item('C7')['weak'])                                     # confidence 0 or 1 is weak
        self.assertFalse(item('C1')['weak'])

    def test_kin_on_both_sides_of_the_root(self):
        T = R.load(KIN)  # X1's parents are cousins, so Adam's line is on both of X1's sides
        old = copy.deepcopy(T)
        del old['people']['hA2']
        groups = R.digest(old, T, root='hX1')
        self.assertEqual([g['side'] for g in groups if g['person'] == 'hA2'], ['both sides'])

    def test_digest_on_a_big_pedigree_finds_the_side_and_says_paths_were_cut(self):
        with tempfile.TemporaryDirectory() as td:
            old = big_pedigree(os.path.join(td, 'old.json'), drop=('Cm',))
            new = big_pedigree(os.path.join(td, 'new.json'))
            code, out, err = run('digest', '--from', old, '--to', new, '--root', 'P1')
        self.assertEqual(code, 0, err)
        self.assertIn("## mother's side\n\n### Cm (Cm), first cousin", out)
        self.assertIn('kin paths were cut at 2000 per person for 1 of these people', out)

    def test_without_root_one_group(self):
        out = self.digest()
        self.assertIn('## other', out)
        self.assertNotIn('grandfather', out)


if __name__ == '__main__':
    unittest.main()


def test_links_is_wired(tmp_path):
    import test_gwt_report_links as t
    path = t.write_dump(tmp_path, t.nuclear())
    out = io.StringIO()
    with redirect_stdout(out):
        assert R.main(['links', '--root', 'I-root', '--json', path]) == 0
    assert json.loads(out.getvalue())['deletion_authorized'] is False
    with redirect_stderr(io.StringIO()):
        assert R.main(['links', '--root', 'I-none', path]) == 2


def test_a_path_through_a_symlink_keeps_its_meaning(tmp_path):
    (tmp_path / 'other' / 'child').mkdir(parents=True)
    (tmp_path / 'other' / 'told.tsv').write_text('real', encoding='utf-8')
    (tmp_path / 'told.tsv').write_text('lexical', encoding='utf-8')
    (tmp_path / 'alias').symlink_to(tmp_path / 'other' / 'child')
    assert R.local_path(str(tmp_path / 'alias' / '..' / 'told.tsv')).read_text(encoding='utf-8') == 'real'

