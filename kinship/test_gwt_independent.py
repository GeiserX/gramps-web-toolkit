"""gwt-independent on invented clues: the same wedding under two ARKs is one clue."""
import contextlib, io, json, os, tempfile, unittest
from itertools import permutations
import gwt_independent as I

HEAD = 'hypothesis\tark\tplace\tdate\ttipo\tfolio\tnivel\n'


def run(body, *extra, header=HEAD):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'c.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(header + body)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = I.main(['--clues', path, *extra])
    return code, out.getvalue()


class Independent(unittest.TestCase):
    def test_two_profiles_of_one_wedding_count_once(self):
        _, out = run('H1\t1:1:AAAA-001\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\t1:1:AAAA-002\tvilla\t1805-05-02\tMatrimonio\t\tindice\n')
        assert 'hipotesis\t2 clues, 1 acts' in out

    def test_another_folio_is_another_act(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t13\tacta\n')
        assert 'hipotesis' in out and '2 acts, 2 checked, 1 independent' in out

    def test_index_only_group_is_not_proven(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t\tindice\n')
        assert 'hipotesis' in out and out.count('independencia no comprobada') == 2

    def test_index_cards_with_folios_are_not_checked(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tindice\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t14\tindice\n')
        assert 'hipotesis' in out and '0 checked' in out

    def test_the_same_day_in_other_formats_is_one_act(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t\tacta\n'
                     'H1\tb\tVilla\t2 May 1805\tmatrimonio\t\tacta\n'
                     'H1\tc\tVilla\t2 mayo 1805\tmatrimonio\t\tacta\n'
                     'H1\td\tVilla\t02/05/1805\tmatrimonio\t\tacta\n')
        assert 'hipotesis' in out and '4 clues, 1 acts' in out

    def test_place_marks_and_tipo_words_do_not_split_an_act(self):
        _, out = run('H1\ta\tSaint-Arnoult\t1805-05-02\tmatrimonio\t\tacta\n'
                     'H1\tb\tsaint arnoult\t1805-05-02\tBoda\t\tacta\n')
        assert '2 clues, 1 acts' in out

    def test_an_unreadable_date_or_empty_field_is_never_grouped_or_counted(self):
        _, out = run('H1\ta\tVilla\tcirca 1805\tmatrimonio\t\tacta\n'
                     'H1\tb\tVilla\tcirca 1805\tmatrimonio\t\tacta\n'
                     'H1\tc\t\t1805-05-02\tmatrimonio\t\tacta\n')
        assert '3 acts, 0 checked' in out and out.count('revisar a mano') == 3

    def test_a_row_that_bridges_two_groups_joins_them(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\tc\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n')
        assert '3 clues, 1 acts' in out

    def test_conflicting_explicit_folios_stay_separate_across_empty_folio(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\tc\tVilla\t1805-05-02\tmatrimonio\t13\tacta\n')
        assert 'hipotesis\t3 clues, 2 acts, 2 checked, 1 independent' in out

    def test_conflicting_recto_and_verso_stay_separate_across_unsided_folio(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12r\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t12\tindice\n'
                     'H1\tc\tVilla\t1805-05-02\tmatrimonio\t12v\tacta\n')
        assert 'hipotesis\t3 clues, 2 acts, 2 checked, 1 independent' in out

    def test_ambiguous_index_never_bridges_different_folios(self):
        clues = ('H1\ta\tVillazul\t1805-05-02\tmatrimonio\t12r\tacta\n',
                 'H1\tb\tVillazul\t1805-05-02\tmatrimonio\t12v\tacta\n',
                 'H1\tc\tVillazul\t1805-05-02\tmatrimonio\t12\tindice\n')
        for order in permutations(clues):
            _, out = run(''.join(order))
            assert '2 acts, 2 checked' in out, order

    def outcome(self, rows, explicit=True):
        headers = HEAD.rstrip() + '\toriginal_id\n' if explicit else HEAD
        code, out = run(''.join('\t'.join(row) + '\n' for row in rows), '--json', header=headers)
        self.assertEqual(code, 0)
        return json.loads(out)['H1']

    def test_copies_with_confirmed_shared_id_never_count_twice(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'verified-A'),
                 ('H1', 'copy-b', 'Villazul', '1805-05-02', 'boda', '44v', 'acta', 'verified-A')]
        for order in permutations(clues):
            result = self.outcome(order)
            self.assertEqual((result['acts'], result['independent'], result['verdict']), (1, 1, 'hipotesis'))

    def test_distinct_confirmed_ids_with_same_local_folio_survive_index(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'verified-A'),
                 ('H1', 'copy-b', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'verified-B'),
                 ('H1', 'index', 'Villazul', '1805-05-02', 'boda', '', 'indice', 'verified-A')]
        for order in permutations(clues):
            result = self.outcome(order)
            self.assertEqual((result['independent'], result['verdict']), (2, 'corroborada'))

    def test_index_cannot_supply_identity_for_an_unidentified_read(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', ''),
                 ('H1', 'copy-b', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', 'verified-B'),
                 ('H1', 'index', 'Villazul', '1805-05-02', 'boda', '12r', 'indice', 'verified-A')]
        for order in permutations(clues):
            result = self.outcome(order)
            self.assertEqual((result['independent'], result['verdict']), (1, 'hipotesis'))

    def test_conflicting_metadata_under_same_id_needs_review(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'verified-A'),
                 ('H1', 'copy-b', 'Villazul', '1805-05-03', 'boda', '44v', 'acta', 'verified-A'),
                 ('H1', 'copy-c', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', 'verified-B')]
        for order in permutations(clues):
            result = self.outcome(order)
            self.assertEqual((result['independent'], result['verdict']), (1, 'hipotesis'))
            self.assertTrue(any(g.get('identity_conflict') for g in result['groups']))

    def test_no_ids_different_locator_is_not_proof_of_independence(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta'),
                 ('H1', 'copy-b', 'Villazul', '1805-05-02', 'boda', '44v', 'acta')]
        for order in permutations(clues):
            result = self.outcome(order, explicit=False)
            self.assertEqual((result['acts'], result['checked'], result['independent'], result['verdict']),
                             (2, 2, 1, 'hipotesis'))

    def test_blank_ids_in_explicit_mode_do_not_fall_back_to_legacy(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', ''),
                 ('H1', 'copy-b', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', '')]
        result = self.outcome(clues)
        self.assertEqual((result['checked'], result['independent'], result['verdict']), (2, 0, 'hipotesis'))

    def test_an_unreadable_copy_blocks_its_group(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'verified-a'),
                 ('H1', 'copy-b', 'Villazul', 'circa 1805', 'boda', '44v', 'acta', 'verified-A')]
        result = self.outcome(clues)
        self.assertEqual((result['acts'], result['checked'], result['independent']), (1, 0, 0))

    def test_malformed_identity_input_is_rejected_without_output(self):
        start = 'H1\ta\tVillazul\t1805-05-02\tboda\t12r\tacta'
        base = HEAD.rstrip() + '\toriginal_id'
        for header, row in ((base, start + '\twith space'), (base, start),
                            (base, start + '\tok\textra'), (base + '\toriginal_id', start + '\tx\ty')):
            self.assertEqual(run(row + '\n', '--json', header=header + '\n'), (2, ''))

    def test_same_ark_and_exact_folio_cannot_assert_two_distinct_originals(self):
        clues = [('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', 'f. 12 recto', 'acta', 'id-a'),
                 ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-b')]
        for order in permutations(clues):
            result = self.outcome(order)
            self.assertEqual((result['checked'], result['independent'], result['verdict']), (2, 0, 'hipotesis'))
            self.assertTrue(all(g.get('identity_conflict') for g in result['groups']))

    def test_an_unsided_folio_conflicts_with_either_side_at_one_ark(self):
        for one, other in (('12', '12r'), ('12', '12v'), ('12v', 'f. 12'), ('12r', '12r')):
            clues = [('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', one, 'acta', 'id-a'),
                     ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', other, 'acta', 'id-b')]
            for order in permutations(clues):
                result = self.outcome(order)
                self.assertEqual((result['independent'], result['verdict']), (0, 'hipotesis'), (one, other))
                self.assertTrue(all(g.get('identity_conflict') for g in result['groups']))
        self.assertEqual(I.conflicting_ids([dict(zip(I.COLUMNS + ('original_id',), row)) for row in (
            ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-a'),
            ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-a'),
            ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12v', 'acta', 'id-b'))]), set())

    def test_a_missing_cell_in_any_column_is_rejected(self):
        header = 'original_id\thypothesis\tark\tplace\tdate\ttipo\tnivel\tfolio\n'
        row = 'id-a\tH1\tbook-7\tVillazul\t1805-05-02\tboda\tacta'
        self.assertEqual(run(row + '\n', '--json', header=header), (2, ''))
        code, out = run(row + '\t\n', '--json', header=header)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['H1']['clues'], 1)

    def test_sharing_a_book_ark_with_different_folios_is_not_a_conflict(self):
        clues = [('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-a'),
                 ('H1', 'book-7', 'Villazul', '1805-05-02', 'boda', '12v', 'acta', 'id-b')]
        self.assertEqual(self.outcome(clues)['independent'], 2)
        self.assertEqual(self.outcome([(*row[:5], '', *row[6:]) for row in clues])['independent'], 2)
        self.assertEqual(self.outcome([(*row[:5], f'folio 12r acta {i}', *row[6:])
                                       for i, row in enumerate(clues, 4)])['independent'], 2)

    def test_exact_written_dates_still_parse(self):
        for value in ('1805-5-2', '02/05/1805', '2 de mayo de 1805', '2 may. 1805'):
            self.assertEqual(I.iso_date(value), '1805-05-02', value)

    def test_doubtful_days_never_become_exact(self):
        for value in ('circa 1805-05-02', '1805-05-02?', '1805-05-02 (approx)', '2 May 1805?',
                      '1805-05-02 a 1805-05-03', 'c. 2 mayo 1805'):
            with self.subTest(value=value):
                self.assertIsNone(I.iso_date(value))
                clues = [('H1', 'copy-a', 'Villazul', value, 'boda', '12r', 'acta', 'id-a'),
                         ('H1', 'copy-b', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', 'id-b')]
                self.assertEqual(self.outcome(clues)['independent'], 1)

    def test_id_is_consistent_across_hypotheses(self):
        first = ('H1', 'book-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-a')
        other = ('H1', 'book-b', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', 'id-b')
        for date, expected in (('1805-05-03', (1, 0)), ('1805-05-02', (2, 1))):
            last = ('H2', *first[1:3], date, *first[4:])
            for rows in permutations((first, other, last)):
                header = HEAD.rstrip() + '\toriginal_id\n'
                _, out = run(''.join('\t'.join(row) + '\n' for row in rows), '--json', header=header)
                result = json.loads(out)
                self.assertEqual(tuple(result[name]['independent'] for name in ('H1', 'H2')), expected)

    def test_an_original_id_with_spaces_around_it_reads_as_the_same_id(self):
        clues = [('H1', 'copy-a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', ' verified-A'),
                 ('H1', 'copy-b', 'Villazul', '1805-05-02', 'boda', '44v', 'acta', 'VERIFIED-a ')]
        result = self.outcome(clues)
        self.assertEqual((result['acts'], result['independent']), (1, 1))

    def test_text_output_names_the_identity_state(self):
        rows = [('H1', 'a', 'Villazul', '1805-05-02', 'boda', '12r', 'acta', 'id-a'),
                ('H1', 'b', 'Villazul', '1805-05-03', 'boda', '12v', 'acta', 'id-a'),
                ('H1', 'c', 'Villazul', '1810-05-02', 'bautismo', '21', 'acta', '')]
        header = HEAD.rstrip() + '\toriginal_id\n'
        code, out = run(''.join('\t'.join(row) + '\n' for row in rows), header=header)
        self.assertEqual(code, 0)
        self.assertIn('H1\thipotesis\t3 clues, 2 acts, 2 checked, 0 independent', out)
        self.assertIn('  a + b  identidad en conflicto, revisar a mano', out)
        self.assertIn('  c  identidad del original no comprobada', out)

    def test_two_spellings_of_one_folio_are_one_act_and_do_not_corroborate(self):
        for one, other in (('f. 12 recto', '12r'), ('f. 12', '12'), ('12 vto', '12v'), ('12', '12r'), ('12v', '12'),
                           ('f\u00ba 12 r', '12 r\u00ba'), ('12\u00ba r', 'fol. 12 ro'), ('folio 012 vuelto', '12 v\u00ba')):
            _, out = run('H1\tA\tExampletown\t1805-05-02\tmarriage\t%s\tacta\n' % one
                         + 'H1\tB\tExampletown\t1805-05-02\tmarriage\t%s\tacta\n' % other)
            assert 'hipotesis\t2 clues, 1 acts' in out, (one, other)

    def test_every_written_form_of_a_side_is_read(self):
        for text in ('12r', '12 R.', 'f. 12 recto', 'fol. 12 r', 'F.12R', '12 ro', '12 r\u00ba', 'f\u00ba 12 r', '12\u00ba r', 'folio 012 r'):
            assert I.folio_ref(text) == (12, 'r'), text
        for text in ('12v', '12 verso', '12 vto', '12 vto.', '12 vuelto', '12 v\u00ba', '12 vo', 'f. 12 v'):
            assert I.folio_ref(text) == (12, 'v'), text
        assert I.folio_ref('f. 12') == I.folio_ref('12') == (12, None)

    def test_recto_and_verso_separate_clues_without_proving_two_originals(self):
        assert not I.same_folio('12 verso', '12r') and not I.same_folio('12 vto', '12 recto')
        _, out = run('H1\tA\tExampletown\t1805-05-02\tmarriage\t12r\tacta\n'
                     'H1\tB\tExampletown\t1805-05-02\tmarriage\t12v\tacta\n')
        assert 'hipotesis' in out and '2 acts, 2 checked, 1 independent' in out
        _, out = run('H1\tA\tExampletown\t1805-05-02\tmarriage\t12\tacta\n'
                     'H1\tB\tExampletown\t1805-05-02\tmarriage\t13\tacta\n')
        assert 'hipotesis' in out and '2 acts, 2 checked, 1 independent' in out

    def test_a_book_or_act_prefix_is_never_cut_off(self):
        for text in ('libro 2 f. 12 r', 'acta 7', '12r bis', '12 rv', 'f. 12 recto verso', '12 r 14', 'libro 2'):
            assert I.folio_ref(text) is None, text
        assert not I.same_folio('libro 2 f. 12 r', 'libro 3 f. 12 r') and not I.same_folio('libro 2 f. 12 r', '12r')
        assert I.same_folio('Libro 2 f. 12 r', 'libro 2 f. 12 R')  # the same words, compared folded

    def test_qualified_dates_are_not_exact_evidence(self):
        assert I.iso_date('2 de mayo de 1805') == '1805-05-02'
        for date in ('circa 1805-05-02', '2 May 1805?', 'before 02/05/1805', '2 unknown May 1805'):
            self.assertIsNone(I.iso_date(date))
        _, out = run('H1\ta\tVilla\t1805-05-02\tboda\t12\tacta\n'
                     'H1\tb\tVilla\tbefore 1806-01-01\tboda\t15\tacta\n')
        self.assertIn('hipotesis', out)
        self.assertIn('1 checked', out)

    def test_a_day_that_never_existed_is_not_read(self):
        for text in ('1805-02-31', '31/02/1805', '31 February 1805', '1805-02-29', '1805-04-31', '1805-05-00'):
            assert I.iso_date(text) is None, text
        assert I.iso_date('1804-02-29') == '1804-02-29' and I.iso_date('29/02/1804') == '1804-02-29'
        _, out = run('H2\tC\tExampletown\t1805-02-31\tmarriage\t12r\tacta\n'
                     'H2\tD\tExampletown\t1805-03-02\tmarriage\t13r\tacta\n')
        assert 'hipotesis' in out and 'corroborada' not in out

    def test_two_checked_acts_corroborate_and_one_does_not(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t\tacta\n'
                     'H2\tc\tVilla\t1812-01-01\tbautismo\t\tacta\n')
        assert 'H1\tcorroborada' in out and 'H2\thipotesis' in out

    def test_json_and_bad_input(self):
        code, out = run('H1\ta\tVilla\t1805-01-01\tmatrimonio\t\tacta\n', '--json')
        assert code == 0 and '"checked": 1' in out
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'c.tsv')
            open(path, 'w').write('hypothesis\tark\n')
            with contextlib.redirect_stderr(io.StringIO()):
                assert I.main(['--clues', path]) == 2


if __name__ == '__main__':
    unittest.main()


def test_unsided_folio_cannot_certify_two_distinct_originals_on_same_ark():
    for side in ('f. 12 recto', '12v'):
        clues = [('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', '12', 'acta', 'id-a'),
                 ('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', side, 'acta', 'id-b')]
        for ordered in permutations(clues):
            code, output = run(''.join('\t'.join(row) + '\n' for row in ordered), '--json',
                               header=HEAD.rstrip() + '\toriginal_id\n')
            result = json.loads(output)['H1']
            assert code == 0 and result['independent'] == 0
            assert all(g.get('identity_conflict') for g in result['groups'])


def test_unsided_reference_with_same_id_as_one_side_does_not_conflict_with_other_side():
    for a, b in (('12r', '12v'), ('12v', '12r')):
        clues = [('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', a, 'acta', 'id-a'),
                 ('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', b, 'acta', 'id-b'),
                 ('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', '12', 'acta', 'id-a')]
        for ordered in permutations(clues):
            code, output = run(''.join('\t'.join(row) + '\n' for row in ordered), '--json',
                               header=HEAD.rstrip() + '\toriginal_id\n')
            result = json.loads(output)['H1']
            assert code == 0 and result['independent'] == 2
            assert not any(g.get('identity_conflict') for g in result['groups'])


def test_unresolved_unsided_id_still_conflicts_with_both_sides_and_another_unsided_id():
    clues = [('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', folio, 'acta', identity)
             for folio, identity in [('12r', 'id-a'), ('12v', 'id-b'), ('12', 'id-c'), ('12', 'id-d')]]
    for ordered in permutations(clues):
        code, output = run(''.join('\t'.join(row) + '\n' for row in ordered), '--json',
                           header=HEAD.rstrip() + '\toriginal_id\n')
        result = json.loads(output)['H1']
        assert code == 0 and result['independent'] == 0
        assert all(g.get('identity_conflict') for g in result['groups'])


def test_unsided_reference_does_not_resolve_id_claiming_both_sides():
    clues = [('H1', 'example-book', 'Villazul', '1805-05-02', 'boda', folio, 'acta', identity)
             for folio, identity in [('12r', 'id-a'), ('12v', 'id-a'), ('12', 'id-a'), ('12v', 'id-b')]]
    for ordered in permutations(clues):
        code, output = run(''.join('\t'.join(row) + '\n' for row in ordered), '--json',
                           header=HEAD.rstrip() + '\toriginal_id\n')
        result = json.loads(output)['H1']
        assert code == 0 and result['independent'] == 0
        assert all(g.get('identity_conflict') for g in result['groups'])


def test_incompatible_or_unreadable_act_cannot_anchor_unsided_copy():
    base = ('Villazul', '1805-01-01', 'boda')
    for metadata in (('Villazul', '1805-01-02', 'boda'),
                     ('Almarzo', '1805-01-01', 'boda'),
                     ('Villazul', '1805-01-01', 'bautismo'),
                     ('Villazul', '1805-01-01?', 'boda')):
        for anchored, opposite in (('12r', '12v'), ('12v', '12r')):
            clues = [('H1', 'example-book', *base, '12', 'acta', 'id-a'),
                     ('H1', 'example-book', *metadata, anchored, 'acta', 'id-a'),
                     ('H1', 'example-book', *base, opposite, 'acta', 'id-b'),
                     ('H1', 'example-book', *base, '13r', 'acta', 'id-c')]
            for ordered in permutations(clues):
                code, output = run(''.join('\t'.join(row) + '\n' for row in ordered), '--json',
                                   header=HEAD.rstrip() + '\toriginal_id\n')
                result = json.loads(output)['H1']
                assert code == 0 and result['independent'] == 1, metadata
                assert result['verdict'] == 'hipotesis'


def test_identically_unreadable_events_cannot_anchor_a_side():
    clues = [('H1', 'example-book', 'Villazul', date, 'boda', folio, 'acta', identity)
             for date, folio, identity in [('1805-01-01?', '12', 'id-a'), ('1805-01-01?', '12r', 'id-a'),
                                            ('1805-01-01', '12v', 'id-b'), ('1805-01-01', '13r', 'id-c')]]
    code, output = run(''.join('\t'.join(row) + '\n' for row in clues), '--json',
                       header=HEAD.rstrip() + '\toriginal_id\n')
    result = json.loads(output)['H1']
    assert code == 0 and result['independent'] == 1 and result['verdict'] == 'hipotesis'
