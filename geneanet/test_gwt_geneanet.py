import json, os, time, unittest, tempfile, io, contextlib
from unittest.mock import patch

import gwt_geneanet as g

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
rd = lambda n: open(os.path.join(FX, n), encoding='utf-8').read()

# Invented tree: Basile Rouvel (b. 1880) son of Armand Rouvel and Odile Tessier; Albane Duperray has no parents.
PEOPLE = [
    {'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Basile Ormond', 'name_surname': 'Rouvel', 'birth': {'date': '1880-01-02'}},
    {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Armand', 'name_surname': 'Rouvel'},
    {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Odile', 'name_surname': 'Tessier'},
    {'gramps_id': 'I4', 'handle': 'h4', 'name_given': 'Albane', 'name_surname': 'Duperray', 'birth': {'date': '1885-05-05', 'place': 'Villeneuve'}},
    {'gramps_id': 'I5', 'handle': 'h5', 'name_given': 'Jean Auguste', 'name_surname': 'Arnoux'},
    {'gramps_id': 'I6', 'handle': 'h6', 'name_given': 'Jean', 'name_surname': 'Arnoux'},
    {'gramps_id': 'I7', 'handle': 'h7', 'name_given': 'Zoe', 'name_surname': 'Other', 'private': True},
]
FAMS = [{'gramps_id': 'F1', 'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]},
        {'gramps_id': 'F2', 'handle': 'f2', 'father_handle': 'h6', 'mother_handle': None, 'child_ref_list': [{'ref': 'h5'}]}]


def dump(path, cits=()):
    json.dump({'tree': 't', 'objects': {'people': PEOPLE, 'families': FAMS, 'citations': list(cits)}}, open(path, 'w'))
    return g.Live(path)


class SnapshotAge(unittest.TestCase):
    @staticmethod
    def _live(started=None, age_s=None):
        path = os.path.join(tempfile.mkdtemp(), 'd.json')
        body = {'tree': 't', 'objects': {'people': PEOPLE, 'families': FAMS, 'citations': []}}
        if started is not None:
            body['read_started'] = started
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(body, f)
        if age_s is not None:
            os.utime(path, (time.time() - age_s, time.time() - age_s))
        return g.Live(path)

    def test_a_snapshot_with_a_read_time_is_aged_from_it(self):
        out = g.snapshot_age(self._live(started=1000.0), 24, now=1000.0 + 5 * 3600)
        self.assertEqual((out['snapshot_age_hours'], out['snapshot_age_from'], out['stale']), (5.0, 'read_started', False))
        self.assertNotIn('snapshot_warning', out)

    def test_an_old_snapshot_is_stale_and_says_how_old(self):
        out = g.snapshot_age(self._live(started=1000.0), 24, now=1000.0 + 72 * 3600)
        self.assertTrue(out['stale'])
        self.assertIn('72.0 hours old', out['snapshot_warning'])

    def test_the_limit_is_exclusive_at_the_hour(self):
        self.assertFalse(g.snapshot_age(self._live(started=1000.0), 24, now=1000.0 + 24 * 3600)['stale'])

    def test_a_dump_without_a_read_time_is_aged_from_the_file_date(self):
        out = g.snapshot_age(self._live(age_s=48 * 3600), 24)
        self.assertEqual((out['snapshot_age_from'], out['stale']), ('file date', True))
        self.assertAlmostEqual(out['snapshot_age_hours'], 48.0, delta=0.2)

    def test_match_prints_the_age_and_warns_on_stderr_when_stale(self):
        live = self._live(age_s=100 * 3600)
        records = os.path.join(tempfile.mkdtemp(), 'r.jsonl')
        with open(records, 'w', encoding='utf-8') as f:
            f.write('')
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = g.main(['match', '--dump', live.path, '--records', records, '--max-age-hours', '24'])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out.getvalue())['visibility']['stale'])
        self.assertIn('hours old', err.getvalue())


class Parse(unittest.TestCase):
    def test_english_marriage(self):
        r = g.parse_record(rd('marriage_en.html'))
        self.assertTrue(r['structured'])
        self.assertEqual((r['kind'], r['date'], r['place'], r['source']), ('M', '1912-09-03', 'Villeneuve/Exemple', '6NUM8/1/012'))
        self.assertEqual(r['record_id'], 'colxxtest01/832441')
        self.assertEqual(r['husband']['name'], 'Basile Ormond Rouvel')
        self.assertEqual(r['wife']['mother'], 'Henriette Valcour')

    def test_dead_parent_marker_is_a_flag_not_a_name(self):
        r = g.parse_record(rd('marriage_en.html'))
        self.assertEqual(r['husband']['father'], 'Armand Rouvel')
        self.assertTrue(r['husband']['father_deceased'])

    def test_french_labels_and_date_format(self):
        r = g.parse_record(rd('marriage_fr.html'))
        self.assertEqual((r['date'], r['place'], r['place_code']), ('1815-01-27', 'Saint-Exemple', '99002'))
        self.assertEqual(r['wife']['father'], 'Jacques Bellefond')

    def test_text_page_reads_like_the_html(self):
        t, h = g.parse_record(rd('marriage_en.txt')), g.parse_record(rd('marriage_en.html'))
        for k in ('record_id', 'date', 'place', 'source', 'husband', 'wife'):
            self.assertEqual(t[k], h[k])
        self.assertEqual(t['url'], 'https://en.geneanet.org/cercles/view/colxxtest01/832441')

    def test_blank_text_field_does_not_take_the_next_label(self):
        text = rd('marriage_en.txt').replace('03-09-1912', '')
        r = g.parse_record(text)
        self.assertEqual(r['date_raw'], '')
        self.assertEqual(r['husband']['name'], 'Basile Ormond Rouvel')

    def test_impossible_dates_keep_the_source_text(self):
        r = g.parse_record(rd('marriage_en.txt').replace('03-09-1912', '29-02-1900'))
        self.assertEqual((r['date'], r['date_raw']), ('', '29-02-1900'))
        self.assertIn('date not read', r['warnings'][0])
        self.assertEqual(g.iso_date('29-02-1904'), '1904-02-29')
        self.assertEqual(g._read_date('31 April 1896')[:2], ('', '31 April 1896'))

    def test_masked_page_yields_no_fields(self):
        r = g.parse_record(rd('marriage_masked.html'))
        self.assertTrue(r['masked'])
        self.assertNotIn('husband', r)

    def test_stars_without_the_flag_are_masked_too(self):
        r = g.parse_record(rd('marriage_masked.html').replace('value="1"', 'value=""'))
        self.assertTrue(r['masked'])

    def test_flag_alone_masks_a_page_with_readable_values(self):
        r = g.parse_record(rd('marriage_en.html').replace('value=""', 'value="1"'))
        self.assertTrue(r['masked'])
        self.assertNotIn('husband', r)

    def test_other_record_types_are_not_guessed(self):
        r = g.parse_record(rd('burial_en.html'))
        self.assertFalse(r['structured'])
        self.assertEqual(r['kind'], 'S')
        self.assertIn('no field map', r['warnings'][0])

    def test_odd_input_does_not_raise(self):
        r = g.parse_record('hello')
        self.assertFalse(r['structured'])
        self.assertTrue(r['warnings'])

    def test_bad_date_is_reported(self):
        r = g.parse_record(rd('marriage_en.html').replace('03-09-1912', '??-09-1912'))
        self.assertEqual(r['date'], '')
        self.assertIn('date not read', r['warnings'][0])


class SinglePerson(unittest.TestCase):
    def test_birth_record(self):
        r = g.parse_record(rd('birth_fr.html'))
        self.assertTrue(r['structured'])
        self.assertEqual((r['event'], r['date'], r['record_id']), ('birth', '1880-07-09', 'colxxtestnai/300'))
        self.assertEqual(r['person'], {'name': 'Basile Ormond Rouvel', 'surname': 'Rouvel', 'father': 'Armand Rouvel', 'mother': 'Odile Tessier'})

    def test_death_record_keeps_spouse_and_note(self):
        r = g.parse_record(rd('death_fr.html'))
        self.assertEqual((r['event'], r['date'], r['note']), ('death', '1945-06-12', '68a'))
        self.assertEqual(r['person']['spouse'], 'Albane Duperray')

    def test_baptism_and_burial_types_are_events(self):
        for t, ev in (('B', 'baptism'), ('S', 'burial')):
            r = g.parse_record(rd('birth_fr.html').replace('\nN\n', '\n' + t + '\n'))
            self.assertEqual(r['event'], ev)

    def test_unknown_type_letter_is_not_guessed(self):
        r = g.parse_record(rd('birth_fr.html').replace('\nN\n', '\nZ\n'))
        self.assertFalse(r['structured'])

    def test_birth_confirms_conflicts_or_is_new(self):
        live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        self.assertEqual(g.judge_record(live, g.parse_record(rd('birth_fr.html')))['verdict'], 'confirms')
        self.assertEqual(g.judge_record(live, g.parse_record(rd('birth_fr.html').replace('1880', '1850')))['verdict'], 'conflict')
        self.assertEqual(g.judge_record(live, g.parse_record(rd('birth_fr.html').replace('\nROUVEL\n', '\nZZQUEUX\n').replace('TESSIER', 'YYQUEUX')))['verdict'], 'new')

    def test_death_year_is_checked_against_the_tree(self):
        people = [dict(p) for p in PEOPLE]
        people[0]['death'] = {'date': '1945-06-12'}
        p = os.path.join(tempfile.mkdtemp(), 'd.json')
        with open(p, 'w') as fh:
            json.dump({'objects': {'people': people, 'families': FAMS}}, fh)
        live = g.Live(p)
        self.assertEqual(g.judge_record(live, g.parse_record(rd('death_fr.html')))['verdict'], 'confirms')
        self.assertEqual(g.judge_record(live, g.parse_record(rd('death_fr.html').replace('1945', '1930')))['verdict'], 'conflict')

    def test_export_row_for_a_death(self):
        r = g.parse_record(rd('death_fr.html'))
        row = g.export_rows([r], [{'record_id': r['record_id'], 'verdict': 'new', 'why': ''}])[0]
        self.assertEqual((row['tipo'], row['esposo'], row['esposa']), ('D', 'Basile Ormond Rouvel', 'Albane Duperray'))


class Match(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_new_when_nobody_is_in_the_tree(self):
        live = dump(os.path.join(self.d, 'd.json'))
        r = g.parse_record(rd('marriage_en.html').replace('ROUVEL', 'ZZQUEUX').replace('DUPERRAY', 'YYQUEUX').replace('TESSIER', 'XXQUEUX'))
        self.assertEqual(g.judge_record(live, r)['verdict'], 'new')

    def test_possible_when_only_the_wife_name_is_there(self):
        live = dump(os.path.join(self.d, 'd.json'))
        r = g.parse_record(rd('marriage_en.html').replace('\nROUVEL\n', '\nZZQUEUX\n').replace('Basile Ormond', 'Xavier'))
        self.assertEqual(g.judge_record(live, r)['verdict'], 'possible')

    def test_confirms_when_a_spouse_has_the_same_parents(self):
        live = dump(os.path.join(self.d, 'd.json'))
        r = g.parse_record(rd('marriage_en.html'))
        v = g.judge_record(live, r)
        self.assertEqual(v['verdict'], 'confirms')
        self.assertEqual(v['people']['husband'], 'present')

    def test_conflict_when_the_spouse_has_other_parents(self):
        live = dump(os.path.join(self.d, 'd.json'))
        r = g.parse_record(rd('marriage_en.html').replace('Armand +', 'Gaston').replace('TESSIER', 'LAMBERT').replace('>Odile<', '>Rose<'))
        v = g.judge_record(live, r)
        self.assertEqual(v['verdict'], 'conflict')

    def test_already_cited_record_confirms(self):
        live = dump(os.path.join(self.d, 'd.json'), [{'gramps_id': 'C1', 'page': 'https://en.geneanet.org/cercles/view/colxxtest01/832441'}])
        v = g.judge_record(live, g.parse_record(rd('marriage_en.html')))
        self.assertEqual((v['verdict'], v['refs']), ('confirms', ['C1']))

    def test_masked_and_unread_are_not_compared(self):
        live = dump(os.path.join(self.d, 'd.json'))
        self.assertEqual(g.judge_record(live, g.parse_record(rd('marriage_masked.html')))['verdict'], 'masked')
        self.assertEqual(g.judge_record(live, g.parse_record(rd('burial_en.html')))['verdict'], 'unread')

    def test_snapshot_file_with_gramps_type_names_is_read(self):
        p = os.path.join(self.d, 's.json.gz')
        import gzip
        with gzip.open(p, 'wt') as fh:
            json.dump({'format': 1, 'objects': {'Person': PEOPLE, 'Family': FAMS, 'Citation': []}}, fh)
        live = g.Live(p)
        self.assertEqual(len(live.tree.people), len(PEOPLE))
        self.assertEqual(g.judge_record(live, g.parse_record(rd('marriage_en.html')))['verdict'], 'confirms')

    def test_empty_dump_is_refused(self):
        p = os.path.join(self.d, 'e.json')
        json.dump({'objects': {'people': []}}, open(p, 'w'))
        with self.assertRaises(SystemExit):
            g.Live(p)


class Relaxed(unittest.TestCase):
    """The tree spells the surname another way (Rouvet for Rouvel): the parents still find the person."""

    def setUp(self):
        people = [{'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Basile', 'name_surname': 'Rouvet'},
                  {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Armand', 'name_surname': 'Rouvel'},
                  {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Odile', 'name_surname': 'Tessier'}]
        fams = [{'gramps_id': 'F1', 'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
        p = os.path.join(tempfile.mkdtemp(), 'd.json')
        with open(p, 'w') as fh:
            json.dump({'objects': {'people': people, 'families': fams}}, fh)
        self.live = g.Live(p)

    def test_birth_under_another_surname_spelling_is_possible_not_new(self):
        v = g.judge_record(self.live, g.parse_record(rd('birth_fr.html')))
        self.assertEqual((v['verdict'], v['refs']), ('possible', ['I1']))
        self.assertIn('same parents', v['why'])

    def test_one_matching_parent_is_enough_but_says_so(self):
        v = g.judge_record(self.live, g.parse_record(rd('birth_fr.html').replace('TESSIER', 'LAMBERT')))
        self.assertEqual(v['verdict'], 'possible')
        self.assertIn('one of the same parents', v['why'])

    def test_a_different_first_name_stays_new(self):
        v = g.judge_record(self.live, g.parse_record(rd('birth_fr.html').replace('Basile Ormond', 'Gaston')))
        self.assertEqual(v['verdict'], 'new')

    def test_marriage_spouse_is_found_through_parents(self):
        v = g.judge_record(self.live, g.parse_record(rd('marriage_en.html')))
        self.assertEqual(v['verdict'], 'possible')
        self.assertEqual(v['people']['husband'], 'possible')


class Gaps(unittest.TestCase):
    def setUp(self):
        self.live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))

    def test_only_listed_surnames_without_parents(self):
        t = g.gaps(self.live, ['Duperray', 'Rouvel', 'Other'])
        self.assertEqual(sorted(x['gramps_id'] for x in t), ['I4'])

    def test_place_closes_the_list(self):
        self.assertEqual([x['gramps_id'] for x in g.gaps(self.live, ['Duperray'], ['Elsewhere'])], [])
        self.assertEqual([x['gramps_id'] for x in g.gaps(self.live, ['Duperray'], ['Villeneuve'])], ['I4'])

    def test_seen_tasks_are_left_out(self):
        self.assertEqual(g.gaps(self.live, ['Duperray'], seen=['gap-I4']), [])

    def test_private_and_possibly_living_people_generate_no_task_or_url(self):
        person = self.live.tree.by_handle['h4']
        for data in ({'private': True}, {'birth': {'date': '2001-01-01'}}, {'birth': {}},
                     {'birth': {'date': 'after 1800'}}):
            person.update(private=False, birth={'date': '1850-01-01'})
            person.update(data)
            self.assertEqual(g.gaps(self.live, ['Duperray'], genae={'province': 'mu', 'margin': 5}), [])



def _date(year):
    return {'dateval': [1, 1, year, False], 'modifier': 0, 'quality': 0}


def _ev(handle, kind, year, place=None):
    return {'handle': handle, 'gramps_id': 'E' + handle, 'type': kind, 'date': _date(year), 'place': place}


def _name(first, surname, **extra):
    return {'first_name': first, 'surname_list': [{'surname': surname}], **extra}


def _real_tree():
    """An invented tree in the raw Gramps shape: Albane Duperray (b. 1850, d. 1900, no parents) married Remi Vosgier;
    their son Paul (b. 1875) has a daughter Lise (b. 1900)."""
    ref = lambda h: {'ref': h, 'role': 'Primary'}
    people = [
        {'gramps_id': 'I4', 'handle': 'h4', 'primary_name': _name('Albane', 'Duperray'),
         'alternate_names': [_name('Albane', 'Duperret')], 'event_ref_list': [ref('e1'), ref('e2')],
         'family_list': ['f9'], 'parent_family_list': []},
        {'gramps_id': 'I8', 'handle': 'h8', 'primary_name': _name('Remi', 'Vosgier'), 'event_ref_list': [ref('e3')],
         'family_list': ['f9'], 'parent_family_list': []},
        {'gramps_id': 'I9', 'handle': 'h9', 'primary_name': _name('Paul', 'Vosgier'), 'event_ref_list': [ref('e4')],
         'family_list': ['f10'], 'parent_family_list': ['f9']},
        {'gramps_id': 'I10', 'handle': 'h10', 'primary_name': _name('Lise', 'Vosgier'), 'event_ref_list': [ref('e5')],
         'family_list': [], 'parent_family_list': ['f10']},
    ]
    events = [_ev('e1', 'Birth', 1850, 'pl1'), _ev('e2', 'Death', 1900), _ev('e3', 'Birth', 1848),
              _ev('e4', 'Birth', 1875), _ev('e5', 'Birth', 1900), _ev('e6', 'Marriage', 1874)]
    families = [{'gramps_id': 'F9', 'handle': 'f9', 'father_handle': 'h8', 'mother_handle': 'h4',
                 'child_ref_list': [{'ref': 'h9'}], 'event_ref_list': [{'ref': 'e6', 'role': 'Family'}]},
                {'gramps_id': 'F10', 'handle': 'f10', 'father_handle': 'h9', 'mother_handle': None,
                 'child_ref_list': [{'ref': 'h10'}], 'event_ref_list': []}]
    places = [{'gramps_id': 'P1', 'handle': 'pl1', 'name': {'value': 'Villeneuve'}}]
    return {'tree': 't', 'objects': {'people': people, 'families': families, 'events': events, 'places': places, 'citations': []}}


def _obj(tree, kind, handle):
    return next(o for o in tree['objects'][kind] if o['handle'] == handle)


class GapPrivacy(unittest.TestCase):
    """Nothing private, and nothing whose name, dates, place, living status or missing parents could rest on
    something private or missing from the dump, reaches the gap queue or its search addresses."""
    GENAE = {'province': 'mu', 'margin': 5, 'first': None, 'last': None}

    def gaps(self, change=None, surname='Duperray'):
        tree = _real_tree()
        if change:
            change(tree)
        path = os.path.join(tempfile.mkdtemp(), 'd.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(tree, f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['gaps', '--dump', path, '--surnames', surname, '--genae-urls'])
        self.assertEqual(code, 0)
        return out.getvalue()

    def test_the_public_tree_queues_the_person_with_an_address(self):
        task = json.loads(self.gaps())
        self.assertEqual((task['gramps_id'], task['name']), ('I4', 'Albane Duperray'))
        self.assertEqual(task['genae_urls'], ['https://genae.org/buscar?a1=Duperray&a2=&r=mu&d=1845&h=1855'])
        self.assertTrue(task['death_known'])
        self.assertEqual(json.loads(self.gaps(surname='Duperret'))['name'], 'Albane Duperret')

    def test_anything_private_or_missing_withholds_the_person(self):
        def put(kind, handle, **changes):
            return lambda t: _obj(t, kind, handle).update(changes)

        def ref(kind, handle, field, i=0, **changes):
            return lambda t: _obj(t, kind, handle)[field][i].update(changes)

        def append(kind, handle, field, value):
            return lambda t: _obj(t, kind, handle).setdefault(field, []).append(value)

        def drop(kind, handle):
            return lambda t: t['objects'][kind].remove(_obj(t, kind, handle))

        def parent_family(private=False, child_private=False, listed=True):
            def change(t):
                t['objects']['families'].append({'gramps_id': 'F11', 'handle': 'f11', 'private': private,
                                                 'child_ref_list': [{'ref': 'h4', 'private': child_private}]})
                if listed:
                    _obj(t, 'people', 'h4')['parent_family_list'] = ['f11']
            return change

        cases = {
            'person': put('people', 'h4', private=True),
            'primary name': lambda t: _obj(t, 'people', 'h4')['primary_name'].update(private=True),
            'birth reference': ref('people', 'h4', 'event_ref_list', 0, private=True),
            'death reference': ref('people', 'h4', 'event_ref_list', 1, private=True),
            'birth': put('events', 'e1', private=True),
            'death': put('events', 'e2', private=True),
            'missing death': drop('events', 'e2'),
            'birth place': put('places', 'pl1', private=True),
            'missing birth place': drop('places', 'pl1'),
            'association': append('people', 'h4', 'person_ref_list', {'ref': 'h8', 'rel': 'Godfather', 'private': True}),
            'birth summary': put('people', 'h4', birth={'date': '1850-01-01', 'private': True}),
            'own family': put('families', 'f9', private=True),
            'missing own family': drop('families', 'f9'),
            'marriage': put('events', 'e6', private=True),
            'child reference': ref('families', 'f9', 'child_ref_list', 0, private=True),
            'spouse': put('people', 'h8', private=True),
            'spouse birth': put('events', 'e3', private=True),
            'missing child': drop('people', 'h9'),
            'grandchild family': put('families', 'f10', private=True),
            'grandchild': put('people', 'h10', private=True),
            'grandchild birth': put('events', 'e5', private=True),
            'private family of a child': parent_family(private=True),
            'private family not listed on the child': parent_family(private=True, listed=False),
            'private child reference to the parents': parent_family(child_private=True),
            'missing family of a child': lambda t: _obj(t, 'people', 'h4').update(parent_family_list=['ghost']),
        }
        for why, change in cases.items():
            with self.subTest(why):
                out = self.gaps(change)
                self.assertEqual(out, '')
                self.assertNotIn('Albane', out)
                self.assertNotIn('genae.org', out)

    def test_a_private_alternative_name_is_never_matched_or_shown(self):
        private_alt = lambda t: _obj(t, 'people', 'h4')['alternate_names'][0].update(private=True)
        self.assertEqual(self.gaps(private_alt, surname='Duperret'), '')
        self.assertNotIn('Duperret', self.gaps(private_alt))

    def test_a_private_primary_name_gives_no_name_to_show(self):
        p = _obj(_real_tree(), 'people', 'h4')
        self.assertTrue(g._public_names(p))
        p['primary_name']['private'] = True
        p['name_given'], p['name_surname'] = 'Albane', 'Duperray'
        self.assertEqual(g._public_names(p), [])

    def test_a_private_primary_name_alone_withholds_the_person(self):
        tree = _real_tree()
        _obj(tree, 'people', 'h4')['primary_name']['private'] = True
        path = os.path.join(tempfile.mkdtemp(), 'd.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(tree, f)
        live = g.Live(path)
        self.assertTrue(g._relies_on_private(live, live.privacy.people['h4']))
        self.assertFalse(g._relies_on_private(live, live.privacy.people['h10']))  # the granddaughter's own ties are public

class GenaeUrls(unittest.TestCase):
    """--genae-urls: the Genae search address of each gap, text only."""

    def setUp(self):
        self.live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        self.live.tree.by_handle['h2']['death'] = {'date': '1890-01-01'}
        self.genae = {'province': 'mu', 'margin': 5, 'first': None, 'last': None}

    def task(self, genae=None, surname='Duperray'):
        return g.gaps(self.live, [surname], genae=genae or self.genae)[0]

    def test_the_address_names_the_surnames_the_province_and_the_years(self):
        self.assertEqual(g.genae_url('Perez Soriano', 'mu', 1910, 1930), 'https://genae.org/buscar?a1=Perez&a2=Soriano&r=mu&d=1910&h=1930')

    def test_a_particle_stays_with_the_surname_after_it(self):
        self.assertEqual(g.surname_parts('de la Rosa Soriano'), ['de la Rosa', 'Soriano'])
        self.assertEqual(g.surname_parts('Perez de los Ormes'), ['Perez', 'de los Ormes'])
        self.assertEqual(g.surname_parts('De la Rosa'), ['De la Rosa'])
        self.assertEqual(g.surname_parts('del Castillo Ruiz'), ['del Castillo', 'Ruiz'])
        self.assertEqual(g.surname_parts('Ruiz y Castillo'), ['Ruiz', 'Castillo'])
        self.assertEqual(g.surname_parts('Garcia y Lando'), ['Garcia', 'Lando'])
        self.assertEqual(g.surname_parts('Perez de'), ['Perez', 'de'])
        self.assertEqual(g.surname_parts(''), [])
        self.assertEqual(g.surname_parts('Perez-Soriano'), ['Perez-Soriano'])
        self.assertEqual(g.genae_url('de la Rosa Soriano', 'mu', 1, 2), 'https://genae.org/buscar?a1=de+la+Rosa&a2=Soriano&r=mu&d=1&h=2')
        self.assertEqual(g.genae_url('Perez de los Ormes', 'mu', 1, 2), 'https://genae.org/buscar?a1=Perez&a2=de+los+Ormes&r=mu&d=1&h=2')

    def test_one_surname_leaves_the_second_empty(self):
        self.assertEqual(g.genae_url('Perez', 'mu', 1, 2), 'https://genae.org/buscar?a1=Perez&a2=&r=mu&d=1&h=2')

    def test_accents_are_percent_encoded(self):
        self.assertIn('a1=Mu%C3%B1oz', g.genae_url('Mu\u00f1oz', 'mu', 1, 2))

    def test_the_range_is_the_birth_year_plus_and_minus_the_margin(self):
        self.assertEqual(self.task()['genae_urls'], ['https://genae.org/buscar?a1=Duperray&a2=&r=mu&d=1880&h=1890'])

    def test_province_and_margin_are_used(self):
        t = self.task({'province': 'al', 'margin': 2, 'first': None, 'last': None})
        self.assertEqual(t['genae_urls'], ['https://genae.org/buscar?a1=Duperray&a2=&r=al&d=1883&h=1887'])

    def test_no_birth_year_and_no_fallback_gives_no_address_and_says_why(self):
        t = self.task(surname='Rouvel')
        self.assertEqual(t['genae_urls'], [])
        self.assertIn('--genae-from', t['genae_note'])

    def test_the_fallback_range_serves_a_person_with_no_birth_year(self):
        t = self.task({'province': 'mu', 'margin': 5, 'first': 1850, 'last': 1900}, surname='Rouvel')
        self.assertEqual(t['genae_urls'], ['https://genae.org/buscar?a1=Rouvel&a2=&r=mu&d=1850&h=1900'])
        self.assertNotIn('genae_note', t)

    def test_a_person_with_no_known_death_is_marked_possibly_living(self):
        self.assertFalse(self.task()['death_known'])

    def test_a_person_with_a_death_is_marked_known(self):
        live = g.Live(self.path_with_death())
        t = g.gaps(live, ['Duperray'], genae=self.genae)[0]
        self.assertTrue(t['death_known'])

    def path_with_death(self):
        people = [dict(p) for p in PEOPLE]
        people[3]['death'] = {'date': '1950-01-01'}
        path = os.path.join(tempfile.mkdtemp(), 'dd.json')
        json.dump({'tree': 't', 'objects': {'people': people, 'families': FAMS, 'citations': []}}, open(path, 'w'))
        return path

    def test_without_the_option_a_task_has_no_genae_field(self):
        self.assertNotIn('genae_urls', g.gaps(self.live, ['Duperray'])[0])
        self.assertNotIn('death_known', g.gaps(self.live, ['Duperray'])[0])

    def test_nothing_is_fetched(self):
        import urllib.request
        real, urllib.request.urlopen = urllib.request.urlopen, lambda *a, **k: self.fail('the network was used')
        self.addCleanup(setattr, urllib.request, 'urlopen', real)
        self.task()


class GenaeUrlsCli(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'd.json')
        dump(self.path)

    def run_gaps(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = g.main(['gaps', '--dump', self.path, '--surnames', 'Duperray'] + list(extra))
        return code, out.getvalue(), err.getvalue()

    def test_the_task_line_carries_the_addresses(self):
        code, out, _ = self.run_gaps('--genae-urls', '--genae-province', 'al', '--genae-margin', '1')
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['genae_urls'], ['https://genae.org/buscar?a1=Duperray&a2=&r=al&d=1884&h=1886'])

    def test_wrong_options_exit_2_with_one_line(self):
        for extra, word in ((['--genae-province', 'al'], 'go with'), (['--genae-from', '1800'], 'go with'),
                            (['--genae-urls', '--genae-province', 'xx'], 'province'), (['--genae-urls', '--genae-margin', '51'], 'margin'),
                            (['--genae-urls', '--genae-margin', '-1'], 'margin'), (['--genae-urls', '--genae-from', '1800'], 'together'),
                            (['--genae-urls', '--genae-from', '1900', '--genae-to', '1800'], 'after')):
            code, out, err = self.run_gaps(*extra)
            self.assertEqual(code, 2, extra)
            self.assertEqual(out, '', extra)
            self.assertIn(word, err, extra)
            self.assertEqual(len(err.splitlines()), 1, extra)

    def test_margin_zero_and_fifty_are_allowed(self):
        for m in ('0', '50'):
            self.assertEqual(self.run_gaps('--genae-urls', '--genae-margin', m)[0], 0, m)


class Export(unittest.TestCase):
    def test_rows_carry_the_verdict(self):
        r = g.parse_record(rd('marriage_en.html'))
        rows = g.export_rows([r, g.parse_record(rd('burial_en.html'))], [{'record_id': r['record_id'], 'verdict': 'new', 'why': 'x'}])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['veredicto'], rows[0]['esposo'], rows[0]['padres_esposa']), ('new', 'Basile Ormond Rouvel', 'Jean Louis Duperray x Henriette Valcour'))

    def test_cli_round_trip(self):
        d = tempfile.mkdtemp()
        dp = os.path.join(d, 'd.json'); dump(dp)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.main(['parse', os.path.join(FX, 'marriage_en.html')])
        rp = os.path.join(d, 'r.jsonl'); open(rp, 'w').write(out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.main(['match', '--dump', dp, '--records', rp])
        vp = os.path.join(d, 'v.json'); open(vp, 'w').write(out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            g.main(['export', '--records', rp, '--verdicts', vp])
        self.assertIn('confirms', out.getvalue())


class Variants(unittest.TestCase):
    def test_the_name_comes_first_and_is_folded(self):
        self.assertEqual(g.variants('Rouvél')[0], 'rouvel')

    def test_y_and_i_swap_both_ways(self):
        self.assertIn('duperrai', g.variants('Duperray'))
        self.assertIn('rouvyl', g.variants('Rouvil'))

    def test_a_silent_h_is_dropped_and_a_doubled_consonant_collapsed(self):
        self.assertIn('tinol', g.variants('Thinol'))
        self.assertIn('duperay', g.variants('Duperray'))

    def test_a_trailing_s_is_added_or_dropped(self):
        self.assertIn('rouvels', g.variants('Rouvel'))
        self.assertIn('arnoux'[:-1], g.variants('Arnoux'))

    def test_no_duplicates_and_a_cap(self):
        v = g.variants('Hyppolyte Bbvvcc', limit=5)
        self.assertEqual(len(v), len(set(v)))
        self.assertLessEqual(len(v), 5)

    def test_an_empty_name_has_no_variants(self):
        self.assertEqual(g.variants(' '), [])

    def test_gaps_with_spellings_finds_a_person_under_another_spelling(self):
        live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        self.assertEqual(g.gaps(live, ['Duperrays']), [])
        t = g.gaps(live, ['Duperrays'], spell=True)
        self.assertEqual([x['gramps_id'] for x in t], ['I4'])
        self.assertIn('duperray', t[0]['search'])

    def test_gaps_without_spellings_has_no_search_field(self):
        live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        self.assertNotIn('search', g.gaps(live, ['Duperray'])[0])


MENU = ''.join(f'Menu item {i}\n' for i in range(150))
SITE_PAGE = (
    'Browse using this individual as Sosa/Ahnentafel #1\nContact the member who published this data (someone)\n'
    '\xa0 Ana ZORVALO BALMORA\n(Ana Maria ZORVALO BALMORA)\n\n\n'
    'Baptized March\xa06,\xa01764 (Tuesday) - Iglesia Villazul, Valmora, Espagne\n\xa0\nParents\nTomas ZORVALO 1736\n'
    'Eva BALMORA\n\xa0\nSpouses and children\n'
    'Married July\xa08,\xa01789 (Wednesday), Iglesia Villazul, Valmora, Espagne, to Luis LENOIR ZORBOLO with\n'
    ' Luis LENOIR ZORVALO 1790\n\xa0\nSiblings\n Pedro ZORVALO BALMORA 1761\n\xa0\nSources\n'
    'Baptism: Indexation fol 87\nSpouse: Indexation fol 67v\n\xa0\nFamily tree (up to grandparents)\n'
    'Ancestry Chart\nDiego ZORVALO 1710\n')
APPROX_PAGE = (
    'Contact the member\nTomas ZORVALO BALMORA\nBorn about 1711 - Villazul, Valmora\nSpouses\n'
    'Married January 30, 1741 (Monday), Villazul, to Eva LENOIR SANCHEZ 1714\n')
PAGE = MENU + (
    'Born 12 March 1793 - Villazul\nBaptized 14 March 1793 - Villazul\nSon of Luis Zorvalo and Ana Lando\n'
    'Married 3 mai 1820 - Villazul\nDied 1850\n')


class TreePage(unittest.TestCase):
    def test_the_menu_before_the_first_event_line_is_dropped(self):
        body, dropped = g.trim_menu(PAGE)
        self.assertTrue(body.startswith('Born 12 March'))
        self.assertEqual(dropped, len(MENU))

    def test_a_known_menu_line_in_a_block_is_skipped_quietly(self):
        r = g.parse_tree('Born 1700 - Villazul\nSiblings\nAdd a child\nPrintable Family Tree\nPedro ZORVALO 1761\n')
        self.assertEqual([p['name'] for p in r['siblings']], ['Pedro ZORVALO'])
        self.assertEqual(r['warnings'], [])

    def test_a_menu_like_line_in_a_block_that_is_not_known_is_skipped_with_a_warning(self):
        r = g.parse_tree('Born 1700 - Villazul\nParents\nEditar ficha personal\nTomas ZORVALO 1736\n')
        self.assertEqual([p['name'] for p in r['parents']], ['Tomas ZORVALO'])
        self.assertEqual(len(r['warnings']), 1)
        self.assertIn('looks like a menu line', r['warnings'][0])
        self.assertIn('Editar ficha personal', r['warnings'][0])

    def test_a_page_with_no_event_line_is_kept_whole_and_says_so(self):
        r = g.parse_tree('Just a menu\nand a footer\n')
        self.assertEqual(r['menu_dropped'], 0)
        self.assertFalse(r['structured'])
        self.assertIn('no event line', ' '.join(r['warnings']))

    def test_events_are_read_with_iso_dates_in_three_languages(self):
        r = g.parse_tree(PAGE)
        got = [(e['event'], e['date'], e['place']) for e in r['events']]
        self.assertEqual(got, [('birth', '1793-03-12', 'Villazul'), ('baptism', '1793-03-14', 'Villazul'),
                               ('marriage', '1820-05-03', 'Villazul'), ('death', '1850', '')])
        self.assertEqual(g.parse_tree('Né le 2 août 1801 - Villebleu\n')['events'][0]['date'], '1801-08-02')
        self.assertEqual(g.parse_tree('Né 2 août 1801 - Villebleu\n')['events'][0]['date'], '1801-08-02')
        self.assertEqual(g.parse_tree('Nacido 5 mayo 1700\n')['events'][0]['date'], '1700-05-05')

    def test_a_son_of_line_gives_the_parents(self):
        self.assertEqual([p['name'] for p in g.parse_tree(PAGE)['parents']], ['Luis Zorvalo', 'Ana Lando'])
        self.assertEqual([p['name'] for p in g.parse_tree('Born 1700\nFille de Jean Roux et Marie Noir\n')['parents']],
                         ['Jean Roux', 'Marie Noir'])

    def test_a_date_that_is_not_a_date_keeps_only_its_text(self):
        e = g.parse_tree('Born 5 foo 1700 - Villazul\n')['events'][0]
        self.assertEqual((e['date'], e['date_raw'], e['place']), ('', '5 foo 1700', 'Villazul'))

    def test_a_menu_word_that_looks_like_an_event_does_not_start_the_page(self):
        body, dropped = g.trim_menu('Married couples\nDied recently\nBorn 1700 - Villazul\n')
        self.assertTrue(body.startswith('Born 1700'))
        self.assertEqual(dropped, len('Married couples\nDied recently\n'))

    def test_the_site_layout_with_month_first_dates_and_blocks(self):
        r = g.parse_tree(SITE_PAGE)
        self.assertEqual((r['name'], r['full_name']), ('Ana ZORVALO BALMORA', 'Ana Maria ZORVALO BALMORA'))
        self.assertEqual([(e['event'], e['date'], e['date_raw'], e['place']) for e in r['events']],
                         [('baptism', '1764-03-06', 'March 6, 1764', 'Iglesia Villazul, Valmora, Espagne'),
                          ('marriage', '1789-07-08', 'July 8, 1789', 'Iglesia Villazul, Valmora, Espagne')])
        self.assertEqual(r['events'][1]['spouse'], 'Luis LENOIR ZORBOLO')
        self.assertEqual(r['parents'], [{'name': 'Tomas ZORVALO', 'year': '1736'}, {'name': 'Eva BALMORA', 'year': ''}])
        self.assertEqual(r['children'], [{'name': 'Luis LENOIR ZORVALO', 'year': '1790'}])
        self.assertEqual([x['name'] for x in r['siblings']], ['Pedro ZORVALO BALMORA'])
        self.assertEqual(r['sources'][0], {'for': 'Baptism', 'text': 'Indexation fol 87', 'folio': '87', 'from_member_tree': True})
        self.assertEqual(r['sources'][1]['folio'], '67v')

    def test_an_approximate_date_keeps_its_event_and_says_how(self):
        r = g.parse_tree(APPROX_PAGE)
        self.assertEqual(r['name'], 'Tomas ZORVALO BALMORA')
        self.assertEqual([(e['event'], e['date'], e['qualifier'] if 'qualifier' in e else '', e['place'])
                          for e in r['events']],
                         [('birth', '1711', 'about', 'Villazul, Valmora'), ('marriage', '1741-01-30', '', 'Villazul')])
        self.assertEqual(r['events'][0]['date_raw'], 'about 1711')
        self.assertEqual(r['events'][1]['spouse'], 'Eva LENOIR SANCHEZ 1714')
        self.assertEqual(r['warnings'], [])

    def test_every_qualifier_word_is_read_in_three_languages(self):
        for word in ('about', 'abt.', 'ca', 'circa', 'c.', 'before', 'after', 'estimated', 'vers', 'avant',
                     'après', 'hacia', 'antes de', 'aprox.'):
            e = g.parse_tree(f'Born {word} 1711 - Villazul\n')['events'][0]
            self.assertEqual((e['date'], e['qualifier']), ('1711', word.lower()))

    def test_a_month_with_a_dot_and_only_a_year_gives_a_month_date(self):
        e = g.parse_tree('Born Feb., 1922 - Villazul\nDied Sept 1980\n')['events']
        self.assertEqual([x['date'] for x in e], ['1922-02', '1980-09'])

    def test_an_event_word_on_its_own_line_takes_the_date_and_place_below(self):
        r = g.parse_tree('Birth\nFeb., 1922\nVillazul\nDeath\nabout 2005\n')
        self.assertEqual([(e['event'], e['date'], e['place']) for e in r['events']],
                         [('birth', '1922-02', 'Villazul'), ('death', '2005', '')])

    def test_an_event_with_an_unreadable_date_is_kept_with_a_warning(self):
        r = g.parse_tree('Born 17?? - Villazul\n')
        self.assertEqual((r['events'][0]['date'], r['events'][0]['date_raw']), ('', '17??'))
        self.assertIn('birth: the date was not read (17??)', r['warnings'])

    def test_a_block_heading_is_never_the_name_and_a_lost_event_is_warned(self):
        r = g.parse_tree('Some Name\nSpouses\nMarried 3 May 1700 - Villazul\n')
        self.assertEqual(r['name'], 'Some Name')
        self.assertIn('block heading', ' '.join(r['warnings']))
        r = g.parse_tree('Some Name\nDied recently\nMarried 3 May 1700 - Villazul\n')
        self.assertIn('event word', ' '.join(r['warnings']))

    def test_sources_that_start_with_an_event_word_are_not_events(self):
        self.assertEqual(len(g.parse_tree(SITE_PAGE)['events']), 2)

    def test_a_menu_line_between_the_name_and_the_events_is_not_the_name(self):
        r = g.parse_tree('Tomas ZORVALO BALMORA\nEdit individual\nBorn about 1711 - Villazul\n')
        self.assertEqual(r['name'], 'Tomas ZORVALO BALMORA')
        r = g.parse_tree('Tomas ZORVALO\n(Tomas Luis ZORVALO)\nEdit individual\nBorn 1711 - Villazul\n')
        self.assertEqual((r['name'], r['full_name']), ('Tomas ZORVALO', 'Tomas Luis ZORVALO'))

    def test_a_marriage_with_an_unknown_spouse_keeps_its_place_clean(self):
        for tail in (', with ? ?', ', to ? ? with', ' with ? ?'):
            e = g.parse_tree(f'Born 1711 - Villazul\nMarried January 30, 1741 (Monday), Villazul, Valmora{tail}\n')['events'][1]
            self.assertEqual((e['place'], e.get('spouse'), e.get('spouse_unknown')), ('Villazul, Valmora', None, True), tail)

    def test_the_four_line_marriage_of_the_tree_view_keeps_date_spouse_and_place(self):
        e = g.parse_tree('Birth\nFeb., 1922\nMarriage\nJan. 11, 1803\nwith ? ?\nVillazul\nDeath\nabout 2005\n')['events']
        self.assertEqual((e[1]['date'], e[1]['place'], e[1].get('spouse'), e[1].get('spouse_unknown')),
                         ('1803-01-11', 'Villazul', None, True))
        self.assertEqual((e[2]['event'], e[2]['date']), ('death', '2005'))
        e = g.parse_tree('Marriage\nJan. 11, 1803\nwith Eva LENOIR\nVillazul\n')['events'][0]
        self.assertEqual((e['place'], e['spouse']), ('Villazul', 'Eva LENOIR'))
        e = g.parse_tree('Marriage\nJan. 11, 1803\nwith ? ?\nDeath\n1810\n')['events']
        self.assertEqual((e[0]['place'], e[0]['spouse_unknown'], len(e)), ('', True, 2))

    def test_a_known_spouse_is_not_marked_unknown(self):
        e = g.parse_tree('Married 3 May 1700, Villazul, to Eva LENOIR with\n')['events'][0]
        self.assertEqual((e['place'], e['spouse'], 'spouse_unknown' in e), ('Villazul', 'Eva LENOIR', False))

    def test_menu_lines_inside_a_block_are_not_listed_people(self):
        page = ('Born 1700 - Villazul\nSpouses and children\nMarried 3 May 1710, Villazul, to Eva LENOIR with\n'
                ' Luis ZORVALO 1711\nPrintable Family Tree\nAncestry Chart\nDescendancy Chart\n'
                'Siblings\n Pedro ZORVALO 1705\nEdit individual\n')
        r = g.parse_tree(page)
        self.assertEqual([c['name'] for c in r['children']], ['Luis ZORVALO'])
        self.assertEqual([c['name'] for c in r['siblings']], ['Pedro ZORVALO'])

    def test_the_sources_of_a_member_tree_are_marked_as_copied(self):
        self.assertTrue(all(x['from_member_tree'] for x in g.parse_tree(SITE_PAGE)['sources']))

    def test_a_missing_file_is_one_line_and_exit_code_2_in_every_command(self):
        missing = os.path.join(tempfile.mkdtemp(), 'nope.json')
        for argv in (['parse', missing], ['tree', missing], ['match', '--dump', missing, '--records', missing],
                     ['gaps', '--dump', missing, '--surnames', 'Zorvalo'], ['export', '--records', missing, '--verdicts', missing]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = g.main(argv)
            self.assertEqual(code, 2, argv)
            self.assertTrue(err.getvalue().startswith('gwt-geneanet: '), argv)
            self.assertEqual(len(err.getvalue().splitlines()), 1, argv)

    def test_a_dump_that_is_not_json_is_one_line_too(self):
        bad = os.path.join(tempfile.mkdtemp(), 'bad.json')
        with open(bad, 'w', encoding='utf-8') as f:
            f.write('{not json')
        records = os.path.join(os.path.dirname(bad), 'r.jsonl')
        with open(records, 'w', encoding='utf-8') as f:
            f.write('')
        for argv in (['match', '--dump', bad, '--records', records], ['gaps', '--dump', bad, '--surnames', 'Zorvalo'],
                     ['export', '--records', records, '--verdicts', bad]):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = g.main(argv)
            self.assertEqual(code, 2, argv)
            self.assertTrue(err.getvalue().startswith('gwt-geneanet: '), argv)
            self.assertEqual(len(err.getvalue().splitlines()), 1, argv)

    def test_the_tree_command_prints_one_line_per_page(self):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'p1.txt')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(PAGE)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['tree', path])
        self.assertEqual(code, 0)
        rec = json.loads(out.getvalue())
        self.assertEqual((rec['file'], rec['menu_dropped']), ('p1.txt', len(MENU)))


class CompareResults(unittest.TestCase):
    L1 = 'SOLANO VEGA Marta Spouse : RUIZ PEÑA Tomas (1741) Family tree of arbolito42 Date 1741 Villa Nueva, Murcia, Spain | https://gw.geneanet.org/arbolito42?lang=en&n=solano+vega&p=marta'
    L2 = 'SOLANO VEGA Marta Spouse : RUIZ PEÑA Tomas Archives : Invented Marriages, 1565-1950 Marriage 1741 Diocese of V | https://en.geneanet.org/cercles/view/colinv1500999/123456'
    L3 = 'SOLANO Pedro Spouse : MOLINA Juana Relationship : Parent Archives : Invented Baptisms, 1502-1940 Date 1741 Santa Eulalia | https://en.geneanet.org/cercles/view/colinv1500998/987654'
    L4 = 'VEGA SOLANA Martin Archives : Invented Court Files of the Southern District... Spain | https://en.geneanet.org/cercles/view/invdefensa/555'
    L5 = 'SOLANO IBÁÑEZ Simón Family tree of fulanito7 | https://gw.geneanet.org/fulanito7?lang=en&n=solano+ibanez&p=simon'
    L6 = 'SOLANO VEGA Marta Archives : Mariages inventés, 1600-1800 Mariage 1741 Ville Inventée | https://fr.geneanet.org/cercles/view/colinvfr/42'

    def test_a_family_tree_line_gives_owner_event_year_and_place(self):
        r = g.parse_results_line(self.L1, 'solano')
        self.assertTrue(r['structured'])
        self.assertEqual((r['source'], r['owner']), ('family tree', 'arbolito42'))
        self.assertEqual((r['name'], r['spouse']), ('SOLANO VEGA Marta', 'RUIZ PEÑA Tomas'))
        self.assertEqual((r['event'], r['year'], r['place']), ('Date', 1741, 'Villa Nueva, Murcia, Spain'))
        self.assertEqual(r['found_by'], ['solano'])

    def test_an_archives_collection_with_a_date_range_stops_at_the_event_word(self):
        r = g.parse_results_line(self.L2, 'solano')
        self.assertEqual((r['source'], r['collection']), ('archives', 'Invented Marriages, 1565-1950'))
        self.assertEqual((r['event'], r['year'], r['place']), ('Marriage', 1741, 'Diocese of V'))

    def test_a_relationship_line_keeps_the_relationship(self):
        r = g.parse_results_line(self.L3, 'solano')
        self.assertEqual(r['relationship'], 'Parent')
        self.assertEqual((r['name'], r['spouse']), ('SOLANO Pedro', 'MOLINA Juana'))
        self.assertEqual(r['year'], 1741)

    def test_an_archives_line_with_no_event_keeps_the_whole_collection(self):
        r = g.parse_results_line(self.L4, 'vega')
        self.assertEqual(r['collection'], 'Invented Court Files of the Southern District... Spain')
        self.assertNotIn('event', r)
        self.assertNotIn('year', r)

    def test_a_bare_family_tree_line_has_owner_and_no_event(self):
        r = g.parse_results_line(self.L5, 'ibanez')
        self.assertEqual((r['source'], r['owner'], r['name']), ('family tree', 'fulanito7', 'SOLANO IBÁÑEZ Simón'))
        self.assertNotIn('event', r)

    def test_french_event_words_are_read(self):
        r = g.parse_results_line(self.L6, 'solano')
        self.assertEqual((r['collection'], r['event'], r['year'], r['place']),
                         ('Mariages inventés, 1600-1800', 'Mariage', 1741, 'Ville Inventée'))

    def test_a_line_that_is_not_a_result_is_kept_raw_with_a_warning(self):
        r = g.parse_results_line('just some text without a tail', 'solano')
        self.assertFalse(r['structured'])
        self.assertEqual(r['raw'], 'just some text without a tail')
        self.assertTrue(r['warnings'])
        r2 = g.parse_results_line('A NAME Something | not-a-url', 'solano')
        self.assertFalse(r2['structured'])
        self.assertEqual(r2['url'], '')

    def test_compare_merges_the_files_that_found_the_same_url(self):
        d = tempfile.mkdtemp()
        p1 = os.path.join(d, 'solano.txt')
        p2 = os.path.join(d, 'solano-vega.txt')
        with open(p1, 'w', encoding='utf-8') as f:
            f.write(self.L2 + '\n' + self.L4 + '\n')
        with open(p2, 'w', encoding='utf-8') as f:
            f.write('\n' + self.L2 + '\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['compare', p1, p2])
        self.assertEqual(code, 0)
        rows = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['found_by'], ['solano', 'solano-vega'])
        self.assertEqual(rows[1]['found_by'], ['solano'])

    def test_compare_keeps_an_unreadable_line_as_a_raw_row(self):
        d = tempfile.mkdtemp()
        p1 = os.path.join(d, 'solano.txt')
        with open(p1, 'w', encoding='utf-8') as f:
            f.write('page header junk\n' + self.L5 + '\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['compare', p1])
        self.assertEqual(code, 0)
        rows = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0]['structured'])
        self.assertTrue(rows[1]['structured'])


class TreeList(unittest.TestCase):
    @staticmethod
    def _page_file(d, name):
        path = os.path.join(d, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(PAGE)
        return path

    def test_a_list_line_with_a_url_puts_the_url_in_the_record(self):
        d = tempfile.mkdtemp()
        p1 = self._page_file(d, 'one.txt')
        lst = os.path.join(d, 'lote.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            f.write('# pages saved 1820\n\nhttps://gw.geneanet.org/arbolito42?p=ana ' + p1 + '\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['tree', '--list', lst])
        self.assertEqual(code, 0)
        rec = json.loads(out.getvalue())
        self.assertEqual(rec['url'], 'https://gw.geneanet.org/arbolito42?p=ana')
        self.assertEqual(rec['file'], 'one.txt')
        self.assertTrue(rec['structured'])

    def test_a_list_line_without_a_url_leaves_the_record_without_one(self):
        d = tempfile.mkdtemp()
        p1 = self._page_file(d, 'two.txt')
        lst = os.path.join(d, 'lote.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            f.write(p1 + '\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = g.main(['tree', '--list', lst])
        self.assertEqual(code, 0)
        rec = json.loads(out.getvalue())
        self.assertEqual(rec['url'], '')
        self.assertEqual(rec['file'], 'two.txt')

    def test_a_missing_list_is_one_line_and_exit_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = g.main(['tree', '--list', os.path.join(tempfile.mkdtemp(), 'no.txt')])
        self.assertEqual(code, 2)
        self.assertEqual(len(err.getvalue().splitlines()), 1)

    def test_tree_with_no_pages_and_no_list_is_one_line_and_exit_2(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = g.main(['tree'])
        self.assertEqual(code, 2)
        self.assertTrue(err.getvalue().startswith('gwt-geneanet: '))
        self.assertEqual(len(err.getvalue().splitlines()), 1)

    def test_tree_with_pages_and_a_list_is_refused_too(self):
        d = tempfile.mkdtemp()
        p1 = self._page_file(d, 'three.txt')
        lst = os.path.join(d, 'lote.txt')
        with open(lst, 'w', encoding='utf-8') as f:
            f.write(p1 + '\n')
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = g.main(['tree', p1, '--list', lst])
        self.assertEqual(code, 2)
        self.assertIn('not both', err.getvalue())


class Quarantine(unittest.TestCase):
    """A quarantine list keeps near spellings apart: the tree holding the person under such a spelling is not
    proof of the same family, and a spelling search skips it."""

    def setUp(self):
        people = [{'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Basile', 'name_surname': 'Rouvet'},
                  {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Armand', 'name_surname': 'Rouvel'},
                  {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Odile', 'name_surname': 'Tessier'},
                  {'gramps_id': 'I4', 'handle': 'h4', 'name_given': 'Gaston', 'name_surname': 'Carrasco'},
                  {'gramps_id': 'I5', 'handle': 'h5', 'name_given': 'Luc', 'name_surname': 'Karrasco', 'birth': {'date': '1830-05-01'}}]
        fams = [{'gramps_id': 'F1', 'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
        self.d = tempfile.mkdtemp()
        p = os.path.join(self.d, 'd.json')
        with open(p, 'w') as fh:
            json.dump({'objects': {'people': people, 'families': fams}}, fh)
        q = os.path.join(self.d, 'q.txt')
        with open(q, 'w', encoding='utf-8') as fh:
            fh.write('# near spellings that are not one family\nROUVEL, ROUVET\nMARTEL, MARTIN\nKARRASCO, CARRASCO\n')
        self.live = g.Live(p, q)

    def test_groups_are_read_with_comments_and_folding(self):
        groups = g.load_quarantine(os.path.join(self.d, 'q.txt'))
        self.assertEqual(len(groups), 3)
        self.assertTrue(any(group == {'martel', 'martin'} for group in groups))

    def test_a_quarantined_spelling_lowers_possible_to_different_surname(self):
        v = g.judge_record(self.live, g.parse_record(rd('birth_fr.html')))
        self.assertEqual((v['verdict'], v['refs']), ('different_surname', ['I1']))
        self.assertIn('quarantined', v['why'])

    def test_a_pair_off_the_list_stays_possible(self):
        q2 = os.path.join(self.d, 'q2.txt')
        with open(q2, 'w', encoding='utf-8') as fh:
            fh.write('MARTEL, MARTIN\n')
        p = os.path.join(self.d, 'd.json')
        live = g.Live(p, q2)
        v = g.judge_record(live, g.parse_record(rd('birth_fr.html')))
        self.assertEqual(v['verdict'], 'possible')

    def test_a_marriage_with_a_quarantined_spouse_is_different_surname(self):
        v = g.judge_record(self.live, g.parse_record(rd('marriage_en.html')))
        self.assertEqual(v['verdict'], 'different_surname')
        self.assertEqual(v['people']['husband'], 'different_surname')

    def test_gaps_spellings_skip_quarantined_variants(self):
        tasks = g.gaps(self.live, ['Karrasco'], spell=True)
        ids = sorted(t['gramps_id'] for t in tasks)
        self.assertEqual(ids, ['I5'])
        search = tasks[0]['search']
        self.assertIn('karrasco', search)
        self.assertNotIn('carrasco', search)


class TwoEvents(unittest.TestCase):
    L7 = 'VEGA SOLANA Martin Archives : Invented Parish Registers Birth 1825 Death 1878 Villa Oscura | https://en.geneanet.org/cercles/view/colinv0001/77'

    def test_a_second_event_goes_to_extra_not_into_the_place(self):
        r = g.parse_results_line(self.L7, 'vega')
        self.assertEqual((r['event'], r['year']), ('Birth', 1825))
        self.assertNotIn('place', r)
        self.assertEqual(r['extra'], {'event': 'Death', 'year': 1878, 'place': 'Villa Oscura'})
        self.assertTrue(any('second event' in w for w in r['warnings']))

    def test_a_single_event_keeps_its_place(self):
        r = g.parse_results_line(CompareResults.L2, 'solano')
        self.assertEqual(r['place'], 'Diocese of V')
        self.assertNotIn('extra', r)


def _live_of(people, fams=(), quarantine=None, **objects):
    d = tempfile.mkdtemp()
    path = os.path.join(d, 'd.json')
    with open(path, 'w', encoding='utf-8') as f:
        json.dump({'objects': dict(people=people, families=list(fams), **objects)}, f)
    q = None
    if quarantine:
        q = os.path.join(d, 'q.txt')
        with open(q, 'w', encoding='utf-8') as f:
            f.write(quarantine)
    return g.Live(path, q)


class MaskedAndUnmapped(unittest.TestCase):
    def test_stars_in_a_repeated_field_mask_the_page(self):
        page = rd('marriage_en.html').replace('</tbody>', "<tr><th>Husband's last name&nbsp;:</th><td>****</td></tr></tbody>")
        r = g.parse_record(page)
        self.assertTrue(r['masked'])
        self.assertNotIn('husband', r)
        self.assertFalse(r['structured'])

    def test_a_readable_repeated_field_keeps_the_first_value(self):
        page = rd('marriage_en.html').replace('</tbody>', "<tr><th>Husband's last name&nbsp;:</th><td>ORMELLE</td></tr></tbody>")
        r = g.parse_record(page)
        self.assertEqual((r['masked'], r['husband']['surname']), (False, 'Rouvel'))
        self.assertEqual(r['extra'], {"husband's last name": 'ORMELLE'})

    def test_an_unmapped_type_keeps_the_mapped_values_as_extra(self):
        r = g.parse_record(rd('birth_fr.html').replace('\nN\n', '\nZ\n'))
        self.assertFalse(r['structured'])
        self.assertIn('no field map', r['warnings'][0])
        self.assertEqual((r['extra']['nom'], r['extra']['prénom'], r['extra']['prénom mère']), ('ROUVEL', 'Basile Ormond', 'Odile'))
        self.assertNotIn('type acte', r['extra'])
        self.assertNotIn('extra', g.parse_record(rd('birth_fr.html')))


class QuarantineKeepsSpellings(unittest.TestCase):
    """`Barela, Varela` fold to one matching key; the quarantine list still keeps them apart."""
    PEOPLE = [{'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Basile Ormond', 'name_surname': 'Varela'},
              {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Armand', 'name_surname': 'Varela'},
              {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Odile', 'name_surname': 'Tessier'},
              {'gramps_id': 'I9', 'handle': 'h9', 'name_given': 'Juan', 'name_surname': 'Varela', 'birth': {'date': '1820-01-01'}}]
    FAMS = [{'gramps_id': 'F1', 'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
    BIRTH = rd('birth_fr.html').replace('\nROUVEL\n', '\nBARELA\n')

    def live(self, q='Barela, Varela\n'):
        return _live_of(self.PEOPLE, self.FAMS, q)

    def test_the_list_keeps_two_spellings_that_fold_together(self):
        live = self.live()
        self.assertEqual(live.quarantine, [{'barela', 'varela'}])
        self.assertTrue(g._quarantined(live.quarantine, 'Barela', 'VARELA'))
        self.assertFalse(g._quarantined(live.quarantine, 'Barela', 'Barelá'))

    def test_a_gap_search_skips_the_kept_apart_spelling(self):
        self.assertEqual([t['gramps_id'] for t in g.gaps(self.live(None), ['Barela'], spell=True)], ['I9'])
        self.assertEqual(g.gaps(self.live(), ['Barela'], spell=True), [])
        self.assertEqual(g.gaps(self.live(), ['Barela']), [])
        self.assertEqual([t['gramps_id'] for t in g.gaps(self.live(), ['Barela', 'Varela'], spell=True)], ['I9'])

    def test_a_record_under_the_other_spelling_is_not_confirmed(self):
        self.assertEqual(g.judge_record(self.live(None), g.parse_record(self.BIRTH))['verdict'], 'confirms')
        v = g.judge_record(self.live(), g.parse_record(self.BIRTH))
        self.assertEqual((v['verdict'], v['refs']), ('different_surname', ['I1']))

    def test_a_namesake_under_the_quarantined_spelling_does_not_hide_a_new_person(self):
        live = _live_of(self.PEOPLE[:1] + [{'gramps_id': 'I5', 'handle': 'h5', 'name_given': 'X', 'name_surname': 'Y'}],
                        quarantine='Barela, Varela\n')
        v = g.judge_record(live, g.parse_record(self.BIRTH))
        self.assertEqual((v['verdict'], v['refs']), ('different_surname', ['I1']))
        self.assertIn('quarantine', v['why'])


class EventKinds(unittest.TestCase):
    def test_a_late_baptism_is_not_a_birth_contradiction(self):
        live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        rec = g.parse_record(rd('birth_fr.html').replace('\nN\n', '\nB\n').replace('1880', '1885'))
        self.assertEqual(g.judge_record(live, rec)['verdict'], 'confirms')
        rec = g.parse_record(rd('birth_fr.html').replace('1880', '1885'))
        self.assertEqual(g.judge_record(live, rec)['verdict'], 'conflict')

    @staticmethod
    def _twins(*deaths):
        people = [dict(p) for p in PEOPLE]
        fams = [dict(f) for f in FAMS]
        people[0] = dict(people[0], death={'date': deaths[0]} if deaths[0] else None)
        people.append(dict(people[0], gramps_id='I11', handle='h11', death={'date': deaths[1]} if deaths[1] else None))
        for p in people:
            if p.get('death') is None:
                p.pop('death', None)
        fams[0]['child_ref_list'] = [{'ref': 'h1'}, {'ref': 'h11'}]
        return _live_of(people, fams)

    def test_one_namesake_who_died_another_year_does_not_veto_the_one_who_agrees(self):
        v = g.judge_record(self._twins('1930-01-01', '1945-06-12'), g.parse_record(rd('death_fr.html')))
        self.assertEqual((v['verdict'], v['refs']), ('confirms', ['I11']))
        self.assertIn('I1 died 1930', v['why'])

    def test_a_namesake_with_no_death_year_is_kept_apart_from_one_who_contradicts(self):
        v = g.judge_record(self._twins('1930-01-01', None), g.parse_record(rd('death_fr.html')))
        self.assertEqual((v['verdict'], v['refs']), ('confirms', ['I11']))
        v = g.judge_record(self._twins('1930-01-01', '1920-01-01'), g.parse_record(rd('death_fr.html')))
        self.assertEqual((v['verdict'], v['refs']), ('conflict', ['I1', 'I11']))


class MarriageFamily(unittest.TestCase):
    """The husband with the recorded parents (I1) is not the namesake (I8) who is in a family with the wife."""

    def live(self, father):
        people = [dict(p) for p in PEOPLE] + [{'gramps_id': 'I8', 'handle': 'h8', 'name_given': 'Basile Ormond', 'name_surname': 'Rouvel'}]
        fams = FAMS + [{'gramps_id': 'F3', 'handle': 'f3', 'father_handle': father, 'mother_handle': 'h4', 'child_ref_list': []}]
        return _live_of(people, fams)

    def test_a_family_of_another_namesake_is_not_confirmed(self):
        v = g.judge_record(self.live('h8'), g.parse_record(rd('marriage_en.html')))
        self.assertEqual((v['verdict'], v['refs']), ('possible', ['I4', 'I8']))
        self.assertIn('F3', v['why'])
        self.assertIn('I1', v['why'])

    def test_the_family_of_the_matched_spouse_confirms_with_its_own_members(self):
        v = g.judge_record(self.live('h1'), g.parse_record(rd('marriage_en.html')))
        self.assertEqual((v['verdict'], v['refs'], v['people']['husband']), ('confirms', ['I1', 'I4'], 'present'))
        self.assertIn('F3', v['why'])


class TreeParentsAfterAStackedEvent(unittest.TestCase):
    def test_a_parent_line_is_not_the_place(self):
        r = g.parse_tree('Birth\n1800\nSon of Ana Ormelle\n')
        self.assertEqual((r['events'][0]['date'], r['events'][0]['place']), ('1800', ''))
        self.assertEqual([p['name'] for p in r['parents']], ['Ana Ormelle'])
        self.assertEqual(g.parse_tree('Birth\n1800\nVillefictive\n')['events'][0]['place'], 'Villefictive')


class GapBirthEventPlace(unittest.TestCase):
    def run_gaps(self, place):
        path = os.path.join(tempfile.mkdtemp(), 'd.json')
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(_real_tree(), f)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(g.main(['gaps', '--dump', path, '--surnames', 'Duperray', '--places', place]), 0)
        return out.getvalue()

    def test_the_birth_event_place_closes_the_list_when_there_is_no_summary(self):
        self.assertEqual(self.run_gaps('Elsewhere'), '')
        self.assertEqual(json.loads(self.run_gaps('Villeneuve'))['place'], 'Villeneuve')


class ExportWithoutIds(unittest.TestCase):
    @staticmethod
    def rec(file=None):
        r = dict(g.parse_record(rd('death_fr.html')), record_id='', url='')
        if file:
            r['file'] = file
        return r

    def test_each_record_keeps_its_own_verdict(self):
        recs = [self.rec('a.html'), self.rec('b.html')]
        live = dump(os.path.join(tempfile.mkdtemp(), 'd.json'))
        self.assertEqual(g.judge_record(live, recs[0])['file'], 'a.html')
        verdicts = [{'record_id': '', 'file': 'a.html', 'verdict': 'new', 'why': ''},
                    {'record_id': '', 'file': 'b.html', 'verdict': 'confirms', 'why': ''}]
        self.assertEqual([r['veredicto'] for r in g.export_rows(recs, verdicts)], ['new', 'confirms'])

    def test_a_verdict_that_cannot_be_tied_to_one_record_is_left_out(self):
        verdicts = [{'record_id': '', 'verdict': 'new', 'why': ''}, {'record_id': '', 'verdict': 'confirms', 'why': ''}]
        self.assertEqual([r['veredicto'] for r in g.export_rows([self.rec(), self.rec()], verdicts)], ['', ''])
        same = [{'record_id': '', 'file': 'a.html', 'verdict': 'new', 'why': ''}]
        self.assertEqual([r['veredicto'] for r in g.export_rows([self.rec('a.html'), self.rec('a.html')], same)], ['', ''])


class CompareKeepsTheReadableCopy(unittest.TestCase):
    def test_a_structured_copy_replaces_an_unstructured_row_in_place(self):
        url = CompareResults.L2.rpartition(' | ')[2]
        d = tempfile.mkdtemp()
        p1, p2 = os.path.join(d, 'solano.txt'), os.path.join(d, 'solana.txt')
        with open(p1, 'w', encoding='utf-8') as f:
            f.write('SOLANO VEGA Marta truncated | ' + url + '\n' + CompareResults.L4 + '\n')
        with open(p2, 'w', encoding='utf-8') as f:
            f.write(CompareResults.L2 + '\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(g.main(['compare', p1, p2]), 0)
        rows = [json.loads(l) for l in out.getvalue().splitlines()]
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]['url'], rows[0]['structured'], rows[0]['collection']), (url, True, 'Invented Marriages, 1565-1950'))
        self.assertEqual(rows[0]['found_by'], ['solano', 'solana'])


class SnapshotAgeUnrounded(unittest.TestCase):
    def test_a_minute_past_the_limit_is_stale(self):
        live = SnapshotAge._live(started=1000.0)
        out = g.snapshot_age(live, 24, now=1000.0 + 24 * 3600 + 60)
        self.assertEqual((out['snapshot_age_hours'], out['stale']), (24.0, True))


class BatchNameLookup(unittest.TestCase):
    PEOPLE = [{'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Alba', 'name_surname': 'Zorvalo'},
              {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Luis', 'name_surname': 'Barela'},
              {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Luis', 'name_surname': 'Varela'}]
    RECS = [{'record_id': f'demo/{i}', 'structured': True, 'husband': {'name': 'Luis Barela', 'surname': 'Barela'},
             'wife': {'name': 'Alba Zorvalo', 'surname': 'Zorvalo'}} for i in (1, 2)]

    def test_match_folds_each_stored_name_once_for_all_records(self):
        with tempfile.TemporaryDirectory() as d:
            paths = [os.path.join(d, n) for n in ('dump.json', 'records.jsonl', 'quarantine.txt')]
            for path, text in zip(paths, (json.dumps({'objects': {'people': self.PEOPLE}}),
                                          '\n'.join(json.dumps(r) for r in self.RECS), 'Barela, Varela')):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(text)
            live = g.Live(paths[0], paths[2])
            expected = [g.judge_record(live, r) for r in self.RECS]
            self.assertEqual([r['refs'] for r in expected], [['I1', 'I2']] * 2)
            out = io.StringIO()
            with patch.object(g.nov, '_full_keys', wraps=g.nov._full_keys) as keys, contextlib.redirect_stdout(out):
                g.main(['match', '--records', paths[1], '--dump', paths[0], '--quarantine', paths[2]])
            self.assertEqual(json.loads(out.getvalue())['results'], expected)
            self.assertEqual(keys.call_count, len(self.PEOPLE))


if __name__ == '__main__':
    unittest.main()
