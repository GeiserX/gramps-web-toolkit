"""gwt-dupes on an invented tree. Pol Quarvan is entered twice (I1 and I10, each with his own Ana Delmor and a daughter Eva
Brenta); the other people are the cases that must NOT be listed."""
import contextlib, io, json, os, tempfile, unittest
import gwt_dupes as D


def ev(handle, kind, year=None):
    date = {'year': year, 'dateval': [1, 1, year, False]} if year else {}
    return {'handle': handle, 'type': kind, 'date': date}


def person(n, first, surname, birth, death=True, parents=(), families=()):
    refs = []
    if birth:
        refs.append({'ref': f'b{n}'})
    if death:
        refs.append({'ref': f'd{n}'})
    return {'gramps_id': f'I{n}', 'handle': f'p{n}', 'event_ref_list': refs, 'parent_family_list': list(parents),
            'family_list': list(families), 'primary_name': {'first_name': first, 'surname_list': [{'surname': surname}]}}


def fam(handle, father, mother, kids=()):
    return {'handle': handle, 'father_handle': f'p{father}' if father else None, 'mother_handle': f'p{mother}' if mother else None,
            'child_ref_list': [{'ref': f'p{k}'} for k in kids], 'event_ref_list': []}


def tree(extra_people=(), extra_fams=(), extra_events=()):
    people = [
        person(1, 'Pol', 'Quarvan', 1700, families=['f1']), person(2, 'Ana', 'Delmor', 1705, families=['f1']),
        person(3, 'Eva', 'Brenta', 1730, parents=['f1']),
        person(10, 'Pol', 'Quarvan', 1702, families=['f10']), person(11, 'Ana', 'Delmor', 1706, families=['f10']),
        person(12, 'Eva', 'Brenta', 1731, parents=['f10']),
    ] + list(extra_people)
    fams = [fam('f1', 1, 2, [3]), fam('f10', 10, 11, [12])] + list(extra_fams)
    events = []
    for p in people:
        for ref in p['event_ref_list']:
            kind = 'Birth' if ref['ref'].startswith('b') else 'Death'
            n = int(ref['ref'][1:])
            base = BIRTHS.get(n, 1700 + n)
            year = base if kind == 'Birth' else (base + 60 if base else 1790)
            events.append(ev(ref['ref'], kind, year))
    BIRTHS.clear()
    return {'objects': {'people': people, 'families': fams, 'events': events}}


BIRTHS = {}


def births(**kw):
    BIRTHS.update({int(k[1:]): v for k, v in kw.items()})


def setup_births():
    births(p1=1700, p2=1705, p3=1730, p10=1702, p11=1706, p12=1731)


def run(data, *extra):
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'dump.json')
    with open(path, 'w', encoding='utf-8') as fh:
        json.dump(data, fh)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = D.main(['--dump', path, '--json', *extra])
    return code, (json.loads(out.getvalue()) if out.getvalue().strip() else None), err.getvalue()


def build(extra_people=(), extra_fams=(), **b):
    setup_births()
    births(**b)
    return tree(extra_people, extra_fams)


