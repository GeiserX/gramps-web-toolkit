import unittest, gwt_novelty as g
from unittest.mock import patch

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

    def test_spanish_particles_from_locale_fold_out(self):
        self.assertEqual(g.name_key('Juan de la Fota'), g.name_key('Juan Lafota'))
        self.assertEqual(g.name_key('Ana de los Rios y Castro'), g.name_key('Ana Rios Castro'))


class Verdicts(unittest.TestCase):
    def test_ark_already_cited(self):
        r = g.judge(tree(), {'name': 'Someone Else', 'ark': 'https://example.invalid/ark:/61903/1:1:ABCD-1234'})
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

    def test_missing_or_contradictory_parent(self):
        c = {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Eva Cudo'}
        self.assertEqual(g.judge(tree(), c)['verdict'], 'conflict')
        partial = g.Tree(PEOPLE, [dict(FAMS[0], mother_handle=None)])
        self.assertEqual(g.judge(partial, c)['verdict'], 'possible')
        self.assertEqual(g.judge(partial, {'name': 'Ana Fota', 'mother': 'Eva Cudo'})['verdict'], 'possible')

    def test_parents_from_two_families_are_not_one_pair(self):
        fams = [dict(FAMS[0], mother_handle=None), dict(FAMS[0], handle='f2', father_handle=None)]
        c = {'name': 'Ana Fota', 'father': 'Luis Fota', 'mother': 'Rosa Tolle'}
        self.assertEqual(g.judge(g.Tree(PEOPLE, fams), c)['verdict'], 'possible')

    def test_namesakes_are_judged_separately(self):
        other = dict(PEOPLE[0], gramps_id='I9', handle='h9', birth={'date': '1790'})
        for people in ([other] + PEOPLE, PEOPLE + [other]):
            t = g.Tree(people, [dict(FAMS[0], child_ref_list=[{'ref': 'h1'}, {'ref': 'h9'}])])
            c = {'name': 'Ana Fota', 'year': 1850, 'father': 'Luis Fota'}
            result = g.judge(t, c)
            self.assertEqual(result['verdict'], 'present')
            self.assertEqual(result['refs'], ['I1'])
            self.assertEqual(g.judge(t, {'name': 'Ana Fota', 'year': 1850})['verdict'], 'possible')

    def test_a_possible_namesake_never_hides_a_contradiction_on_another(self):
        clash = dict(PEOPLE[0], gramps_id='I9', handle='h9', birth={'date': '1790'})
        loose = dict(PEOPLE[0], gramps_id='I8', handle='h8')
        for people in ([clash, loose] + PEOPLE[1:], [loose, clash] + PEOPLE[1:]):
            t = g.Tree(people, [dict(FAMS[0], child_ref_list=[{'ref': 'h9'}])])
            r = g.judge(t, {'name': 'Ana Fota', 'year': 1850, 'father': 'Luis Fota'})
            self.assertEqual(r['verdict'], 'possible')
            self.assertEqual(r['refs'], ['I8', 'I9'])
            self.assertIn('I9 is born 1790, candidate 1850', r['why'])

    def test_a_present_namesake_still_lists_only_its_own_refs(self):
        clash = dict(PEOPLE[0], gramps_id='I9', handle='h9', birth={'date': '1790'})
        t = g.Tree(PEOPLE + [clash], FAMS)
        r = g.judge(t, {'name': 'Ana Fota', 'year': 1850, 'father': 'Luis Fota'})
        self.assertEqual((r['verdict'], r['refs']), ('present', ['I1']))
        self.assertNotIn('I9', r['why'])

    def test_no_usable_name_and_text_death_year(self):
        self.assertEqual(g.judge(tree(), {'name': '???'})['verdict'], 'possible')
        c = {'name': 'Ana Fota', 'year': '1850', 'death_year': '1880', 'age_at_death': 70}
        self.assertEqual(g.judge(tree(), c)['verdict'], 'conflict')

    def test_no_partial_ark_match(self):
        self.assertEqual(g.judge(tree(), {'name': 'New Example', 'ark': 'ABCD-1234-XYZ'})['verdict'], 'new')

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

    def test_a_parent_written_la_fota_matches_a_stored_lafota(self):
        people = [person('I1', 'Ana', 'Fota', 'h1'), person('I2', 'Luis', 'Lafota', 'h2'),
                  person('I3', 'Joan Pere', 'La Fota', 'h3'), person('I4', 'Nina', 'Fota', 'h4')]
        fams = [{'handle': 'f1', 'father_handle': 'h2', 'child_ref_list': [{'ref': 'h1'}]},
                {'handle': 'f2', 'father_handle': 'h3', 'child_ref_list': [{'ref': 'h4'}]}]
        t = g.Tree(people, fams)
        self.assertEqual(g.judge(t, {'name': 'Ana Fota', 'father': 'Luis La Fota'})['verdict'], 'present')
        self.assertEqual(g.judge(t, {'name': 'Nina Fota', 'father': 'Pere Lafota'})['verdict'], 'present')

    def test_a_birth_the_person_only_witnessed_is_not_their_birth(self):
        events = [{'handle': 'ew', 'type': 'Birth', 'date': {'year': 1850}},
                  {'handle': 'eb', 'type': 'Birth', 'date': {'year': 1820}},
                  {'handle': 'dw', 'type': {'string': 'Death'}, 'date': {'year': 1851}},
                  {'handle': 'dd', 'type': 'Death', 'date': {'year': 1880}}]
        for witness in ('Witness', {'string': 'Witness'}):
            p = dict(person('I1', 'Ana', 'Fota', 'h1'),
                     event_ref_list=[{'ref': 'ew', 'role': witness},
                                     {'ref': 'eb', 'role': 'Primary' if witness == 'Witness' else {'string': 'Primary'}},
                                     {'ref': 'dw', 'role': witness}, {'ref': 'dd'}])
            t = g.Tree([p], [], [], events)
            self.assertEqual((t.birth_year(p), t.death_year(p)), (1820, 1880))
            self.assertEqual(g.judge(t, {'name': 'Ana Fota', 'year': 1850})['verdict'], 'conflict')

    def test_a_named_baptism_year_checks_the_age_against_the_stored_birth(self):
        people = [person('I1', 'Ana', 'Fota', 'h1', birth='1850-03-02', death='1899-01-01')]
        c = {'name': 'Ana Fota', 'year': 1853, 'year_kind': 'baptism', 'age_at_death': 49}
        self.assertNotEqual(g.judge(g.Tree(people), c)['verdict'], 'conflict')
        self.assertNotEqual(g.judge(g.Tree(people), dict(c, death_year=1899))['verdict'], 'conflict')
        r = g.judge(g.Tree(people), dict(c, age_at_death=40))
        self.assertEqual(r['verdict'], 'conflict')
        self.assertIn('a 1850 birth implies 49', r['why'])

    def test_age_conflict_cannot_be_tested_without_data(self):
        self.assertIsNone(g.age_conflict(None, 1899, 40))
        self.assertIsNone(g.age_conflict(1850, 1899, 'cuarenta'))
        self.assertIsNotNone(g.age_conflict(1847, 1899, 40))

    def test_report_always_warns_about_visibility(self):
        rep = g.run(tree(), [{'name': 'Clara Ortiz'}])
        self.assertIn('warning', rep['visibility'])
        self.assertEqual(rep['visibility']['people_seen'], 5)

    def test_a_stored_surname_prefix_is_part_of_the_name(self):
        p = {'gramps_id': 'I1', 'handle': 'h1',
             'primary_name': {'first_name': 'Luis', 'surname_list': [{'surname': 'Fota'}]},
             'alternate_names': [{'first_name': 'Luis', 'surname_list': [{'prefix': 'La', 'surname': 'Fota'}]}]}
        self.assertEqual(g.judge(g.Tree([p]), {'name': 'Luis La Fota'})['verdict'], 'possible')
        q = {'gramps_id': 'I2', 'handle': 'h2',
             'primary_name': {'first_name': 'Eva', 'surname_list': [{'prefix': 'de', 'surname': 'Soler'}]}}
        self.assertEqual(g.judge(g.Tree([q]), {'name': 'Eva de Soler'})['verdict'], 'possible')

    def test_a_stored_date_range_or_estimate_is_no_exact_birth_year(self):
        for date in ({'modifier': 4, 'dateval': [0, 0, 1850, False, 0, 0, 1860, False]},
                     {'modifier': 3, 'dateval': [0, 0, 1850, False]}, {'quality': 1, 'dateval': [0, 0, 1850, False]}):
            p = dict(person('I1', 'Ana', 'Fota', 'h1'), event_ref_list=[{'ref': 'eb'}])
            t = g.Tree([p], [], [], [{'handle': 'eb', 'type': 'Birth', 'date': date}])
            self.assertIsNone(t.birth_year(p))
            self.assertNotEqual(g.judge(t, {'name': 'Ana Fota', 'year': 1858})['verdict'], 'conflict')
        p = dict(person('I1', 'Ana', 'Fota', 'h1'), event_ref_list=[{'ref': 'eb'}])
        t = g.Tree([p], [], [], [{'handle': 'eb', 'type': 'Birth', 'date': {'modifier': 0, 'dateval': [0, 0, 1850, False]}}])
        self.assertEqual(t.birth_year(p), 1850)
        self.assertEqual(g.judge(t, {'name': 'Ana Fota', 'year': 1858})['verdict'], 'conflict')
        for text in ('between 1850 and 1860', 'abt 1850', 'est 1850', '1850-1860'):
            q = person('I1', 'Ana', 'Fota', 'h1', birth=text)
            self.assertIsNone(g.Tree([q]).birth_year(q), text)
        self.assertEqual(g.Tree([PEOPLE[0]]).birth_year(PEOPLE[0]), 1850)

    def test_the_age_check_names_the_candidate_event_kind(self):
        people = [person('I1', 'Ana', 'Fota', 'h1', death='1899-01-01')]
        r = g.judge(g.Tree(people), {'name': 'Ana Fota', 'year': 1850, 'year_kind': 'birth', 'age_at_death': 40})
        self.assertIn('a 1850 birth implies 49', r['why'])
        r = g.judge(g.Tree(people), {'name': 'Ana Fota', 'year': 1850, 'age_at_death': 40})
        self.assertIn('a 1850 baptism implies 49', r['why'])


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

    def test_cli_rejects_invalid_dumps_with_exit_two(self):
        import contextlib, io, tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'tree.json'
            for body in (b'{"objects":{"people":[]}}', b'{"objects":{"people":[{}]}}', b'\x1f\x8b'):
                path.write_bytes(body)
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                    g.main(['--dump', str(path), '--candidates', str(path)])
                self.assertEqual(err.exception.code, 2)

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

    def test_a_saved_baptism_year_is_not_a_birth_conflict(self):
        people = [person('I1', 'Ana', 'Fota', 'h1', birth='1800-01-01'), person('I2', 'Luis', 'Fota', 'h2'),
                  person('I3', 'Rosa', 'Tolle', 'h3')]
        t = g.Tree(people, [{'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3',
                             'child_ref_list': [{'ref': 'h1'}]}])
        row = dict(self.row('Ana Fota', '1810', 'Luis Fota', 'Rosa Tolle'), year_kinds='baptism')
        r = g.judge_person(t, row)
        self.assertEqual((r['answer'], r['verdict']), ('known', 'present'))
        self.assertIn('approximation, not a birth contradiction', r['why'])
        for kinds in ('', 'birth', 'birth / baptism', 'baptism / birth'):
            self.assertEqual(g.judge_person(t, dict(row, year_kinds=kinds))['verdict'], 'conflict', kinds)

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


class BatchNameLookup(unittest.TestCase):
    CANDS = [{'name': 'Otro Nombre', 'ark': 'https://x/ark:/61903/1:1:ABCD-1234'}, {'name': ''}, {'name': 'Luis Fota'},
             {'name': 'Fota, Ana', 'father': 'Luis Fota', 'mother': 'Rosa Tolle'}, {'name': 'Desconocida'}]

    def test_a_batch_folds_each_stored_name_once_and_answers_as_one_by_one(self):
        t = tree()
        expected = [g.judge(t, c) for c in self.CANDS]
        self.assertEqual([r['verdict'] for r in expected], ['present', 'possible', 'possible', 'present', 'new'])
        with patch.object(g, '_full_keys', wraps=g._full_keys) as keys:
            self.assertEqual(g.run(t, self.CANDS[:2])['results'], expected[:2])
            self.assertEqual(keys.call_count, 0, 'no candidate needed a name comparison')
            self.assertEqual(g.run(t, self.CANDS)['results'], expected)
            self.assertEqual(keys.call_count, len(t.people))

    def test_a_new_batch_sees_a_changed_tree(self):
        t = g.Tree([dict(p) for p in PEOPLE], FAMS, CITS)
        self.assertEqual(g.run(t, [{'name': 'Luis Fota'}])['results'][0]['refs'], ['I2', 'I5'])
        t.people[1]['name_given'] = 'Otro'
        self.assertEqual(g.run(t, [{'name': 'Luis Fota'}])['results'][0]['refs'], ['I5'])

    def test_people_come_once_each_and_in_tree_order(self):
        both = dict(person('I7', 'Ana', 'Fota', 'h7'), alternate_names=[{'first_name': 'Fota', 'surname_list': [{'surname': 'Ana'}]}])
        people = [person('I9', 'Fota', 'Ana', 'h9'), both, person('I8', 'Ana', 'Fota', 'h8'), person('I6', 'Fota', 'Ana', 'h6')]
        hits = g.name_lookup(g.Tree(people))(g._cand_keys('Fota, Ana'))
        self.assertEqual([p['gramps_id'] for p in hits], ['I9', 'I7', 'I8', 'I6'])


if __name__ == '__main__':
    unittest.main()
