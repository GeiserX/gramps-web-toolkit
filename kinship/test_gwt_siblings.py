"""gwt-siblings on an invented tree: I1 (blocked) has parents' family F1 with children I1, I2, I3, I4 (I4 living)."""
import contextlib, io, json, os, tempfile, unittest
import gwt_siblings as S


def ev(handle, kind, year=None):
    date = {'year': year, 'dateval': [1, 1, year, False]} if year else {}
    return {'handle': handle, 'type': kind, 'date': date}


def person(n, events=(), parents=(), families=()):
    return {'gramps_id': f'I{n}', 'handle': f'p{n}', 'event_ref_list': [{'ref': e} for e in events],
            'parent_family_list': list(parents), 'family_list': list(families)}


def tree():
    people = [
        person(1, ['e1'], parents=['f1']),                                   # blocked, born 1780
        person(2, ['e2'], parents=['f1']),                                   # sibling, born 1783, no wedding, no death
        person(3, ['e3', 'e3d', 'e3b'], parents=['f1'], families=['f3']),    # sibling, married, dead
        person(4, ['e4'], parents=['f1']),                                   # living (born 1950)
        person(5, ['e5'], families=['f5']),                                  # candidate sibling, born 1790, married later
        person(6, ['e6'], parents=['f3']),                                   # child of I3 with no baptism
        person(7, ['e7', 'e7b'], parents=['f3']),                            # child of I3 with a baptism
        person(8, ['e8'], parents=['f3']),                                   # a living child (born 1960): never listed
    ]
    families = [
        {'handle': 'f1', 'child_ref_list': [{'ref': f'p{i}'} for i in (1, 2, 3, 4)], 'event_ref_list': []},
        {'handle': 'f3', 'child_ref_list': [{'ref': 'p6'}, {'ref': 'p7'}, {'ref': 'p8'}], 'event_ref_list': [{'ref': 'ew3'}]},
        {'handle': 'f5', 'child_ref_list': [], 'event_ref_list': []},
    ]
    events = [ev('e1', 'Birth', 1780), ev('e2', 'Birth', 1783), ev('e3', 'Birth', 1785), ev('e3d', 'Death', 1840),
              ev('e3b', 'Burial', 1840), ev('e4', 'Birth', 1950), ev('e5', 'Birth', 1790), ev('e6', 'Birth', 1815),
              ev('e7', 'Birth', 1818), ev('e7b', 'Baptism', 1818), ev('ew3', 'Marriage', 1810), ev('e8', 'Birth', 1960)]
    return {'objects': {'people': people, 'families': families, 'events': events}}


BOOKS = ('book\tfirst_year\tlast_year\ttipo\tplace\tkind\tacceso\n'
         'M1\t1790\t1850\tmatrimonios\tVillaverde\timagen\tabierto\n'
         'M2\t1700\t1789\tmatrimonios\tVillaverde\timagen\tabierto\n'
         'MR\t1790\t1850\tMatrimonios\tVillaverde\timagen\trestringido\n'
         'D1\t1790\t1900\tdefunciones\tVillaverde\tindice\tabierto\n'
         'B1\t1790\t1850\tbautismos\tVillaverde\timagen\tabierto\n'
         'B2\t1900\t1999\tbautismos\tVillaverde\timagen\tabierto\n'
         'MX\t1790\t1850\tmatrimonios\tOtherplace\timagen\tabierto\n'
         'MU\t1795\t1850\tmatrimonios\tVillaverde\timagen\tsin comprobar\n')


