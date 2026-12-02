import unittest, gwt_novelty as g

def person(i, given, sur, handle, birth=None, death=None, parents=()):
    p = {'gramps_id': i, 'handle': handle, 'name_given': given, 'name_surname': sur}
    if birth: p['birth'] = {'date': birth}
    if death: p['death'] = {'date': death}
    return p

# Invented tree: Ana Roca (b. 1850) daughter of Luis Roca and Rosa Valle; Rosa's mother is Marta Abellan.
PEOPLE = [person('I1', 'Ana', 'Roca', 'h1', birth='1850-03-02'), person('I2', 'Luis', 'Roca', 'h2'),
          person('I3', 'Rosa', 'Valle', 'h3', death='1899-02-12'), person('I4', 'Marta', 'Abellan', 'h4'),
          person('I5', 'Luis', 'Roca', 'h5')]
FAMS = [{'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
CITS = [{'gramps_id': 'C1', 'page': 'ark:/61903/1:1:ABCD-1234 baptism Ana'}]


def tree():
    return g.Tree(PEOPLE, FAMS, CITS)


class Names(unittest.TestCase):
    def test_variants_fold(self):
        self.assertEqual(g.name_key('Avellán'), g.name_key('Abellan'))
        self.assertEqual(g.name_key('La Rosa'), g.name_key('Larrosa'))
        self.assertEqual(g.name_key('Vallester'), g.name_key('Ballester'))
        self.assertNotEqual(g.name_key('Roca'), g.name_key('Rocas'))


class Verdicts(unittest.TestCase):
    def test_ark_already_cited(self):
        r = g.judge(tree(), {'name': 'Someone Else', 'ark': 'https://x/ark:/61903/1:1:ABCD-1234'})
        self.assertEqual(r['verdict'], 'present')
        self.assertEqual(r['refs'], ['C1'])

    def test_same_name_same_parents_is_present(self):
        r = g.judge(tree(), {'name': 'Ana Roca', 'father': 'Luis Roca', 'mother': 'Rosa Valle', 'year': 1850})
        self.assertEqual(r['verdict'], 'present')

    def test_same_name_no_parents_in_tree_is_possible(self):
        r = g.judge(tree(), {'name': 'Luis Roca', 'father': 'Pedro Roca'})
        self.assertEqual(r['verdict'], 'possible')

    def test_other_parents_is_conflict(self):
        r = g.judge(tree(), {'name': 'Ana Roca', 'father': 'Juan Pons', 'mother': 'Eva Soto'})
        self.assertEqual(r['verdict'], 'conflict')

    def test_year_far_from_birth_is_conflict(self):
        r = g.judge(tree(), {'name': 'Ana Roca', 'father': 'Luis Roca', 'mother': 'Rosa Valle', 'year': 1790})
        self.assertEqual(r['verdict'], 'conflict')

    def test_second_given_name_is_not_a_parent_conflict(self):
        people = PEOPLE + [person('I6', 'Eva', 'Soto', 'h6'), person('I7', 'Joan Pere', 'Pons', 'h7'),
                           person('I8', 'Nina', 'Pons', 'h8')]
        fams = FAMS + [{'handle': 'f2', 'father_handle': 'h7', 'mother_handle': 'h6', 'child_ref_list': [{'ref': 'h8'}]}]
        r = g.judge(g.Tree(people, fams, CITS), {'name': 'Nina Pons', 'father': 'Pere Pons', 'mother': 'Eva Soto'})
        self.assertEqual(r['verdict'], 'present')

    def test_death_year_comes_from_events_when_the_person_has_no_summary(self):
        people = [dict(person('I9', 'Rosa', 'Valle', 'h9'), event_ref_list=[{'ref': 'e1'}])]
        events = [{'handle': 'e1', 'type': 'Death', 'date': {'year': 1899, 'dateval': [12, 2, 1899, False]}}]
        r = g.judge(g.Tree(people, [], [], events), {'name': 'Rosa Valle', 'year': 1847, 'age_at_death': 40})
        self.assertEqual(r['verdict'], 'conflict')

    def test_unknown_is_new(self):
        r = g.judge(tree(), {'name': 'Clara Ortiz'})
        self.assertEqual(r['verdict'], 'new')

    def test_age_check_flags_a_baptism_that_does_not_fit_the_death(self):
        # Rosa Valle died 1899 aged 40 in her act: a 1847 baptism implies 52.
        r = g.judge(tree(), {'name': 'Rosa Valle', 'year': 1847, 'age_at_death': 40})
        self.assertEqual(r['verdict'], 'conflict')
        self.assertIn('implies 52', r['why'])
        ok = g.judge(tree(), {'name': 'Rosa Valle', 'year': 1859, 'age_at_death': 40})
        self.assertNotEqual(ok['verdict'], 'conflict')

    def test_age_conflict_cannot_be_tested_without_data(self):
        self.assertIsNone(g.age_conflict(None, 1899, 40))
        self.assertIsNone(g.age_conflict(1850, 1899, 'cuarenta'))
        self.assertIsNotNone(g.age_conflict(1847, 1899, 40))

    def test_report_always_warns_about_visibility(self):
        rep = g.run(tree(), [{'name': 'Clara Ortiz'}])
        self.assertIn('warning', rep['visibility'])
        self.assertEqual(rep['visibility']['people_seen'], 5)

class Dump(unittest.TestCase):
    def test_gwt_check_dump_plain_and_gzip(self):
        import gzip, json, os, tempfile
        d = {'tree': 't', 'objects': {'people': PEOPLE, 'families': FAMS, 'citations': CITS, 'events': []}}
        for gz in (False, True):
            p = tempfile.mktemp(suffix='.json')
            raw = json.dumps(d).encode()
            open(p, 'wb').write(gzip.compress(raw) if gz else raw)
            r = g.judge(g.load_dump(p), {'name': 'Ana Roca', 'father': 'Luis Roca', 'mother': 'Rosa Valle'})
            os.remove(p)
            self.assertEqual(r['verdict'], 'present')

    def test_empty_dump_is_refused_not_read_as_all_new(self):
        import json, os, tempfile
        p = tempfile.mktemp(suffix='.json')
        open(p, 'w').write(json.dumps({'objects': {'people': []}}))
        with self.assertRaises(SystemExit):
            g.load_dump(p)
        os.remove(p)


if __name__ == '__main__':
    unittest.main()
