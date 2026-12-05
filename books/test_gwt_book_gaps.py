import os, sys, tempfile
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
