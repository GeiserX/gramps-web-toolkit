import json, os, unittest, tempfile, io, contextlib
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
        self.assertEqual(sorted(x['gramps_id'] for x in t), ['I2', 'I4', 'I7'])

    def test_place_closes_the_list(self):
        self.assertEqual([x['gramps_id'] for x in g.gaps(self.live, ['Duperray'], ['Elsewhere'])], [])
        self.assertEqual([x['gramps_id'] for x in g.gaps(self.live, ['Duperray'], ['Villeneuve'])], ['I4'])

    def test_seen_tasks_are_left_out(self):
        self.assertEqual(g.gaps(self.live, ['Duperray'], seen=['gap-I4']), [])

    def test_private_people_are_flagged(self):
        self.assertTrue(g.gaps(self.live, ['Other'])[0]['private'])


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
        self.assertIn('tebar', g.variants('Thebar'))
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


if __name__ == '__main__':
    unittest.main()
