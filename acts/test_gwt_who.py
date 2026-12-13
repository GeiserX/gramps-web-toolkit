import gzip, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pytest
import gwt_acts as A
import gwt_who as W

# Invented tree. F0: Tadeo Velmex + Clara Corbelan, child Hugo. F1: Hugo Belmex + Ana Lopez, children Isabel and Juan.
ROWS = [  # handle, id, given, surname, birth, death, spouse families, parent families
    ('p0', 'I10', 'Tadeo', 'Velmex', 1790, 1850, ['f0'], []),
    ('p1', 'I11', 'Clara', 'Corbelan', 1795, 1860, ['f0'], []),
    ('p2', 'I12', 'Hugo', 'Belmex', 1820, 1890, ['f1'], ['f0']),
    ('p3', 'I13', 'Ana', 'Lopez', 1825, 1895, ['f1'], []),
    ('p4', 'I14', 'Isabel', 'Belmex', 1850, 1900, [], ['f1']),
    ('p5', 'I15', 'Juan', 'Belmex', 1855, 1910, [], ['f1']),
    ('p6', 'I16', 'Maria del Carmen Ines', 'Jorvel', 1859, 1930, [], []),
    ('p7', 'I17', 'Nina', 'Belmex', 1990, None, [], ['f1']),
    ('p8', 'I18', 'Maria Ines', 'Gadro', 1828, 1900, ['f2'], []),
    ('p9', 'I19', 'Tomas', 'Belmex', 1847, 1920, [], ['f2']),
    ('p10', 'I20', 'Rosario', 'Quiroga', 1860, 1930, [], ['f0']),
    ('p11', 'I21', 'Rosario', 'Quiroga', 1861, 1931, [], []),
    ('p12', 'I22', 'Elena', 'Quarnel', 1870, 1940, [], ['f1']),
    ('p13', 'I23', 'Elena', 'Quarnel', 1870, 1941, [], []),
]


def build():
    people, events = [], []
    for h, gid, given, sur, b, d, fam, par in ROWS:
        refs = []
        for kind, year in (('Birth', b), ('Death', d)):
            if year:
                events.append({'handle': kind[0] + h, 'type': kind, 'date': {'dateval': [0, 0, year, False]}})
                refs.append({'ref': kind[0] + h})
        people.append({'handle': h, 'gramps_id': gid, 'primary_name': {'first_name': given, 'surname_list': [{'surname': sur}]},
                       'parent_family_list': par, 'family_list': fam, 'event_ref_list': refs})
    fams = [{'handle': 'f0', 'father_handle': 'p0', 'mother_handle': 'p1', 'child_ref_list': [{'ref': 'p2'}, {'ref': 'p10'}]},
            {'handle': 'f1', 'father_handle': 'p2', 'mother_handle': 'p3',
             'child_ref_list': [{'ref': 'p4'}, {'ref': 'p5'}, {'ref': 'p7'}, {'ref': 'p12'}]},
            {'handle': 'f2', 'father_handle': 'p2', 'mother_handle': 'p8', 'child_ref_list': [{'ref': 'p9'}]}]
    return {'dumped_at': '2026-01-01T08:00:00+0000', 'objects': {'people': people, 'events': events, 'families': fams, 'places': []}}



@pytest.fixture
def dump(tmp_path):
    path = tmp_path / 'd.json'
    path.write_text(json.dumps(build()))
    return str(path)


def who(dump, capsys, *args):
    code = A.main(['who', '--dump', dump, *args])
    return code, capsys.readouterr().out


def test_same_name_year_and_parents_is_ya_consta(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850',
                    '--father', 'Hugo Belmex', '--mother', 'Ana Lopez')
    assert code == 0 and 'VEREDICTO: YA CONSTA' in out and 'padre del acta: coincide con I12' in out
    assert 'FAMILIA CON ESOS PADRES' in out and 'I15' in out