class Dupes(unittest.TestCase):
    def test_the_same_man_entered_twice_is_a_pair_through_spouse_and_child(self):
        code, rows, _ = run(build())
        self.assertEqual(code, 0)
        self.assertEqual(rows[0], {'id_a': 'I1', 'id_b': 'I10', 'year_a': 1700, 'year_b': 1702, 'links': 'spouse,child'})
        self.assertIn({'I2', 'I11'}, [{r['id_a'], r['id_b']} for r in rows])

    def test_the_text_output_has_ids_only_and_a_header(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'dump.json')
        with open(path, 'w') as fh:
            json.dump(build(), fh)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = D.main(['--dump', path])
        lines = out.getvalue().splitlines()
        self.assertEqual((code, lines[0]), (0, 'id_a\tid_b\tyear_a\tyear_b\tlinks'))
        self.assertNotIn('Quarvan', out.getvalue())
        self.assertNotIn('Pol', out.getvalue())
        self.assertIn('candidate pair(s)', err.getvalue())

    def test_a_gap_of_more_than_the_years_option_is_not_a_pair(self):
        code, rows, _ = run(build(p10=1710))
        self.assertEqual([r for r in (rows or []) if (r['id_a'], r['id_b']) == ('I1', 'I10')], [])
        code, rows, _ = run(build(p10=1710), '--years', '10')
        self.assertIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows])

    def test_the_gap_of_exactly_the_option_still_counts(self):
        _, rows, _ = run(build(p10=1703))
        self.assertIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows])

    def test_brothers_with_the_same_name_in_one_family_are_not_a_pair(self):
        kids = [person(20, 'Juan', 'Ostrel', 1750, parents=['f2'], families=['f20']), person(21, 'Juan', 'Ostrel', 1751, parents=['f2'], families=['f21']),
                person(22, 'Rosa', 'Lumara', 1752), person(23, 'Rosa', 'Lumara', 1753)]
        _, rows, _ = run(build(kids, [fam('f2', 30, 31, [20, 21]), fam('f20', 20, 22), fam('f21', 21, 23)]))
        self.assertNotIn(('I20', 'I21'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_links_ignores_two_people_who_are_in_the_same_parent_family(self):
        t = D.sib.Tree(build([person(20, 'Juan', 'Ostrel', 1750, parents=['f2']), person(21, 'Juan', 'Ostrel', 1751, parents=['f2'])],
                             [fam('f2', 10, 11, [20, 21])])['objects'])
        self.assertEqual(D.links(t, 'I20', 'I21'), [])

    def test_children_with_the_same_name_but_five_years_apart_are_not_the_same_child(self):
        _, rows, _ = run(build(p12=1735))
        self.assertEqual([r['links'] for r in rows if (r['id_a'], r['id_b']) == ('I1', 'I10')], ['spouse'])

    def test_the_same_first_name_with_another_surname_is_not_a_pair(self):
        extra = [person(70, 'Pol', 'Ostrel', 1701, families=['f70'])]
        _, rows, _ = run(build(extra, [fam('f70', 70, 2)], p70=1701))
        ids = {r['id_a'] for r in rows} | {r['id_b'] for r in rows}
        self.assertNotIn('I70', ids)

    def test_a_father_and_son_with_the_same_name_and_no_link_are_not_a_pair(self):
        extra = [person(40, 'Luis', 'Tenvik', 1700), person(41, 'Luis', 'Tenvik', 1730)]
        code, rows, _ = run(build(extra))
        self.assertNotIn(('I40', 'I41'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_two_people_with_the_same_name_and_year_but_no_link_are_not_a_pair(self):
        extra = [person(40, 'Luis', 'Tenvik', 1700), person(41, 'Luis', 'Tenvik', 1701)]
        _, rows, _ = run(build(extra))
        self.assertNotIn(('I40', 'I41'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_a_different_first_name_or_surname_is_not_a_pair(self):
        extra = [person(40, 'Luis', 'Tenvik', 1700, families=['f40']), person(41, 'Pedro', 'Tenvik', 1701, families=['f41']),
                 person(42, 'Ana', 'Delmor', 1706, families=['f40'])]
        fams = [fam('f40', 40, 42), fam('f41', 41, 42)]
        _, rows, _ = run(build(extra, fams))
        self.assertNotIn(('I40', 'I41'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_the_same_spouse_id_is_a_link_and_so_is_the_same_father_in_two_families(self):
        extra = [person(50, 'Eva', 'Harlo', 1740, parents=['f50']), person(51, 'Eva', 'Harlo', 1741, parents=['f51']),
                 person(52, 'Luis', 'Fiveo', 1710), person(53, 'Rosa', 'Lumara', 1712), person(54, 'Rosa', 'Lumara', 1713)]
        fams = [fam('f50', 52, 53, [50]), fam('f51', 52, 54, [51])]
        _, rows, _ = run(build(extra, fams))
        pair = [r for r in rows if (r['id_a'], r['id_b']) == ('I50', 'I51')]
        self.assertEqual([r['links'] for r in pair], ['parents'])

    def test_a_missing_year_needs_two_links(self):
        _, rows, _ = run(build(p10=None))
        pair = [r for r in rows if (r['id_a'], r['id_b']) == ('I1', 'I10')]
        self.assertEqual(len(pair), 1)
        self.assertEqual(pair[0]['year_b'], None)
        # one link only: the daughter of I10 is dropped, so the pair has the spouse link alone and is not listed
        data = build(p10=None)
        data['objects']['families'][1]['child_ref_list'] = []
        _, rows, _ = run(data)
        self.assertNotIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_a_living_person_is_never_listed(self):
        extra = [person(60, 'Eva', 'Brenta', 1950, death=False, families=['f60']), person(61, 'Eva', 'Brenta', 1951, death=False, families=['f61'])]
        data = build(extra, [fam('f60', 1, 60), fam('f61', 10, 61)], p60=1950, p61=1951)
        _, rows, _ = run(data)
        ids = {r['id_a'] for r in rows} | {r['id_b'] for r in rows}
        self.assertFalse(ids & {'I60', 'I61'})

    def test_a_person_with_no_events_is_never_listed(self):
        extra = [person(60, 'Pol', 'Quarvan', None, death=False, families=['f1'])]
        _, rows, _ = run(build(extra))
        ids = {r['id_a'] for r in rows} | {r['id_b'] for r in rows}
        self.assertNotIn('I60', ids)

    def test_names_are_compared_without_case_or_accents(self):
        data = build()
        data['objects']['people'][3]['primary_name'] = {'first_name': 'P\u00d3L', 'surname_list': [{'surname': 'quarv\u00e1n'}]}
        _, rows, _ = run(data)
        self.assertIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows])

    def test_only_the_first_surname_counts_and_particles_are_dropped(self):
        data = build()
        data['objects']['people'][3]['primary_name'] = {'first_name': 'Pol', 'surname_list': [{'surname': 'de Quarvan'}, {'surname': 'Ostrel'}]}
        _, rows, _ = run(data)
        self.assertIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows])
        data['objects']['people'][3]['primary_name'] = {'first_name': 'Pol', 'surname_list': [{'surname': 'Ostrel'}, {'surname': 'Quarvan'}]}
        _, rows, _ = run(data)
        self.assertNotIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_nothing_to_list_exits_1_and_a_bad_file_exits_2(self):
        data = build()
        data['objects']['families'][1]['child_ref_list'] = []
        data['objects']['families'][1]['mother_handle'] = None
        data['objects']['people'][4]['primary_name'] = {'first_name': 'Rosa', 'surname_list': [{'surname': 'Lumara'}]}
        code, rows, _ = run(data)
        self.assertEqual(code, 1)
        self.assertEqual(run({'objects': {}})[0], 2)
        self.assertEqual(run(build(), '--years', '-1')[0], 2)

    def test_a_person_with_no_usable_name_is_skipped(self):
        data = build()
        data['objects']['people'][3]['primary_name'] = {}
        _, rows, _ = run(data)
        self.assertNotIn(('I1', 'I10'), [(r['id_a'], r['id_b']) for r in rows or []])

    def test_malformed_event_date_exits_2_without_traceback(self):
        data = build()
        data['objects']['events'][0]['date'] = '1700'
        code, rows, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(rows)
        self.assertIn('invalid date', err)
        self.assertNotIn('Traceback', err)

    def test_malformed_event_dateval_exits_2(self):
        data = build()
        data['objects']['events'][0]['date'] = {'dateval': '1700'}
        code, rows, err = run(data)
        self.assertEqual(code, 2)
        self.assertIsNone(rows)
        self.assertIn('invalid dateval', err)


if __name__ == '__main__':
    unittest.main()
