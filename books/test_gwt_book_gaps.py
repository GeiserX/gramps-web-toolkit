import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(__file__))
import pytest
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


def test_reversed_range_is_refused_without_a_parish():
    with pytest.raises(SystemExit) as error:
        G.main(['--books', sheet(), '--from', '1901', '--to', '1900'])
    assert error.value.code == 2


def test_a_blank_cell_in_an_old_kind_column_keeps_the_register_kinds(capsys):
    rows = [('B1', 'Beniel', '1700', '1750', '300', 'baptisms'), ('B2', 'Beniel', '1760', '1800', '250', ''),
            ('B3', 'Beniel', '1780', '1790', '250', 'baptisms')]
    p = sheet(rows, header='book\tplace\tfirst_year\tlast_year\ttotal\tkind\n')
    assert [b['kind'] for b in G.read_sheet(p)] == ['baptisms', '', 'baptisms']
    code, out = run(capsys, '--books', p, '--kind', 'baptisms', '--from', '1700', '--to', '1790')
    assert code == 1 and 'gaps 1751-1779' in out.out


def test_a_range_that_comes_out_backwards_from_one_bound_is_refused(capsys):
    code, out = run(capsys, '--books', sheet(), '--place', 'Orihuela', '--from', '1900')
    assert code == 2 and out.out == '' and 'backwards' in out.err
    code, out = run(capsys, '--books', sheet(), '--place', 'Orihuela', '--to', '1700')
    assert code == 2 and 'backwards' in out.err


def test_a_place_or_kind_no_book_has_is_not_a_place_without_gaps(capsys):
    p = sheet()
    for args, named in ((['--place', 'Beneil'], "--place 'Beneil'"), (['--kind', 'burials'], "--kind 'burials'"),
                        (['--place', 'Beneil', '--json'], "--place 'Beneil'")):
        assert G.main(['--books', p, *args]) == 2
        out, err = capsys.readouterr()
        assert out == '' and named in err and 'coverage unknown' in err


@pytest.mark.parametrize('labels, other', [
    (('Bautismos', 'baptisms', 'Bapt\u00eames', 'baptism', 'Battesimo'), 'births'),
    (('Matrimonios', 'marriages', 'mariages', 'Casamentos'), 'banns'),
    (('Defunciones', 'deaths', 'd\u00e9c\u00e8s', 'defunci\u00f3n'), 'burials'),
    (('Entierros', 'burials', 's\u00e9pultures', 'Sepulturas'), 'deaths'),
    (('Nacimientos', 'births', 'naissances'), 'baptisms'),
])
def test_one_kind_in_several_languages_is_one_group(labels, other, capsys):
    rows = [(f'B{i}', 'Villazul', str(1700 + 10 * i), str(1709 + 10 * i), '9', label) for i, label in enumerate(labels)]
    end = 1699 + 10 * len(labels)
    p = sheet(rows + [('X', 'Villazul', str(end + 1), str(end + 10), '9', other)])
    for asked in labels:
        code, out = run(capsys, '--books', p, '--kind', asked, '--from', '1700', '--to', str(end), '--json')
        item, = json.loads(out.out)
        assert (code, item['kind'], item['gaps']) == (0, labels[0], [])
        assert item['books'] == [f'B{i}' for i in range(len(labels))]
    assert [i['kind'] for i in G.report(G.read_sheet(p), kind=other)] == [other]


def test_a_label_outside_the_core_tables_only_matches_itself():
    rows = [('B1', 'Villazul', '1700', '1709', '9', 'Confirmaciones'), ('B2', 'Villazul', '1710', '1719', '9', 'baptisms'),
            ('B3', 'Villazul', '1720', '1729', '9', 'baptisms and burials')]
    books = G.read_sheet(sheet(rows))
    assert len(G.report(books)) == 3
    assert [i['books'] for i in G.report(books, kind='CONFIRMACIONES')] == [['B1']]


def test_no_label_stands_for_two_acts():
    acts = {}
    for code in G.LOCALES:
        for act, words in G.load_locale(code)['events'].items():
            acts.setdefault(G.Q.fold(words[0]), set()).add(act)
    assert {word: found for word, found in acts.items() if len(found) > 1} == {}


REMARKS = HEADER.rstrip('\n') + '\tremarks\n'


def unit(remark, first='1810', last='1876', header=REMARKS):
    return G.report(G.read_sheet(sheet([('B1', 'Villazul', first, last, '9', 'baptisms', remark)], header)))[0]