def test_spelling_variant_of_the_surname_finds_the_person(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Velmex', '--year', '1850')
    assert code == 0 and 'I14' in out
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Volmex', '--year', '1850')
    assert code == 0 and 'I14' in out and 'variante' in out


def test_jara_and_xara_are_one_surname(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Carmen', '--surname', 'Xorvel', '--year', '1872')
    assert code == 0 and 'I16' in out and 'HOMONIMO' in out and 'a 13 anos' in out


def test_other_parents_make_a_namesake(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850',
                    '--father', 'Mateo Garcia', '--mother', 'Ana Lopez')
    assert 'HOMONIMO' in out and 'VEREDICTO: HOMONIMO' in out and 'el arbol dice I12' in out


def test_a_name_without_the_year_is_a_possible_duplicate(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Juan', '--surname', 'Belmex')
    assert 'VEREDICTO: POSIBLE DUPLICADO' in out


def test_nobody_is_new_and_exits_1(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Pablo', '--surname', 'Quiroga', '--year', '1860')
    assert code == 1 and 'VEREDICTO: NUEVO' in out


def test_grandparent_cross_is_marked(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850',
                    '--grandparents', 'Tadeo Velmex; Carlos Ruiz')
    assert 'abuelo declarado "Tadeo Velmex": coincide con I10' in out
    assert 'abuelo declarado "Carlos Ruiz": no coincide' in out


def test_declared_father_is_looked_up_with_his_parents(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Pablo', '--surname', 'Quiroga', '--father', 'Hugo Belmex')
    assert 'padre declarado "Hugo Belmex" = I12' in out and 'I10' in out
    code, out = who(dump, capsys, '--given', 'Pablo', '--surname', 'Quiroga', '--father', 'Zacarias Nadie')
    assert 'no esta en el arbol' in out


def test_possibly_living_people_are_never_described(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Nina', '--surname', 'Belmex', '--year', '1990')
    assert 'I17 (posiblemente vivo)' in out and 'Nina' not in out
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850', '--father', 'Hugo Belmex')
    assert 'Nina' not in out and 'I17 (posiblemente vivo)' in out


def test_an_old_dump_is_warned_about(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855')
    assert 'AVISO: el volcado tiene' in out and 'gwt-check dump' in out


def test_a_fresh_dump_has_no_warning(tmp_path, capsys):
    import datetime
    d = build()
    d['dumped_at'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S%z')
    path = tmp_path / 'f.json'
    path.write_text(json.dumps(d))
    code, out = who(str(path), capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855')
    assert 'AVISO' not in out and 'volcado: ' in out


def test_a_gzipped_dump_loads(tmp_path, capsys):
    path = tmp_path / 'd.json.gz'
    path.write_bytes(gzip.compress(json.dumps(build()).encode()))
    code, out = who(str(path), capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855')
    assert code == 0 and 'VEREDICTO: YA CONSTA' in out


def test_a_bad_dump_exits_2(tmp_path, capsys):
    path = tmp_path / 'x.json'
    path.write_text('{"a": 1}')
    code, out = who(str(path), capsys, '--given', 'Juan', '--surname', 'Belmex')
    assert code == 2


def test_json_output_has_the_verdict(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855', '--json')
    assert json.loads(out)['verdict'] == 'YA CONSTA'


def test_variant_key_groups_the_spellings():
    assert W.variant_key('Corbelan') == W.variant_key('Corvelan') == W.variant_key('Corbela')
    assert W.variant_key('Jorvel') == W.variant_key('Xorvel')
    assert W.variant_key('Velmex') == W.variant_key('Belmex') == W.variant_key('Volmex')
    assert W.variant_key('Lopez') != W.variant_key('Belmex')


def test_a_declared_parent_spelled_as_a_variant_still_matches(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850', '--father', 'Hugo Volmex')
    assert 'padre del acta: coincide con I12' in out


def test_a_variant_surname_scores_one_point_less(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850', '--json')
    exact = json.loads(out)['candidates'][0]['score']
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Volmex', '--year', '1850', '--json')
    assert json.loads(out)['candidates'][0]['score'] == exact - 1


def test_one_given_name_of_several_is_not_the_full_name(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Maria', '--surname', 'Jorvel', '--year', '1859')
    assert 'VEREDICTO: POSIBLE DUPLICADO' in out


def test_a_year_one_off_is_not_the_exact_year(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1851')
    assert 'VEREDICTO: POSIBLE DUPLICADO' in out


def test_a_living_candidate_shows_nothing_but_the_id(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Nina', '--surname', 'Belmex', '--year', '1990')
    assert 'Hugo' not in out and 'padre:' not in out and 'abuelo' not in out


def test_no_declared_parents_lists_no_family(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850')
    assert 'FAMILIA CON ESOS PADRES' not in out


def test_a_surname_and_a_year_without_the_given_name_is_not_a_candidate(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Pablo', '--surname', 'Belmex', '--year', '1850')
    assert code == 1 and 'VEREDICTO: NUEVO' in out


def test_a_variant_surname_and_a_shared_second_name_alone_is_too_weak(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Carmen', '--surname', 'Xorvel')
    assert code == 1 and 'VEREDICTO: NUEVO' in out


def test_a_parent_written_without_one_of_the_given_names_still_matches(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Tomas', '--surname', 'Belmex', '--year', '1847',
                    '--father', 'Hugo Belmex', '--mother', 'Ines Gadro')
    assert 'VEREDICTO: YA CONSTA' in out and 'madre del acta: coincide con I18' in out
    code, out = who(dump, capsys, '--given', 'Tomas', '--surname', 'Belmex', '--year', '1847',
                    '--father', 'Hugo Belmex', '--mother', 'Maria Gadro')
    assert 'madre del acta: coincide con I18' in out


def test_the_global_verdict_is_the_one_of_the_best_candidate(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Rosario', '--surname', 'Quiroga', '--year', '1860', '--father', 'Mateo Garcia')
    assert 'POSIBLE DUPLICADO\tI21' in out and 'HOMONIMO\tI20' in out
    assert out.splitlines()[1] == 'VEREDICTO: HOMONIMO'


@pytest.mark.parametrize('stamp', [None, 'ayer por la tarde'])
def test_a_dump_without_a_readable_stamp_says_so(tmp_path, capsys, stamp):
    d = build()
    d.pop('dumped_at')
    if stamp:
        d['dumped_at'] = stamp
    path = tmp_path / 's.json'
    path.write_text(json.dumps(d))
    code, out = who(str(path), capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855')
    assert 'volcado: sello ilegible' in out and 'AVISO: sello ilegible' in out and 'horas' not in out


def test_a_dump_without_events_is_refused_clearly(tmp_path, capsys):
    d = build()
    d['objects'].pop('events')
    path = tmp_path / 'e.json'
    path.write_text(json.dumps(d))
    code = A.main(['who', '--dump', str(path), '--given', 'Juan', '--surname', 'Belmex'])
    err = capsys.readouterr().err
    assert code == 2 and 'has no events' in err


def test_a_dump_stamped_taken_is_read(tmp_path, capsys):
    import datetime
    d = build()
    d.pop('dumped_at')
    d['taken'] = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%S%z')
    path = tmp_path / 't.json'
    path.write_text(json.dumps(d))
    code, out = who(str(path), capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855')
    assert 'AVISO' not in out and 'volcado: 20' in out


def test_the_header_says_so_when_another_candidate_is_ya_consta(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Elena', '--surname', 'Quarnel', '--year', '1870', '--father', 'Mateo Garcia')
    assert 'HOMONIMO\tI22' in out and 'YA CONSTA\tI23' in out
    assert out.splitlines()[1] == 'VEREDICTO: HOMONIMO (hay otro candidato YA CONSTA: I23)'


def test_json_keeps_the_verdict_clean_and_lists_the_other_ya_consta(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Elena', '--surname', 'Quarnel', '--year', '1870', '--father', 'Mateo Garcia', '--json')
    data = json.loads(out)
    assert data['verdict'] == 'HOMONIMO' and data['also_ya_consta'] == ['I23']
    code, out = who(dump, capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855', '--json')
    assert json.loads(out)['also_ya_consta'] == []


def test_parent_family_order_does_not_change_the_match():
    for families in (['f1', 'f0'], ['f0', 'f1']):
        objs = build()['objects']
        objs['people'][4]['parent_family_list'] = families
        w = W.Who(objs)
        assert w.parent_check('I14', 'Hugo Belmex', 'Ana Lopez')[0] == 'ok'
        assert w.parent_check('I14', 'Hugo Belmex', 'Clara Corbelan')[0] == 'conflict'


def test_modified_birth_cannot_prove_an_exact_year(tmp_path, capsys):
    d = build()
    birth = next(e for e in d['objects']['events'] if e['handle'] == 'Bp4')
    birth['date']['modifier'] = 1
    path = tmp_path / 'modified.json'
    path.write_text(json.dumps(d))
    code, out = who(str(path), capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850')
    assert code == 0 and 'VEREDICTO: POSIBLE DUPLICADO' in out


def test_truncated_gzip_is_an_input_error(tmp_path, capsys):
    path = tmp_path / 'truncated.gz'
    path.write_bytes(b'\x1f\x8b')
    assert who(str(path), capsys, '--given', 'Isabel', '--surname', 'Belmex') == (2, '')


def test_a_birth_the_person_only_witnessed_gives_no_exact_year(tmp_path, capsys):
    d = build()
    p = next(x for x in d['objects']['people'] if x['gramps_id'] == 'I14')  # Isabel, born 1850
    d['objects']['events'].append({'handle': 'wx', 'type': 'Birth', 'date': {'dateval': [0, 0, 1870, False]}})
    p['event_ref_list'].append({'ref': 'wx', 'role': 'Witness'})
    path = tmp_path / 'w.json'
    path.write_text(json.dumps(d))
    code, out = who(str(path), capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1870')
    assert 'YA CONSTA' not in out and 'HOMONIMO' in out


def test_a_living_declared_parent_is_not_described(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850', '--father', 'Nina Belmex')
    line = next(ln for ln in out.splitlines() if ln.startswith('padre declarado'))
    assert line == 'padre declarado "Nina Belmex" = I17 (posiblemente vivo)'
    code, out = who(dump, capsys, '--given', 'Isabel', '--surname', 'Belmex', '--year', '1850', '--father', 'Hugo Belmex')
    assert 'padre declarado "Hugo Belmex" = I12 Hugo Belmex' in out and 'sus padres: ' in out  # the control


def test_json_keeps_the_dump_freshness_warning(dump, capsys):
    code, out = who(dump, capsys, '--given', 'Juan', '--surname', 'Belmex', '--year', '1855', '--json')
    data = json.loads(out)
    assert data['dump']['stamp'] == '2026-01-01T08:00:00+0000'
    assert 'mas de 24' in data['dump']['warning']