class Siblings(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.dump = self.write('dump.json', json.dumps(tree()))
        self.books = self.write('books.tsv', BOOKS)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def run_cli(self, *extra, person='I1'):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = S.main(['--dump', self.dump, '--person', person, '--books', self.books, '--json', *extra])
        return code, out.getvalue(), err.getvalue()

    def data(self, *extra, **kw):
        code, out, _ = self.run_cli(*extra, **kw)
        return code, json.loads(out)

    def test_siblings_come_from_the_parent_family_and_skip_the_living_and_the_person(self):
        _, d = self.data()
        self.assertEqual(d['siblings'], ['I2', 'I3'])

    def test_a_candidate_sibling_is_added_once(self):
        cand = self.write('c.tsv', 'person\tnote\nI5\tsame surname\nI5\tagain\nI2\tdup\nX9\tunknown id\nI1\tself\n')
        _, d = self.data('--candidates', cand)
        self.assertEqual(d['siblings'], ['I2', 'I3', 'I5'])

    def test_the_wedding_of_an_unmarried_sibling_is_looked_for_in_the_years_after_birth(self):
        _, d = self.data()
        rows = [r for r in d['queue'] if r['sibling'] == 'I2' and r['need'] == 'matrimonios']
        self.assertEqual(sorted(r['book'] for r in rows), ['M1', 'MX'])  # M2 ends in 1789: the window is 1799-1828
        self.assertEqual(rows[0]['window'], [1799, 1828])

    def test_a_married_sibling_has_no_wedding_to_look_for_but_a_missing_child_baptism(self):
        _, d = self.data()
        self.assertFalse([r for r in d['queue'] if r['sibling'] == 'I3' and r['need'] == 'matrimonios'])
        kids = [r for r in d['queue'] if r['need'] == 'bautismos']
        self.assertEqual([(r['subject'], r['window']) for r in kids], [('I6', [1814, 1816])])

    def test_a_marriage_whose_type_is_an_object_is_still_a_wedding(self):
        data = tree()
        data['objects']['events'][-2]['type'] = {'string': 'Marriage'}   # ew3, the wedding of I3 in 1810
        data['objects']['people'][2]['event_ref_list'] = [{'ref': 'e3'}]  # I3 now has no death
        self.dump = self.write('dump.json', json.dumps(data))
        _, d = self.data()
        rows = [r for r in d['queue'] if r['sibling'] == 'I3']
        self.assertFalse([r for r in rows if r['need'] == 'matrimonios'])
        self.assertEqual({tuple(r['window']) for r in rows if r['need'] == 'defunciones'}, {(1810, 1875)})

    def test_a_dead_sibling_needs_no_death_act(self):
        _, d = self.data()
        self.assertFalse([r for r in d['queue'] if r['sibling'] == 'I3' and r['need'] == 'defunciones'])
        dead = [r for r in d['queue'] if r['sibling'] == 'I2' and r['need'] == 'defunciones']
        self.assertEqual(dead[0]['window'], [1783, 1873])

    def test_restricted_and_unknown_books_are_listed_apart_never_in_the_queue(self):
        _, d = self.data()
        self.assertNotIn('MR', [r['book'] for r in d['queue']])
        self.assertNotIn('MU', [r['book'] for r in d['queue']])
        self.assertEqual(sorted({r['book'] for r in d['restricted']}), ['MR', 'MU'])

    def test_access_labels_and_inverted_spans(self):
        self.books = self.write('access.tsv', BOOKS.replace('abierto', 'abierto?'))
        self.assertEqual(self.data()[0], 1)
        self.books = self.write('access.tsv', BOOKS.replace('abierto', 'abierto (indice e imagen)'))
        self.assertEqual(self.data()[0], 0)
        self.books = self.write('access.tsv', BOOKS.replace('1790\t1850', '1850\t1790'))
        self.assertEqual(self.run_cli()[0], 2)

    def test_order_is_weddings_then_deaths_then_baptisms_narrowest_first(self):
        _, d = self.data()
        needs = [r['need'] for r in d['queue']]
        self.assertEqual(needs, sorted(needs, key=S.NEEDS.index))

    def test_the_place_filter_drops_other_places_but_keeps_books_with_no_place(self):
        _, d = self.data()
        self.assertIn('MX', [r['book'] for r in d['queue']])
        _, d = self.data('--place', 'villaverde')
        self.assertNotIn('MX', [r['book'] for r in d['queue']])
        self.books = self.write('b2.tsv', BOOKS + 'NP\t1790\t1850\tmatrimonios\t\timagen\tabierto\n')
        _, d = self.data('--place', 'Villaverde')
        self.assertIn('NP', [r['book'] for r in d['queue']])

    def test_exit_1_when_no_open_book_helps_and_2_on_bad_input(self):
        self.books = self.write('only.tsv', 'book\tfirst_year\tlast_year\ttipo\tacceso\nZ\t1500\t1600\tmatrimonios\tabierto\n')
        self.assertEqual(self.run_cli()[0], 1)
        self.books = self.write('bad.tsv', 'book\tfirst_year\tlast_year\ttipo\nZ\tx\t1600\tmatrimonios\n')
        self.assertEqual(self.run_cli()[0], 2)
        self.books = self.write('bad2.tsv', 'book\tfirst_year\tlast_year\ttipo\nZ\t1\t2\tbodas\n')
        self.assertEqual(self.run_cli()[0], 2)
        self.books = self.write('ok.tsv', BOOKS)
        self.assertEqual(self.run_cli(person='I99')[0], 2)
        self.dump = self.write('nodump.json', '{"objects": {}}')
        self.assertEqual(self.run_cli()[0], 2)

    def test_the_text_output_has_ids_only_a_header_and_the_unreadable_books_as_comments(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = S.main(['--dump', self.dump, '--person', 'I1', '--books', self.books])
        lines = out.getvalue().splitlines()
        self.assertEqual((code, lines[0]), (0, 'sibling\tneed\tsubject\tyears\tbook\tkind\taccess'))
        self.assertTrue(any(l.startswith('# cannot be read: ') for l in lines))
        self.assertTrue(any(l.startswith('# not proven open: ') for l in lines))
        self.assertTrue(any(l.startswith('# cannot be read: ') and '\tMR\t' in l for l in lines))
        self.assertTrue(any(l.startswith('# not proven open: ') and '\tMU\t' in l for l in lines))
        self.assertIn('2 sibling(s) considered', err.getvalue())

    def test_living_means_born_1900_or_later_with_no_death_or_burial(self):
        t = S.Tree(tree()['objects'])
        self.assertTrue(t.living(t.people['I4']))
        self.assertFalse(t.living(t.people['I3']))
        self.assertFalse(t.living(t.people['I1']))
        redacted = {'gramps_id': 'IR', 'handle': 'pr', 'event_ref_list': []}
        self.assertTrue(t.living(redacted))
        priv = {'gramps_id': 'IP', 'handle': 'pp', 'event_ref_list': [{'ref': 'ep'}], 'private': True}
        t.events['ep'] = ev('ep', 'Birth', 1950)
        self.assertTrue(t.living(priv))
        t.events['ep'] = ev('ep', 'Birth', 1850)
        self.assertFalse(t.living(priv))
        t.events['ep'] = ev('ep', 'Death', 1950)
        self.assertFalse(t.living(priv))
        t.events['ep'] = ev('ep', 'Marriage', 1800)  # private, no birth and no death: may be anyone
        self.assertTrue(t.living(priv))
        del priv['private']
        self.assertFalse(t.living(priv))

    def test_only_personal_events_establish_age_or_death(self):
        t = S.Tree(tree()['objects'])
        child = t.people['I4']
        child['event_ref_list'].extend([{'ref': 'e3d', 'role': {'string': 'Witness'}},
                                        {'ref': 'e1', 'role': 'Godparent'}])
        self.assertTrue(t.living(child))
        self.assertEqual(t.birth_year(child), 1950)
        child['event_ref_list'] = [{'ref': 'missing'}, {'ref': 'recent'}]
        t.events['recent'] = ev('recent', 'Census', 2020)
        self.assertTrue(t.living(child))
        t.events['recent'] = ev('recent', {'string': 'Death'})
        self.assertFalse(t.living(child))

    def test_ambiguous_dates_cannot_establish_a_birth_before_1900(self):
        t = S.Tree(tree()['objects'])
        child = t.people['I4']
        for date in ({'modifier': 2, 'dateval': [0, 0, 1890, False]},
                     {'modifier': 4, 'dateval': [0, 0, 1870, False, 0, 0, 1900, False]},
                     {'dateval': [0, 0]}):
            t.events['e4']['date'] = date
            self.assertTrue(t.living(child))
        t.events['e4']['date'] = {'year': 1890}
        self.assertFalse(t.living(child))

    def test_a_recent_birth_with_no_last_year_outweighs_an_older_event(self):
        t = S.Tree(tree()['objects'])
        child = t.people['I4']
        child['event_ref_list'].append({'ref': 'old'})
        t.events['old'] = ev('old', 'Census', 1850)  # linked to the wrong person
        for date in ({'modifier': 7, 'dateval': [0, 0, 1950, False]},
                     {'modifier': 2, 'dateval': [0, 0, 1950, False]},
                     {'modifier': 4, 'dateval': [0, 0, 1950, False, 0, 0, 0, False]}):
            t.events['e4']['date'] = date
            self.assertTrue(t.living(child))
            self.assertNotIn('I4', S.queue(t, 'I1', [])[2])
        t.events['e4']['date'] = {'modifier': 7, 'dateval': [0, 0, 1840, False]}
        self.assertFalse(t.living(child))

    def test_a_redacted_or_private_person_is_skipped_as_sibling_and_as_child(self):
        t = tree()['objects']
        t['people'].append({'gramps_id': 'I9', 'handle': 'p9', 'event_ref_list': [],
                            'parent_family_list': ['f1'], 'family_list': []})
        t['people'].append({'gramps_id': 'I10', 'handle': 'p10', 'event_ref_list': [],
                            'parent_family_list': ['f3'], 'family_list': []})
        t['people'].append({'gramps_id': 'I11', 'handle': 'p11', 'event_ref_list': [{'ref': 'e11'}],
                            'parent_family_list': ['f1'], 'family_list': [], 'private': True})
        t['events'].append(ev('e11', 'Birth', 1950))
        t['families'][0]['child_ref_list'] += [{'ref': 'p9'}, {'ref': 'p11'}]
        t['families'][1]['child_ref_list'].append({'ref': 'p10'})
        dump = self.write('dump2.json', json.dumps({'objects': t}))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            S.main(['--dump', dump, '--person', 'I1', '--books', self.books, '--json'])
        d = json.loads(out.getvalue())
        self.assertEqual(d['siblings'], ['I2', 'I3'])
        self.assertNotIn('I10', [r['subject'] for r in d['queue']])


if __name__ == '__main__':
    unittest.main()


def test_blocked_with_max_gen_below_one_is_refused(tmp_path):
    dump = tmp_path / 't.json'
    dump.write_text(json.dumps({'objects': {
        'people': [{'handle': 'a', 'gramps_id': 'I0001',
                    'primary_name': {'first_name': 'Ana', 'surname_list': [{'surname': 'Quirell'}]}}],
        'families': [], 'events': [], 'places': []}}))
    books = tmp_path / 'b.tsv'
    books.write_text('book\tplace\tfirst_year\tlast_year\n')
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = S.main(['--dump', str(dump), '--books', str(books), '--blocked', '--max-gen', '0'])
    assert code == 2
    assert '--max-gen must be at least 1' in err.getvalue()
