import unittest, gwt_novelty as g

def person(i, given, sur, handle, birth=None, death=None, parents=()):
    p = {'gramps_id': i, 'handle': handle, 'name_given': given, 'name_surname': sur}
    if birth: p['birth'] = {'date': birth}
    if death: p['death'] = {'date': death}
    return p

# Invented tree: Ana Fota (b. 1850) daughter of Luis Fota and Rosa Tolle; Rosa's mother is Marta Corbelan.
PEOPLE = [person('I1', 'Ana', 'Fota', 'h1', birth='1850-03-02'), person('I2', 'Luis', 'Fota', 'h2'),
          person('I3', 'Rosa', 'Tolle', 'h3', death='1899-02-12'), person('I4', 'Marta', 'Corbelan', 'h4'),
          person('I5', 'Luis', 'Fota', 'h5')]
FAMS = [{'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
CITS = [{'gramps_id': 'C1', 'page': 'ark:/61903/1:1:ABCD-1234 baptism Ana'}]


def tree():
    return g.Tree(PEOPLE, FAMS, CITS)


class Names(unittest.TestCase):
    def test_variants_fold(self):
        self.assertEqual(g.name_key('Corvel\xe1n'), g.name_key('Corbelan'))
        self.assertEqual(g.name_key('La Fota'), g.name_key('Lafota'))
        self.assertEqual(g.name_key('Valmora'), g.name_key('Balmora'))
        self.assertNotEqual(g.name_key('Fota'), g.name_key('Fotas'))


class Verdicts(unittest.TestCase):
    def test_ark_already_cited(self):
        r = g.judge(tree(), {'name': 'Someone Else', 'ark': 'https://x/ark:/61903/1:1:ABCD-1234'})
        self.assertEqual(r['verdict'], 'present')
        self.assertEqual(r['refs'], ['C1'])

    def test_same_name_same_parents_is_present(self):
        r = g.judge(tree(), {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Rosa Tolle', 'year': 1850})
        self.assertEqual(r['verdict'], 'present')

    def test_same_name_no_parents_in_tree_is_possible(self):
        r = g.judge(tree(), {'name': 'Luis Fota', 'father': 'Pedro Fota'})
        self.assertEqual(r['verdict'], 'possible')

    def test_other_parents_is_conflict(self):
        r = g.judge(tree(), {'name': 'Ana Fota', 'father': 'Juan Pons', 'mother': 'Eva Cudo'})
        self.assertEqual(r['verdict'], 'conflict')

    def test_year_far_from_birth_is_conflict(self):
        r = g.judge(tree(), {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Rosa Tolle', 'year': 1790})
        self.assertEqual(r['verdict'], 'conflict')

    def test_a_named_baptism_year_is_not_a_birth_conflict(self):
        c = {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Rosa Tolle', 'year': 1790,
             'year_kind': 'baptism'}
        r = g.judge(tree(), c)
        self.assertEqual(r['verdict'], 'present')
        self.assertIn('approximation, not a birth contradiction', r['why'])
        r = g.judge(tree(), dict(c, year_kind='birth'))
        self.assertEqual(r['verdict'], 'conflict')

    def test_second_given_name_is_not_a_parent_conflict(self):
        people = PEOPLE + [person('I6', 'Eva', 'Cudo', 'h6'), person('I7', 'Joan Pere', 'Pons', 'h7'),
                           person('I8', 'Nina', 'Pons', 'h8')]
        fams = FAMS + [{'handle': 'f2', 'father_handle': 'h7', 'mother_handle': 'h6', 'child_ref_list': [{'ref': 'h8'}]}]
        r = g.judge(g.Tree(people, fams, CITS), {'name': 'Nina Pons', 'father': 'Pere Pons', 'mother': 'Eva Cudo'})
        self.assertEqual(r['verdict'], 'present')

    def test_death_year_comes_from_events_when_the_person_has_no_summary(self):
        people = [dict(person('I9', 'Rosa', 'Tolle', 'h9'), event_ref_list=[{'ref': 'e1'}])]
        events = [{'handle': 'e1', 'type': 'Death', 'date': {'year': 1899, 'dateval': [12, 2, 1899, False]}}]
        r = g.judge(g.Tree(people, [], [], events), {'name': 'Rosa Tolle', 'year': 1847, 'age_at_death': 40})
        self.assertEqual(r['verdict'], 'conflict')

    def test_unknown_is_new(self):
        r = g.judge(tree(), {'name': 'Clara Ortiz'})
        self.assertEqual(r['verdict'], 'new')

    def test_age_check_flags_a_baptism_that_does_not_fit_the_death(self):
        # Rosa Tolle died 1899 aged 40 in her act: a 1847 baptism implies 52.
        r = g.judge(tree(), {'name': 'Rosa Tolle', 'year': 1847, 'age_at_death': 40})
        self.assertEqual(r['verdict'], 'conflict')
        self.assertIn('implies 52', r['why'])
        ok = g.judge(tree(), {'name': 'Rosa Tolle', 'year': 1859, 'age_at_death': 40})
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
            r = g.judge(g.load_dump(p), {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Rosa Tolle'})
            os.remove(p)
            self.assertEqual(r['verdict'], 'present')

    def test_empty_dump_is_refused_not_read_as_all_new(self):
        import json, os, tempfile
        p = tempfile.mktemp(suffix='.json')
        open(p, 'w').write(json.dumps({'objects': {'people': []}}))
        with self.assertRaises(SystemExit):
            g.load_dump(p)
        os.remove(p)


class Persons(unittest.TestCase):
    """One answer per person of a persons.tsv (new / known / doubtful), from the same judge."""

    def row(self, name, years='', father='', mother='', arks=''):
        return {'name': name, 'years': years, 'father': father, 'mother': mother, 'records': '1', 'arks': arks}

    def test_known_when_an_ark_is_cited(self):
        r = g.judge_person(tree(), self.row('Someone Else', arks='QZZ9-AAA,ark:/61903/1:1:ABCD-1234'))
        self.assertEqual((r['answer'], r['verdict'], r['refs']), ('known', 'present', 'C1'))

    def test_known_when_name_and_parents_are_in_the_tree(self):
        r = g.judge_person(tree(), self.row('ana fota', '1850', 'luis fota', 'rosa tolle'))
        self.assertEqual((r['answer'], r['verdict']), ('known', 'present'))

    def test_new_when_nobody_has_the_name(self):
        r = g.judge_person(tree(), self.row('Eva Zorvalo', '1851'))
        self.assertEqual((r['answer'], r['refs']), ('new', ''))

    def test_doubtful_for_a_possible_and_for_a_conflict(self):
        self.assertEqual(g.judge_person(tree(), self.row('Luis Fota', '', 'Pedro Fota'))['answer'], 'doubtful')
        r = g.judge_person(tree(), self.row('Ana Fota', '1850', 'Juan Pons', 'Eva Cudo'))
        self.assertEqual((r['answer'], r['verdict']), ('doubtful', 'conflict'))

    def test_a_person_without_a_name_is_doubtful_never_new(self):
        r = g.judge_person(tree(), self.row('', '1850', arks='QZZ9-AAA'))
        self.assertEqual((r['answer'], r['verdict']), ('doubtful', 'possible'))
        self.assertIn('no name', r['why'])

    def test_a_year_range_keeps_the_better_end(self):
        r = g.judge_person(tree(), self.row('Ana Fota', '1850-1856', 'Luis Fota', 'Rosa Tolle'))
        self.assertEqual(r['answer'], 'known')
        r = g.judge_person(tree(), self.row('Ana Fota', '1856-1860', 'Luis Fota', 'Rosa Tolle'))
        self.assertEqual(r['verdict'], 'conflict')

    def test_tsv_in_and_out(self):
        import io, os, tempfile
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'x.persons.tsv')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('name\tyears\tfather\tmother\trecords\tplaces\troles\tarks\n'
                    'Eva Zorvalo\t1851\t\t\t1\tVillazul\tPrincipal\tQZZ9-AAA\n'
                    'Ana Fota\t1850\tluis fota\trosa tolle\t2\t\t\tQZZ9-AAB,QZZ9-AAC\n')
        rows = [g.judge_person(tree(), r) for r in g.read_persons(p)]
        out = io.StringIO()
        g.write_persons(rows, out)
        got = [l.split('\t') for l in out.getvalue().splitlines()]
        self.assertEqual(got[0], list(g.PERSON_COLUMNS))
        self.assertEqual([r[0] for r in got[1:]], ['Eva Zorvalo', 'Ana Fota'])
        self.assertEqual([r[4] for r in got[1:]], ['new', 'known'])
        self.assertEqual({len(r) for r in got}, {8})

    def test_cli_persons_prints_the_tsv_and_warns_on_stderr(self):
        import contextlib, io, json, os, tempfile
        d = tempfile.mkdtemp()
        dump = os.path.join(d, 'dump.json')
        json.dump({'objects': {'people': PEOPLE, 'families': FAMS, 'citations': CITS}}, open(dump, 'w'))
        tsv = os.path.join(d, 'x.persons.tsv')
        open(tsv, 'w').write('name\tyears\tfather\tmother\trecords\tplaces\troles\tarks\nEva Zorvalo\t1851\t\t\t1\t\t\tQZZ9-AAA\n'
                             'Ana Fota\t1850\tluis fota\trosa tolle\t1\t\t\tQZZ9-AAB\n')
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            self.assertEqual(g.main(['--dump', dump, '--persons', tsv, '--only-new']), 0)
        lines = o.getvalue().splitlines()
        self.assertEqual([l.split('\t')[0] for l in lines], ['name', 'Eva Zorvalo'])
        self.assertIn('not the writer tree', e.getvalue())
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            g.main(['--dump', dump, '--persons', tsv, '--candidates', tsv])

    def test_a_file_that_is_not_a_persons_tsv_is_refused(self):
        import os, tempfile
        p = os.path.join(tempfile.mkdtemp(), 'x.tsv')
        open(p, 'w').write('hello\tworld\n')
        with self.assertRaises(SystemExit):
            g.read_persons(p)

    def test_a_value_with_a_tab_cannot_split_a_line(self):
        import io
        out = io.StringIO()
        g.write_persons([{'name': 'a\tb\nc', 'answer': 'new'}], out)
        self.assertEqual({len(l.split('\t')) for l in out.getvalue().splitlines()}, {8})


if __name__ == '__main__':
    unittest.main()


class BatchNameKeys(unittest.TestCase):
    def test_visible_keys_are_scoped_to_one_batch_and_loaded_only_on_demand(self):
        from copy import deepcopy
        from unittest.mock import patch

        people = deepcopy(PEOPLE)
        people.append(person('', 'Ana', 'Fota', 'no-id'))
        t = g.Tree(people, FAMS, CITS)
        cited = {'name': 'Another Name', 'ark': 'https://x/ark:/61903/1:1:ABCD-1234'}
        candidates = [cited, {'name': 'Luis Fota'}, {'name': 'Ana Fota', 'father': 'Luis Fota'}, {'name': 'Desconocida'}]
        expected = [g.judge(t, c) for c in candidates]
        with patch.object(g, '_full_keys', wraps=g._full_keys) as keys:
            lookup = g.name_lookup(t)
            self.assertEqual(g.judge(t, cited, lookup=lookup), expected[0])
            self.assertEqual(keys.call_count, 0)
            self.assertEqual([g.judge(t,c,lookup=lookup) for c in candidates], expected)
            self.assertEqual(keys.call_count, len(t.people))
            self.assertEqual(expected[1]['refs'], ['I2', 'I5'])
            t.people[1]['name_given'] = 'Otro Nombre'
            lookup = g.name_lookup(t)
            self.assertEqual(g.judge(t, candidates[1], lookup=lookup)['refs'], ['I5'])
            self.assertEqual(keys.call_count, 2 * len(t.people))
            empty_view = g.Tree([person('J1', 'Una', 'Zorvalo', 'other')])
            self.assertEqual(g.run(empty_view, candidates[1:2])['results'][0]['verdict'], 'new')


def test_name_lookup_keeps_uncached_people_and_order_at_cache_limit(monkeypatch):
    t = tree()
    monkeypatch.setattr(g, 'BATCH_NAME_LIMIT', 2)
    candidate = {'name': 'Luis Fota'}
    lookup = g.name_lookup(t)
    assert g.judge(t, candidate, lookup=lookup) == g.judge(t, candidate)
    assert g.judge(t, candidate, lookup=lookup)['refs'] == ['I2', 'I5']


def test_candidates_batch_reuses_only_its_own_tree_keys(monkeypatch):
    t = tree()
    cands = [{'name': 'Luis Fota'}, {'name': 'Ana Fota'}]
    expected = [g.judge(t, c) for c in cands]
    calls = []
    original = g._full_keys

    def measured(person):
        calls.append(person['handle'])
        return original(person)

    monkeypatch.setattr(g, '_full_keys', measured)
    assert g.run(t, cands)['results'] == expected
    assert calls == [p['handle'] for p in t.people]
