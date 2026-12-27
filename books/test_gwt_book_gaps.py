import os, sys, tempfile
import pytest
sys.path.insert(0, os.path.dirname(__file__))
import gwt_book_gaps as G

HEADER = 'book\tplace\tfirst_year\tlast_year\ttotal\ttipo\n'
ROWS = [
    ('B1', 'Beniel', '1700', '1795', '300', 'baptisms'),
    ('B2', 'Beniel', '1803', '1850', '200', 'baptisms'),
    ('B3', 'Beniel', '1780', '1799', '250', 'marriages'),
    ('B4', 'Orihuela', '1750', '1760', '90', 'baptisms'),
    ('B5', 'beniel', '1840', '1860', '90', 'Baptisms'),
]


def sheet(rows=None, header=HEADER):
    rows = ROWS if rows is None else rows
    p = os.path.join(tempfile.mkdtemp(), 'b.tsv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header + ''.join('\t'.join(r) + '\n' for r in rows))
    return p


def test_an_old_sheet_with_register_kinds_in_kind_still_reads():
    rows = [('B1', 'Beniel', '1700', '1795', '300', 'baptisms'), ('B3', 'Beniel', '1780', '1799', '250', 'marriages')]
    books = G.read_sheet(sheet(rows, header='book\tplace\tfirst_year\tlast_year\ttotal\tkind\n'))
    assert [b['kind'] for b in books] == ['baptisms', 'marriages']


def test_a_queue_kind_column_is_not_a_register_kind():
    rows = [('B1', 'Beniel', '1700', '1795', '300', 'indice')]
    books = G.read_sheet(sheet(rows, header='book\tplace\tfirst_year\tlast_year\ttotal\tkind\n'))
    assert [b['kind'] for b in books] == ['']


def test_a_bad_year_names_its_line():
    rows = [('B1', 'Beniel', 'x', '1795', '300', 'baptisms')]
    try:
        G.read_sheet(sheet(rows))
    except SystemExit as exc:
        assert 'line 2' in str(exc)
    else:
        raise AssertionError('a bad year is refused')


def rep(**kw):
    return {(i['place'], i['kind']): i for i in G.report(G.read_sheet(sheet()), **kw)}

def test_a_one_sided_bound_outside_the_books_is_a_backwards_range():
    rows = [('B1', 'Exampleville', '1700', '1795', '300', 'baptisms')]
    books = G.read_sheet(sheet(rows))
    with pytest.raises(ValueError, match='backwards'):
        G.report(books, lo=1901)
    with pytest.raises(ValueError, match='backwards'):
        G.report(books, hi=1600)


def test_backwards_and_bad_bounds_exit_2_before_output(capsys):
    rows = [('B1', 'Exampleville', '1700', '1795', '300', 'baptisms')]
    books = sheet(rows)
    for argv in (('--books', books, '--json', '--from', '1901'),
                 ('--books', books, '--json', '--to', '1600'),
                 ('--books', books, '--json', '--from', '1901', '--to', '1600')):
        code, streams = run(capsys, *argv)
        assert code == 2
        assert not streams.out and 'gwt-book-gaps:' in streams.err


def run(capsys, *argv):
    code = G.main(list(argv))
    return code, capsys.readouterr()


def test_merge_joins_overlapping_and_touching_spans():
    assert G.merge([(1800, 1810), (1811, 1820), (1805, 1812), (1900, 1901)]) == [(1800, 1820), (1900, 1901)]
    assert G.merge([(5, 9), (1, 3)]) == [(1, 3), (5, 9)]
    assert G.merge([(1, 10), (2, 3)]) == [(1, 10)]


def test_touching_spans_are_one_run():
    assert G.merge([(1800, 1810), (1811, 1820)]) == [(1800, 1820)]
    assert G.merge([(1800, 1810), (1812, 1820)]) == [(1800, 1810), (1812, 1820)]


def test_gaps_between_covered_spans_inside_the_range():
    assert G.gaps_between([(1700, 1795), (1803, 1850)], 1700, 1850) == [(1796, 1802)]
    assert G.gaps_between([(1700, 1795)], 1690, 1800) == [(1690, 1699), (1796, 1800)]
    assert G.gaps_between([(1700, 1795)], 1710, 1790) == []
    assert G.gaps_between([], 1700, 1710) == [(1700, 1710)]
    assert G.gaps_between([(1700, 1799)], 1700, 1800) == [(1800, 1800)]
    assert G.gaps_between([(1500, 1600), (1650, 1700)], 1690, 1800) == [(1701, 1800)]
    assert G.gaps_between([(1900, 1950)], 1700, 1800) == [(1700, 1800)]


def test_the_beniel_baptism_gap_is_found():
    item = rep()[('Beniel', 'baptisms')]
    assert item['gaps'] == [[1796, 1802]]
    assert item['range'] == [1700, 1860]
    assert item['covered'] == [[1700, 1795], [1803, 1860]]
    assert item['books'] == ['B1', 'B2', 'B5']


def test_kinds_and_places_are_separate_and_filters_ignore_case():
    got = rep()
    assert ('Beniel', 'marriages') in got and ('Orihuela', 'baptisms') in got
    only = G.report(G.read_sheet(sheet()), place='BENIEL', kind='marriages')
    assert [(i['place'], i['kind']) for i in only] == [('Beniel', 'marriages')]


def test_from_and_to_bound_the_range():
    item = rep(lo=1790, hi=1810)[('Beniel', 'baptisms')]
    assert item['gaps'] == [[1796, 1802]] and item['range'] == [1790, 1810]


def test_a_sheet_without_a_kind_column_has_an_empty_kind():
    path = sheet([('B1', 'Beniel', '1700', '1750', '10')], 'book\tplace\tfirst_year\tlast_year\ttotal\n')
    assert [i['kind'] for i in G.report(G.read_sheet(path))] == ['']


def test_the_map_has_a_character_per_year():
    item = G.report(G.read_sheet(sheet()), place='Beniel', kind='baptisms', lo=1790, hi=1809)[0]
    assert G.draw(item) == ['1790s ######....', '1800s ...#######']


def test_text_and_exit_codes(capsys):
    code, out = run(capsys, '--books', sheet(), '--place', 'Beniel', '--kind', 'baptisms')
    assert code == 1
    assert 'Beniel\tbaptisms\t1700-1860\tcovered 1700-1795, 1803-1860\tgaps 1796-1802' in out.out
    code, out = run(capsys, '--books', sheet(), '--place', 'Orihuela')
    assert code == 0 and 'gaps none' in out.out
    code, out = run(capsys, '--books', '/nonexistent/b.tsv')
    assert code == 2 and 'gwt-book-gaps' in out.err


def test_json_and_map_flags(capsys):
    code, out = run(capsys, '--books', sheet(), '--place', 'Orihuela', '--json')
    assert code == 0 and '"gaps": []' in out.out
    code, out = run(capsys, '--books', sheet(), '--place', 'Orihuela', '--map')
    assert '1750s' in out.out and '#' in out.out


def test_the_map_stops_at_the_range():
    item = G.report(G.read_sheet(sheet()), place='Beniel', kind='baptisms', lo=1795, hi=1804)[0]
    assert G.draw(item) == ['1790s #....     ', '1800s ...##     ']


def test_parish_cover_does_not_borrow_another_parish_or_unlabelled_books(capsys):
    rows = [
        ('B1', 'Exampletown', '1740', '1760', '100', 'marriages', 'River Parish'),
        ('B2', 'Exampletown', '1740', '1749', '100', 'marriages', 'Hill Parish'),
        ('B3', 'Exampletown', '1752', '1760', '100', 'marriages', 'Hill Parish'),
        ('B4', 'Exampletown', '1750', '1751', '100', 'marriages', ''),
    ]
    path = sheet(rows, HEADER.rstrip('\n') + '\tparish\n')
    args = ('--books', path, '--place', 'Exampletown', '--kind', 'marriages', '--from', '1740', '--to', '1760')
    code, out = run(capsys, *args, '--parish', 'hill parish')
    assert code == 1 and 'gaps 1750-1751' in out.out
    code, out = run(capsys, *args, '--parish', 'hill parish', '--json')
    assert code == 1 and '"status": "gap"' in out.out
    code, out = run(capsys, *args, '--parish', 'River Parish', '--json')
    assert code == 0 and '"status": "covered"' in out.out
    code, out = run(capsys, *args, '--parish', 'Unlisted Parish', '--json')
    assert code == 1 and '"status": "unknown"' in out.out


def test_parish_filter_without_a_named_parish_column_returns_unknown(capsys):
    code, out = run(capsys, '--books', sheet(), '--place', 'Beniel', '--kind', 'baptisms',
                    '--from', '1700', '--to', '1795', '--parish', 'Example Parish', '--map')
    assert code == 1 and 'coverage unknown' in out.out and '####' not in out.out


def test_parish_mode_refuses_a_call_without_what_it_needs(capsys):
    import pytest
    ok = ['--books', sheet(), '--place', 'Beniel', '--kind', 'baptisms', '--from', '1700', '--to', '1795']
    for drop in ('--place', '--kind', '--from', '--to'):
        args = list(ok)
        i = args.index(drop)
        del args[i:i + 2]
        with pytest.raises(SystemExit) as e:
            G.main(args + ['--parish', 'Example Parish'])
        assert e.value.code == 2
    for bad in (['--parish', '  '], ['--parish', 'Example Parish', '--from', '1800']):
        with pytest.raises(SystemExit) as e:
            G.main(ok + bad)
        assert e.value.code == 2


def test_a_backwards_span_names_its_line():
    rows = [('B1', 'Beniel', '1795', '1700', '300', 'baptisms')]
    try:
        G.read_sheet(sheet(rows))
    except SystemExit as exc:
        assert 'line 2' in str(exc) and 'after last_year' in str(exc)
    else:
        raise AssertionError('a backwards span is refused')


@pytest.mark.parametrize(('english', 'spanish'), [
    ('baptisms', 'Bautísmos'), ('burials', 'Entierros'), ('deaths', 'Defunciones'),
    ('births', 'Nacimientos'), ('marriages', 'Matrimonios'),
])
def test_kind_aliases_match_and_merge_only_equivalent_registers(capsys, english, spanish):
    import json
    path = sheet([
        ('B1', 'Villazul', '1700', '1700', '1', spanish, 'River Parish'),
        ('B2', 'Villazul', '1701', '1701', '1', english, 'River Parish'),
    ], HEADER.rstrip('\n') + '\tparish\n')
    args = ('--books', path, '--place', 'villazul', '--parish', 'river parish',
            '--from', '1700', '--to', '1701', '--json')
    for query in (english, spanish.upper()):
        code, result = run(capsys, *args, '--kind', query)
        data = json.loads(result.out)[0]
        assert code == 0 and data['status'] == 'covered'
        assert data['covered'] == [[1700, 1701]] and data['books'] == ['B1', 'B2']
        assert data['kind'] == spanish
    assert [item['kind'] for item in G.report(G.read_sheet(path))] == [spanish]


def test_close_or_unknown_register_kinds_stay_separate(capsys):
    import json
    path = sheet([
        ('B1', 'Villazul', '1700', '1700', '1', 'Defunciones', 'River Parish'),
        ('B2', 'Villazul', '1700', '1700', '1', 'Nacimientos', 'River Parish'),
        ('B3', 'Villazul', '1700', '1700', '1', 'bautismos y defunciones', 'River Parish'),
        ('B4', 'Villazul', '1700', '1700', '1', 'Tómas de razón', 'River Parish'),
    ], HEADER.rstrip('\n') + '\tparish\n')
    args = ('--books', path, '--place', 'Villazul', '--parish', 'River Parish',
            '--from', '1700', '--to', '1700', '--json')
    for query in ('burials', 'baptisms', 'bautismo', 'death', 'otro', '   '):
        code, result = run(capsys, *args, '--kind', query)
        data = json.loads(result.out)[0]
        assert code == 1 and data['status'] == 'unknown' and data['covered'] == []
    for query, book in [('TOMAS DE RAZON', 'B4'), ('bautismos y defunciones', 'B3')]:
        code, result = run(capsys, *args, '--kind', query)
        assert code == 0 and json.loads(result.out)[0]['books'] == [book]


def test_require_match_distinguishes_unknown_gap_and_covered_at_town_scope(capsys):
    import json
    path = sheet([
        ('B1', 'Villazul', '1700', '1701', '2', 'Bautismos'),
        ('B2', 'Villazul', '1703', '1703', '1', 'baptisms'),
        ('B3', 'Otro Lugar', '1700', '1703', '4', 'entierros'),
    ])
    args = ('--books', path, '--place', 'Villazul', '--kind', 'burials', '--from', '1700', '--to', '1703')
    code, output = run(capsys, *args, '--json')
    assert code == 0 and json.loads(output.out) == []
    code, output = run(capsys, *args, '--json', '--require-match')
    assert code == 1 and json.loads(output.out) == [
        {'place': 'Villazul', 'kind': 'burials', 'status': 'unknown', 'books': [],
         'covered': [], 'gaps': [], 'range': [1700, 1703]}]
    code, output = run(capsys, *args, '--map', '--require-match')
    assert code == 1 and 'coverage unknown (no matching books)' in output.out and '#' not in output.out
    for last, expected, rc in [('1701', 'covered', 0), ('1703', 'gap', 1)]:
        code, output = run(capsys, '--books', path, '--place', 'Villazul', '--kind', 'baptisms',
                           '--from', '1700', '--to', last, '--json', '--require-match')
        result, = json.loads(output.out)
        assert (code, result['status']) == (rc, expected)
        assert result['books'] == ['B1', 'B2']


def test_require_match_refuses_missing_or_blank_scope(capsys):
    args = ['--books', sheet(), '--require-match', '--place', 'Villazul', '--kind', 'burials',
            '--from', '1700', '--to', '1703']
    for field, replacement in [('--place', ' '), ('--kind', '\t'), ('--from', '1800')]:
        for skip in (False, True):
            bad = args.copy()
            i = bad.index(field)
            if skip:
                del bad[i:i+2]
            else:
                bad[i+1] = replacement
            with pytest.raises(SystemExit) as exc:
                G.main(bad)
            assert exc.value.code == 2
            result = capsys.readouterr()
            assert not result.out and '--require-match needs' in result.err


@pytest.mark.parametrize('header, problem', [
    ('', 'missing'),
    ('\t \t\n', 'missing'),
    ('source\tlocality\n', 'missing'),
    ('book\tfirst_year\tlast_year\n', 'place'),
    ('place\tfirst_year\tlast_year\n', 'book'),
    ('book\tplace\tlast_year\n', 'first_year'),
    ('book\tplace\tfirst_year\n', 'last_year'),
    ('book\tplace\tfirst_year\tFirst Year\tlast_year\n', 'duplicate'),
    ('book\tplace\tfirst_year\tlast_year\ttipo\tTipo\n', 'duplicate'),
    ('book\tplace\tfirst_year\tlast_year\tkind\tKínd\n', 'duplicate'),
])
def test_strict_catalogue_rejects_invalid_header_without_coverage_json(capsys, header, problem):
    path = sheet([], header=header)
    code, result = run(capsys, '--books', path, '--place', 'Villazul', '--kind', 'baptisms',
                       '--from', '1800', '--to', '1801', '--require-match', '--json')
    assert code == 2 and not result.out
    assert 'line 1' in result.err and problem in result.err


@pytest.mark.parametrize('suffix', ['', '\ttipo', '\tkind', '\tparish', '\ttipo\tkind'])
def test_strict_header_only_catalogue_still_reports_unknown(capsys, suffix):
    import json
    path = sheet([], header='book\tplace\tfirst_year\tlast_year' + suffix + '\n')
    code, result = run(capsys, '--books', path, '--place', 'Villazul', '--kind', 'baptisms',
                       '--from', '1800', '--to', '1801', '--require-match', '--json')
    assert code == 1 and json.loads(result.out)[0]['status'] == 'unknown'
    assert not result.err


def test_legacy_no_match_catalogue_behaves_as_before(capsys):
    code, result = run(capsys, '--books', sheet([], header='source\tlocality\n'), '--json')
    assert code == 0 and result.out.strip() == '[]'


def test_strict_catalogue_accepts_bom_and_tipo_precedence(capsys):
    import json
    header = '\ufeffbook\tplace\tfirst_year\tlast_year\ttipo\tkind\n'
    path = sheet([('Z1', 'Villazul', '1800', '1801', 'Bautismos', 'indice')], header=header)
    code, result = run(capsys, '--books', path, '--place', 'Villazul', '--kind', 'baptisms',
                       '--from', '1800', '--to', '1801', '--require-match', '--json')
    assert code == 0 and json.loads(result.out)[0]['books'] == ['Z1']


@pytest.fixture
def copy_query(tmp_path):
    import json

    catalogue = sheet([
        ('test-greffe', 'Zorvalo', '1645', '1671', '300', 'burials', 'Quirell'),
        ('test-communal', 'Zorvalo', '1645', '1668', '300', 'entierros', 'Quirell'),
        ('test-other-parish', 'Zorvalo', '1645', '1671', '300', 'burials', 'Brineda'),
        ('test-other-kind', 'Zorvalo', '1645', '1671', '300', 'baptisms', 'Quirell'),
    ], header=HEADER.rstrip('\n') + '\tparish\n')
    path = tmp_path / 'copy-evidence.json'
    observations = [
        {'book': 'test-greffe', 'type': 'observed-jump', 'from': '1669-11-12', 'to': '1670-01-14',
         'left': 'v12r line 3', 'right': 'v12r line 4'},
        {'book': 'test-communal', 'type': 'detail-rubric', 'from': '1645-01-01', 'to': '1671-12-31',
         'left': 'detail-demo', 'right': 'detail-demo'},
    ]
    path.write_text(json.dumps(observations), encoding='utf-8')
    query = ('--books', catalogue, '--place', 'Zorvalo', '--parish', 'Quirell', '--kind', 'burials')
    return query, path, observations


def test_exact_day_keeps_title_rubric_and_internal_jump_separate(copy_query, capsys):
    import json

    query, path, _ = copy_query
    plain, out = run(capsys, *query, '--on', '1669-12-30', '--json')
    assert plain == 0
    assert [(row['book'], row['status']) for row in json.loads(out.out)['copies']] == [
        ('test-greffe', 'catalogued'), ('test-communal', 'unknown')]
    code, streams = run(capsys, *query, '--on', '1669-12-30', '--copy-evidence', str(path), '--json')
    assert code == 0 and not streams.err
    result = json.loads(streams.out)
    assert result['proves_target_absent'] is result['proves_target_exists'] is False
    greffe, communal = result['copies']
    assert greffe['book'] == 'test-greffe' and greffe['status'] == 'observed-gap' and greffe['title_lists_year']
    assert greffe['observed_jumps'][0]['left'] == 'v12r line 3' and not greffe['detail_rubrics']
    assert communal['book'] == 'test-communal' and communal['status'] == 'candidate-other-copy'
    assert not communal['title_lists_year'] and not communal['observed_jumps'] and communal['detail_rubrics']
    _, text_output = run(capsys, *query, '--on', '1669-12-30', '--copy-evidence', str(path))
    assert 'not proof of act presence or absence' in text_output.out
    assert 'v12r line 3 -> v12r line 4' in text_output.out


@pytest.mark.parametrize('day', ('1669-11-12', '1670-01-14'))
def test_neither_observed_endpoint_is_in_the_jump(copy_query, capsys, day):
    import json

    query, path, _ = copy_query
    code, streams = run(capsys, *query, '--on', day, '--copy-evidence', str(path), '--json')
    assert code == 0
    assert [c['status'] for c in json.loads(streams.out)['copies']] == ['catalogued', 'rubric-candidate']


def test_rubric_and_gap_can_both_apply_to_one_copy_without_erasing_either(copy_query, capsys):
    import json

    query, path, marks = copy_query
    marks.append(dict(marks[1], book='test-greffe', **{'from': '1669-12-30', 'to': '1669-12-30'}))
    path.write_text(json.dumps(marks), encoding='utf-8')
    code, streams = run(capsys, *query, '--on', '1669-12-30', '--copy-evidence', str(path), '--json')
    assert code == 0
    greffe = json.loads(streams.out)['copies'][0]
    assert greffe['status'] == 'observed-gap' and greffe['observed_jumps'] and greffe['detail_rubrics']


@pytest.mark.parametrize('change', [dict(book='unknown-book'), dict(right='v12r line 3'), dict(left=''),
                                    {'from': '1689-01-01'}, {'from': '16691112'}, dict(type='candidate')])
def test_rejects_unbound_or_impossible_observation(copy_query, capsys, change):
    import json

    query, path, marks = copy_query
    marks[0].update(change)
    path.write_text(json.dumps(marks), encoding='utf-8')
    code, streams = run(capsys, *query, '--on', '1669-12-30', '--copy-evidence', str(path), '--json')
    assert code == 2 and not streams.out and 'gwt-book-gaps:' in streams.err


def test_exact_day_cannot_change_the_annual_report_or_use_ambiguous_scope(copy_query, capsys):
    import json

    query, path, _ = copy_query
    code, streams = run(capsys, *query, '--from', '1669', '--to', '1669', '--json')
    assert code == 0 and json.loads(streams.out)[0]['gaps'] == []
    for args in ((*query, '--copy-evidence', str(path)), (*query, '--on', '1669-12-30', '--map'),
                 (*query[:4], '--kind', 'burials', '--on', '1669-12-30')):
        with pytest.raises(SystemExit) as err:
            G.main(args)
        assert err.value.code == 2
        assert not capsys.readouterr().out


def strict_result(capsys, rows, parish, header=HEADER.rstrip('\n') + '\tparish\n'):
    import json
    args = ['--books', sheet(rows, header), '--place', 'Zorvalo', '--kind', 'baptisms',
            '--from', '1700', '--to', '1701', '--require-match', '--json']
    if parish:
        args += ['--parish', 'Quirell']
    code, output = run(capsys, *args)
    result, = json.loads(output.out)
    return code, result


@pytest.mark.parametrize('parish', [False, True])
@pytest.mark.parametrize('blank', ['', '   '])
def test_strict_coverage_needs_a_book_id(capsys, parish, blank):
    rows = [
        ('B1', 'Zorvalo', '1700', '1700', '1', 'baptisms', 'Quirell'),
        (blank, 'Zorvalo', '1701', '1701', '1', 'Bautismos', 'Quirell'),
    ]
    code, result = strict_result(capsys, rows, parish)
    assert (code, result['status'], result['books']) == (1, 'gap', ['B1'])
    assert result['covered'] == [[1700, 1700]] and result['gaps'] == [[1701, 1701]]
    code, result = strict_result(capsys, rows + [('B2', 'Zorvalo', '1701', '1701', '1', 'bautismos', 'Quirell')], parish)
    assert (code, result['status'], result['books']) == (0, 'covered', ['B1', 'B2'])
    code, result = strict_result(capsys, rows[1:], parish)
    assert (code, result['status'], result['covered']) == (1, 'unknown', [])


@pytest.mark.parametrize('parish', [False, True])
@pytest.mark.parametrize('row', [
    ('B9', '', '1700', '1701', '1', 'baptisms', 'Quirell'),
    ('B9', 'Zorvalo', '1700', '1701', '1', ' ', 'Quirell'),
    ('B9', 'Zorvalo', '1700', '1701', '1', 'Brineda', 'Quirell'),
    ('B9', 'Zorvalo', '1700', '1701'),
])
def test_strict_coverage_ignores_incomplete_or_unknown_rows(capsys, parish, row):
    code, result = strict_result(capsys, [row], parish)
    assert (code, result['status'], result['books'], result['covered']) == (1, 'unknown', [], [])


def test_legacy_listing_still_counts_a_row_without_a_book_id():
    rows = [('', 'Zorvalo', '1700', '1701', '1', 'baptisms')]
    assert G.report(G.read_sheet(sheet(rows)))[0]['covered'] == [[1700, 1701]]


REMARK_HEADER = HEADER.rstrip('\n') + '\tremarques\n'


def remark_books(rows):
    return G.read_sheet(sheet(rows, header=REMARK_HEADER))


def test_a_unit_that_declares_lacunae_does_not_claim_those_years():
    """The years a unit's own remark declares missing are not coverage: the report shows them as a gap."""
    books = remark_books([('Villazul DEMO-4E259/1', 'Villazul', '1680', '1746', '200', 'baptisms',
                           'Lacunes 1681-98, 1711-1714, 1720, 1721, 1727-1736.')])
    item = G.report(books)[0]
    assert item['gaps'] == [[1681, 1698], [1711, 1714], [1720, 1721], [1727, 1736]]
    assert item['covered'] == [[1680, 1680], [1699, 1710], [1715, 1719], [1722, 1726], [1737, 1746]]
    assert item['declared_lacunae'] == [dict(book='Villazul DEMO-4E259/1', years=[
        [1681, 1698], [1711, 1714], [1720, 1721], [1727, 1736]])]
    assert 'declared missing by Villazul DEMO-4E259/1: 1681-1698, 1711-1714, 1720-1721, 1727-1736' in G.text(item)


def test_a_declared_lacuna_another_unit_covers_is_not_a_gap():
    """A declared lacuna is not a gap when another unit of the same place and kind covers those years."""
    books = remark_books([
        ('B1', 'Beniel', '1680', '1746', '200', 'baptisms', 'Lacunes 1681-1698'),
        ('B2', 'Beniel', '1681', '1698', '40', 'baptisms', ''),
    ])
    item = G.report(books)[0]
    assert item['gaps'] == []
    assert item['declared_lacunae'] == [dict(book='B1', years=[[1681, 1698]])]


def test_a_remark_that_mentions_years_without_a_lacuna_leaves_coverage_alone():
    """The same field dates bindings and restorations: a year there is not a missing page."""
    books = remark_books([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', 'Reliure refaite en 1900')])
    item = G.report(books)[0]
    assert item['covered'] == [[1700, 1795]] and item['gaps'] == []
    assert 'declared_lacunae' not in item
    assert item['warnings'] == ['B1: the remark mentions years but declares no lacuna; coverage unchanged']


def test_only_the_lacuna_sentence_is_read():
    """A sentence after the lacuna is about something else, and an abbreviated end year stays in its century."""
    books = remark_books([('B1', 'Beniel', '1740', '1760', '60', 'baptisms',
                           'Lacunes 1746-50. Reliure de 1900.')])
    item = G.report(books)[0]
    assert item['gaps'] == [[1746, 1750]]
    assert item['declared_lacunae'] == [dict(book='B1', years=[[1746, 1750]])]
    assert 'warnings' not in item


def test_a_declared_year_outside_the_unit_is_ignored_with_a_warning():
    books = remark_books([('B1', 'Beniel', '1680', '1746', '200', 'baptisms', 'Lacunes 1681-1698, 1900')])
    item = G.report(books)[0]
    assert item['declared_lacunae'] == [dict(book='B1', years=[[1681, 1698]])]
    assert item['warnings'] == ['B1: the remark declares 1900 outside 1680-1746; ignored']


def test_the_cli_reports_a_declared_lacuna_as_a_gap_and_warns_on_stderr(capsys):
    path = sheet([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', 'Lacunes 1750-1760'),
                  ('B2', 'Beniel', '1700', '1749', '300', 'baptisms', 'Reliure 1900')], header=REMARK_HEADER)
    assert G.main(['--books', path]) == 1
    out, err = capsys.readouterr()
    assert 'gaps 1750-1760' in out
    assert 'declared missing by B1: 1750-1760' in out
    assert 'B2: the remark mentions years but declares no lacuna' in err


def test_a_remarks_column_is_read_as_remarques():
    """The coordinator's sheets name the field in French or in English; both carry the same declarations."""
    header = HEADER.rstrip('\n') + '\tremarks\n'
    books = G.read_sheet(sheet([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', 'Missing 1750-1760')],
                               header=header))
    item = G.report(books)[0]
    assert item['gaps'] == [[1750, 1760]]
    assert item['declared_lacunae'] == [dict(book='B1', years=[[1750, 1760]])]


def restrictions_file(tmp_path, rows):
    p = tmp_path / 'imagenes.tsv'
    p.write_text('shelfmark\tlevel\n' + ''.join(f'{a}\t{b}\n' for a, b in rows), encoding='utf-8')
    return str(p)


def test_per_book_gives_one_row_per_unit_with_what_it_covers_and_declares(tmp_path):
    """The table the coordinator asked for: per unit, its years, what it covers, what its remark declares missing."""
    books = remark_books([
        ('Villazul DEMO-4E259/1', 'Villazul', '1680', '1746', '200', 'baptisms', 'Lacunes 1681-1698'),
        ('Villazul DEMO-4E259/2', 'Villazul', '1747', '1790', '180', 'baptisms', ''),
    ])
    got = G.per_book(books)
    assert [r['book'] for r in got] == ['Villazul DEMO-4E259/1', 'Villazul DEMO-4E259/2']
    assert got[0]['covered'] == [[1680, 1680], [1699, 1746]]
    assert got[0]['declared'] == [[1681, 1698]]
    assert got[1]['declared'] == [] and got[1]['covered'] == [[1747, 1790]]
    assert got[0]['restriction'] is None, 'without the file the image level is not claimed'


def test_per_book_names_the_image_level_and_says_unknown_for_a_unit_the_file_does_not_list(tmp_path):
    books = remark_books([
        ('Villazul DEMO-4E259/1', 'Villazul', '1680', '1746', '200', 'baptisms', ''),
        ('Villazul DEMO-4E259/2', 'Villazul', '1747', '1790', '180', 'baptisms', ''),
    ])
    got = G.per_book(books, G.read_restrictions(restrictions_file(
        tmp_path, [('Villazul DEMO-4E259/1', 'restriction')])))
    by_book = {r['book']: r['restriction'] for r in got}
    assert by_book == {'Villazul DEMO-4E259/1': 'restriction', 'Villazul DEMO-4E259/2': 'unknown'}


def test_per_book_cli_prints_the_table_and_exits_1_when_a_unit_declares_a_lacuna(tmp_path, capsys):
    path = sheet([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', 'Lacunes 1750-1760')], header=REMARK_HEADER)
    imgs = restrictions_file(tmp_path, [('B1', 'index')])
    assert G.main(['--books', path, '--per-book', '--restrictions', imgs]) == 1
    out = capsys.readouterr().out
    assert out.splitlines()[0] == 'book\tplace\tkind\tyears\tcovered\tdeclared missing\timages'
    assert 'B1\tBeniel\tbaptisms\t1700-1795\t1700-1749, 1761-1795\t1750-1760\tindex' in out


def test_per_book_says_not_checked_without_the_restrictions_file(tmp_path, capsys):
    path = sheet([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', '')], header=REMARK_HEADER)
    assert G.main(['--books', path, '--per-book']) == 0
    assert 'not checked' in capsys.readouterr().out


@pytest.mark.parametrize('rows,why', [
    ([('B1', 'otro-nivel')], 'unknown level'),
    ([('B1', 'index'), ('B1', 'restriction')], 'two levels'),
    ([('', 'index')], 'incomplete'),
])
def test_a_bad_restrictions_file_is_refused_without_a_table(tmp_path, capsys, rows, why):
    path = sheet([('B1', 'Beniel', '1700', '1795', '300', 'baptisms', '')], header=REMARK_HEADER)
    assert G.main(['--books', path, '--per-book', '--restrictions', restrictions_file(tmp_path, rows)]) == 2
    assert capsys.readouterr().out == ''


def test_restrictions_without_per_book_is_refused(tmp_path, capsys):
    path = sheet()
    with pytest.raises(SystemExit) as err:
        G.main(['--books', path, '--restrictions', restrictions_file(tmp_path, [('B1', 'index')])])
    assert err.value.code == 2, 'argparse refuses the combination'
    assert capsys.readouterr().out == ''


def test_per_book_cannot_be_mixed_with_the_annual_report(tmp_path, capsys):
    path = sheet()
    with pytest.raises(SystemExit) as err:
        G.main(['--books', path, '--per-book', '--map'])
    assert err.value.code == 2


def test_per_book_refuses_a_year_range_instead_of_ignoring_it(tmp_path, capsys):
    """A table that silently ignored --from/--to would print out-of-range units and gaps: refuse it instead."""
    path = sheet()
    for extra in (['--from', '1700', '--to', '1750'], ['--from', '1700'], ['--to', '1750']):
        with pytest.raises(SystemExit) as err:
            G.main(['--books', path, '--per-book'] + extra)
        assert err.value.code == 2
    assert capsys.readouterr().out == ''