@pytest.mark.parametrize('remark, gaps', [
    ('lacune 1812-1819', [[1812, 1819]]),
    ('Il manque 1822-1826', [[1822, 1826]]),
    ('falta 1843-1847', [[1843, 1847]]),
    ('Missing: 1861\u20131868', [[1861, 1868]]),
    ('Lacunes 1812-19, 1831-35, 1842, 1843 et 1851-58.', [[1812, 1819], [1831, 1835], [1842, 1843], [1851, 1858]]),
    ('lacunes (1831-1835); 1842', [[1831, 1835]]),
    ('Lacunes dans les registres (1831-1835)', [[1831, 1835]]),
    ('faltan los a\u00f1os 1831 a 1835 y de 1842 hasta 1844', [[1831, 1835], [1842, 1844]]),
    ('manquent les ann\u00e9es 1831 \u00e0 1835', [[1831, 1835]]),
    ('gap between 1831 and 1835', [[1831, 1835]]),
    ('lagunas entre 1831 y 1835', [[1831, 1835]]),
    ('lacune 1831. Reliure 1842. Manque 1850', [[1831, 1831], [1850, 1850]]),
    ('lacune 1805-1812', [[1810, 1812]]),
    ('Known gaps: 1831-1835', [[1831, 1835]]),
    ('No gaps 1812-1815 but missing 1831-1835', [[1831, 1835]]),
    ('Missing 1831-1835 but no gaps 1840-1850', [[1831, 1835]]),
    ('No index. Missing 1831-1835', [[1831, 1835]]),
    ('Gaps 1812-1815: none; missing 1831-1835', [[1831, 1835]]),
    ('Libro no 3 falta 1831-1835', [[1831, 1835]]),
    ('Missing baptisms 1831-1835', [[1831, 1835]]),
    ('lagunas entre los a\u00f1os 1831 y 1835', [[1831, 1835]]),
    ('lagunas entre 1831-1835', [[1831, 1835]]),
    ('lacune 1831 jusqu\u2019en 1835', [[1831, 1835]]),
    ('Es fehlen die Jahre 1831 bis 1835 und 1842', [[1831, 1835], [1842, 1842]]),
    ('ontbreekt tussen 1831 en 1835', [[1831, 1835]]),
    ('mancano gli anni dal 1831 al 1835', [[1831, 1835]]),
    ('faltam os anos 1831 at\u00e9 1835', [[1831, 1835]]),
    ('falten els anys 1831 fins a 1835', [[1831, 1835]]),
    ('faltan os anos 1831 ata 1835', [[1831, 1835]]),
    ('hutsuneak 1831-1835 eta 1842', [[1831, 1835], [1842, 1842]]),
    ('desunt anni 1831 usque ad 1835', [[1831, 1835]]),
])
def test_the_years_a_remark_declares_missing_are_gaps(remark, gaps):
    item = unit(remark)
    assert item['gaps'] == gaps
    assert item['declared_lacunae'] == [dict(book='B1', years=gaps)]
    assert G.merge(item['covered'] + gaps) == [(1810, 1876)] and item['range'] == [1810, 1876]


@pytest.mark.parametrize('remark, named', [
    ('Bound in 1840', '1840'), ('sans lacune 1830-1840', '1830, 1840'), ('No missing years 1830-1840', '1830, 1840'),
    ('Missing cover, restored 1840', '1840'), ('lacune 1890', '1890'), ('lacune 1842-03', '1842'),
    ('lacune 1811-12-25', '1811'), ('lacune 1838-1830', '1830, 1838'), ('Copia de La Laguna 1840', '1840'),
    # a denial with words between it and the gap, or after the years
    ('No known gaps 1830-1840', '1830, 1840'), ('Sin lagunas conocidas 1830-1840', '1830, 1840'),
    ('There are no known or suspected gaps between 1830 and 1840', '1830, 1840'), ('sans aucune autre lacune 1830-1840', '1830, 1840'),
    ('keine bekannten L\u00fccken 1830-1840', '1830, 1840'), ('Gaps 1830-1840: none', '1830, 1840'),
    ('Gaps 1830-1840 not missing', '1830, 1840'),
    # the date of a repair, or of anything else that the tool does not know
    ('Missing cover restored in 1840', '1840'), ('Missing cover 1840', '1840'), ('Missing pages restored in 1840', '1840'),
    ('Restored missing pages 1840', '1840'), ('Missing pages 1840 restored', '1840'),
    ('Falta la cubierta restaurada en 1840', '1840'), ('Couverture manquante restaur\u00e9e en 1840', '1840'),
])
def test_other_years_in_a_remark_stay_covered_and_are_named(remark, named, capsys):
    p = sheet([('B1', 'Villazul', '1810', '1876', '9', 'baptisms', remark)], REMARKS)
    code, out = run(capsys, '--books', p, '--json')
    item, = json.loads(out.out)
    assert code == 0 and item['covered'] == [[1810, 1876]] and 'declared_lacunae' not in item
    assert out.err == f'gwt-book-gaps: B1: its remarks name {named}, not read as missing years of 1810-1876: check them\n'


def test_a_remark_without_years_changes_nothing():
    assert unit('Missing cover, 12 loose leaves') == unit('')
    assert set(unit('')) == {'place', 'kind', 'books', 'covered', 'gaps', 'range'}


def test_both_remarks_columns_are_read():
    header = HEADER.rstrip('\n') + '\tremarks\tRemarques\n'
    books = G.read_sheet(sheet([('B1', 'Villazul', '1700', '1720', '9', '', 'missing 1705', 'lacune 1710')], header))
    assert G.report(books)[0]['gaps'] == [[1705, 1705], [1710, 1710]]


def test_a_unit_whose_remarks_declare_every_year_missing_covers_nothing(capsys):
    p = sheet([('B1', 'Villazul', '1700', '1710', '9', 'baptisms', 'lacune 1700-1710')], REMARKS)
    code, out = run(capsys, '--books', p, '--map')
    assert code == 1
    assert out.out.splitlines()[0] == ('Villazul\tbaptisms\t1700-1710\tcovered none\tgaps 1700-1710\t'
                                       'declared missing by B1: 1700-1710')
    assert '#' not in out.out
    args = ['--place', 'Villazul', '--kind', 'baptisms', '--parish', 'Hill Parish', '--from', '1700', '--to', '1710', '--json']
    p = sheet([('B1', 'Villazul', '1700', '1710', '9', 'baptisms', 'lacune 1700-1710', 'Hill Parish')],
              REMARKS.rstrip('\n') + '\tparish\n')
    code, out = run(capsys, '--books', p, *args)
    item, = json.loads(out.out)
    assert (code, item['status'], item['covered'], item['gaps']) == (1, 'gap', [], [[1700, 1710]])


def test_missing_years_at_the_edges_of_the_books_are_gaps():
    item = unit('missing 1810-1812, 1875-1876')
    assert item['range'] == [1810, 1876] and item['gaps'] == [[1810, 1812], [1875, 1876]]
    assert 'warnings' not in item  # every year it names was read as missing


def test_a_missing_year_that_another_book_covers_is_not_a_gap():
    rows = [('B1', 'Villazul', '1700', '1750', '9', 'baptisms', 'lacune 1710-1715'),
            ('B2', 'Villazul', '1712', '1720', '9', 'bautismos', '')]
    item, = G.report(G.read_sheet(sheet(rows, REMARKS)))
    assert item['gaps'] == [[1710, 1711]] and item['declared_lacunae'] == [dict(book='B1', years=[[1710, 1715]])]


def test_open_ended_range_from_is_not_single_missing_year():
    book = {'first_year': 1800, 'last_year': 1850, 'remarks': 'missing from 1812'}
    spans, other = G.declared_lacunae(book)
    assert spans == []
    assert other == [1812]
    # closed range_from works with or without filler words
    spans2, other2 = G.declared_lacunae({'first_year': 1800, 'last_year': 1850, 'remarks': 'missing from 1812 to 1820'})
    assert spans2 == [(1812, 1820)]
    assert other2 == []
    spans3, other3 = G.declared_lacunae({'first_year': 1800, 'last_year': 1876, 'remarks': 'missing from the years 1812 to 1820'})
    assert spans3 == [(1812, 1820)]
    assert other3 == []


def test_repair_stays_scoped_and_found_distinguishes_discovery_from_recovery():
    b1 = {'first_year': 1810, 'last_year': 1876, 'remarks': 'Gaps 1812-1815 restored but missing 1831-1835'}
    assert G.declared_lacunae(b1) == ([(1831, 1835)], [1812, 1815])

    b2 = {'first_year': 1810, 'last_year': 1876, 'remarks': 'Found gaps 1830-1840'}
    assert G.declared_lacunae(b2) == ([(1830, 1840)], [])

    b3 = {'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing pages 1840 found'}
    assert G.declared_lacunae(b3) == ([], [1840])

    # single declarations preserve denial words while contrastive connectors start a new clause
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'not yet missing 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No pages are yet missing from 1831-1835'}) == ([], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'not missing 1820 yet missing 1831-1835'}) == ([(1831, 1835)], [1820])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'não há mais lacunas 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'non hai máis ocos 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No known and verified gaps 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No gaps at all 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No index but missing 1831-1835'}) == ([(1831, 1835)], [])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Sans table mais lacune 1831-1835'}) == ([(1831, 1835)], [])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No index but not missing 1831-1835'}) == ([], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'No gaps 1812-1815 but missing 1831-1835'}) == ([(1831, 1835)], [1812, 1815])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Gaps 1812-1815 restored yet missing 1831-1835'}) == ([(1831, 1835)], [1812, 1815])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Gaps 1812-1815 restored and missing 1831-1835'}) == ([(1831, 1835)], [1812, 1815])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1812-1815 and not yet missing 1831-1835'}) == ([(1812, 1815)], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1812-1815 e não há mais lacunas 1831-1835'}) == ([(1812, 1815)], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1831-1835 but no index'}) == ([(1831, 1835)], [])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1831-1835 but restored'}) == ([], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1831-1835 but restored by the archivist'}) == ([], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1831-1835 but no longer missing'}) == ([], [1831, 1835])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'Missing 1831-1835 but found'}) == ([], [1831, 1835])


def test_italian_elided_filler_reads_declared_gaps():
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': "lacuna dell'anno 1830"}) == ([(1830, 1830)], [])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': "lacuna nell'anno 1831"}) == ([(1831, 1831)], [])


def test_catalan_cap_and_german_keinerlei_deny_gaps():
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'cap buit 1830-1840'}) == ([], [1830, 1840])
    assert G.declared_lacunae({'first_year': 1810, 'last_year': 1876, 'remarks': 'keinerlei Lücken 1830-1840'}) == ([], [1830, 1840])
