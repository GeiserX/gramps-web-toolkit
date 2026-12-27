import json
from pathlib import Path

import pytest

import gwt_access as A
import gwt_queue as Q


def files(tmp_path, evidence, coverage=(), tasks=(('q1', 'open'), ('q2', 'open'))):
    def tsv(name, cols, rows):
        p = tmp_path / name
        p.write_text(''.join('\t'.join(map(str, r)) + '\n' for r in [cols, *rows]), encoding='utf-8')
        return str(p)

    queue = [[{'id': i, 'status': s, 'query': 'padres de ' + i}.get(c, '') for c in Q.COLUMNS] for i, s in tasks]
    targets = [[i, 'Villazul', 'San Ejemplo', 'baptisms', 1800, 1801] for i, _ in tasks]
    return (tsv('c.tsv', A.COVERAGE_COLS, coverage), tsv('q.tsv', Q.COLUMNS, queue),
            tsv('e.tsv', A.EVIDENCE_COLS, evidence), tsv('t.tsv', A.TARGET_COLS, targets))


def row(task='q1', level='access', kind='image', first='12', last='15', book='Bautismos 3'):
    return [task, 'Archivo Ejemplo', 'San Ejemplo', 'baptisms', 1800, 1801, book, level, kind, first, last,
            '2026-01-05', 'local:nota-1', 'Villazul', 'EX/' + book[-1], '', first, 'Bautismos',
            'rubric-confirmed-unread' if level == 'access' and kind else '']


def cov(status):
    return ['Archivo Ejemplo', 'San Ejemplo', 'baptisms', 1800, 1801, status, 'local:inv-1', '2026-01-04']


def test_only_opened_originals_at_an_exact_place_are_ready(tmp_path):
    out = A.ready_report(*files(tmp_path, [row()], [cov('online')]))
    assert [(r['task'], r['first'], r['last'], r['pending']) for r in out['ready']] == [('q1', '12', '15', 'padres de q1')]
    assert out['not_ready'] == [{'task': 'q2', 'reason': 'coverage-unknown'}]


@pytest.mark.parametrize('level,reason', [('index', 'index-only'), ('inventory', 'inventory-only'),
                                          ('restriction', 'restricted')])
def test_index_inventory_and_restriction_are_not_access(tmp_path, level, reason):
    out = A.ready_report(*files(tmp_path, [row(level=level, kind='', first='', last='')], [cov('online')]))
    assert out['ready'] == [] and out['not_ready'][0]['reason'] == reason


@pytest.mark.parametrize('evidence,coverage,reason', [
    (row(kind='', first='', last=''), [], 'access-without-exact-locator'),
    (row(), [cov('restricted')], 'access-contradicts-coverage'),
    (row(), [cov('online'), cov('not_digitised')], 'access-contradicts-coverage'),
])
def test_doubtful_access_is_not_ready(tmp_path, evidence, coverage, reason):
    out = A.ready_report(*files(tmp_path, [evidence], coverage, [('q1', 'open')]))
    assert out['ready'] == [] and out['not_ready'][0]['reason'] == reason


def test_access_and_restriction_of_the_same_tome_are_not_ready(tmp_path):
    restriction = row('q2', level='restriction', kind='', first='', last='')
    out = A.ready_report(*files(tmp_path, [row(), restriction], [cov('online')]))
    assert out['ready'] == []
    assert {r['reason'] for r in out['not_ready']} == {'access-contradicts-restriction', 'restricted'}


def test_other_book_or_nonoverlapping_restriction_does_not_hide_access(tmp_path):
    different = row('q2', level='restriction', book='Bautismos 4', kind='', first='', last='')
    earlier = row('q2', level='restriction', kind='', first='', last='')
    earlier[4:6] = [1790, 1799]
    out = A.ready_report(*files(tmp_path, [row(), different, earlier], [cov('online')]))
    assert [r['task'] for r in out['ready']] == ['q1']


def test_claimed_and_done_tasks_are_not_offered(tmp_path):
    out = A.ready_report(*files(tmp_path, [row(), row('q2')], [], [('q1', 'claimed'), ('q2', 'done')]))
    assert out['ready'] == [] and [(r['task'], r['reason']) for r in out['not_ready']] == [('q1', 'claimed')]


def test_folios_order_by_number_and_missing_coverage_is_shown_not_negated(tmp_path):
    out = A.ready_report(*files(tmp_path, [row(kind='folio', first='10r', last='10v'),
                                           row('q2', kind='folio', first='9v', last='9v')]))
    assert [r['first'] for r in out['ready']] == ['9v', '10r'] and out['ready'][0]['coverage'] == ['unknown']


def test_cli_bad_input_prints_nothing(tmp_path, capsys):
    c, q, e, t = files(tmp_path, [row('q9')])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 2
    assert capsys.readouterr().out == ''
    c, q, e, t = files(tmp_path, [row(first='15', last='12')])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 2
    c, q, e, t = files(tmp_path, [row()])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 0
    assert json.loads(capsys.readouterr().out)['ready']


def strict_inputs(tmp_path, *, parish='San Ejemplo', commune='Villazul', kind='baptisms',
                  effective=(1800, 1801), shelfmark='EX/076', permalink='', first_unread='13',
                  heading='Bautismos, enero de 1800', resume='rubric-confirmed-unread'):
    cover, queue, _, _ = files(tmp_path, [], [cov('online')], [('q1', 'open')])
    targets = tmp_path / 'targets.tsv'
    targets.write_text('task\tcommune\tparish\trecord_type\tyear_from\tyear_to\n'
                       'q1\tVillazul\tSan Ejemplo\tbaptisms\t1800\t1801\n')
    evidence = tmp_path / 'strict.tsv'
    new_cols = ('commune', 'shelfmark', 'permalink', 'first_unread', 'rubric', 'resume')
    item = row()[:13]
    item[2:6] = [parish, kind, *effective]
    values = [*item, commune, shelfmark, permalink, first_unread, heading, resume]
    evidence.write_text('\t'.join([*A.EVIDENCE_COLS[:13], *new_cols]) + '\n' + '\t'.join(map(str, values)) + '\n')
    return cover, queue, str(evidence), str(targets)


def test_same_commune_does_not_establish_the_historical_parish(tmp_path):
    out = A.ready_report(*strict_inputs(tmp_path, parish='San Otro'))
    assert out['ready'] == []
    assert out['not_ready'][0]['reason'] == 'historical-parish-mismatch'
    assert out['not_ready'][0]['scope_match'] == {'commune': True, 'parish': False, 'record_type': True}


def test_ready_carries_actual_unread_heading_and_locator(tmp_path):
    out = A.ready_report(*strict_inputs(tmp_path))
    assert out['not_ready'] == []
    [item] = out['ready']
    assert (item['shelfmark'], item['first_unread'], item['rubric']) == ('EX/076', '13', 'Bautismos, enero de 1800')


@pytest.mark.parametrize('opts,reason', [
    ({'commune': 'Paraje Ajeno'}, 'commune-mismatch'),
    ({'kind': 'burials'}, 'record-type-mismatch'),
    ({'effective': (1801, 1802)}, 'effective-coverage-incomplete'),
    ({'shelfmark': ''}, 'missing-permalink-or-shelfmark'),
    ({'resume': 'bounded-jump'}, 'unread-rubric-unconfirmed'),
    ({'heading': ''}, 'unread-rubric-unconfirmed'),
    ({'first_unread': '17'}, 'unread-rubric-outside-copy'),
])
def test_ready_never_guesses_absent_grounding(tmp_path, opts, reason):
    out = A.ready_report(*strict_inputs(tmp_path, **opts))
    assert not out['ready'] and out['not_ready'][0]['reason'] == reason


def test_a_real_permalink_can_stand_without_a_shelfmark(tmp_path):
    args = strict_inputs(tmp_path, shelfmark='', permalink='https://archivo.example/ark:/99999/B076')
    out = A.ready_report(*args)
    assert out['ready'][0]['permalink'] == 'https://archivo.example/ark:/99999/B076'


def test_unspecified_target_or_folio_side_cannot_be_a_confirmed_start(tmp_path):
    good = row(kind='folio', first='12r', last='14v')
    good[-3] = '13'
    args = files(tmp_path, [good], [cov('online')])
    assert A.ready_report(*args)['not_ready'][0]['reason'] == 'unread-rubric-unconfirmed'
    Path(args[3]).write_text('\t'.join(A.TARGET_COLS) + '\n')
    out = A.ready_report(*args)
    assert not out['ready'] and out['not_ready'][0]['reason'] == 'search-scope-unrecorded'
    assert all(v is None for v in out['not_ready'][0]['scope_match'].values())


def test_invalid_permalink_does_not_look_like_evidence(tmp_path, capsys):
    c, q, e, t = strict_inputs(tmp_path, shelfmark='', permalink='https://login@archivo.example/copy')
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 2
    assert capsys.readouterr().out == ''


def test_ready_invalid_inputs_do_not_echo_private_paths_or_rows(tmp_path, capsys):
    c, q, e, t = files(tmp_path, [row()])
    args = ['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]
    Path(e).write_text(Path(e).read_text().replace('q1\t', 'private-case-ref\t'))
    assert A.main(args) == 2
    rejected = capsys.readouterr()
    assert rejected.out == '' and 'private-case-ref' not in rejected.err
    missing = tmp_path / 'private-ledger-prefix.tsv'
    args[6] = str(missing)
    assert A.main(args) == 2
    rejected = capsys.readouterr()
    assert rejected.out == '' and str(missing) not in rejected.err


def test_ready_cut_offers_five_disjoint_confirmed_openings(tmp_path, monkeypatch, capsys):
    tasks = [(f'q{i}', 'open') for i in range(1, 9)]
    evidence = [row(task, book=f'Bautismos {i}') for i, (task, _) in enumerate(tasks, 1)]
    evidence[-1][2] = 'San Otro'
    paths = files(tmp_path, evidence, [cov('online')], tasks)
    c, q, e, t = paths
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 0
    report = json.loads(capsys.readouterr().out)
    assert [r['task'] for r in report['ready']] == [f'q{i}' for i in range(1, 8)]
    assert report['not_ready'][0]['reason'] == 'historical-parish-mismatch'

    # Separate reviewed declarations, not inferred from URLs, cotes or a queue reservation.
    dependency = (('route-a',), ('route-a',), ('route-c',), ('route-d',),
                  ('route-e',), ('route-f',), ('route-g',))
    now = Q.ready_pair_timestamp('2031-01-10T00:00:00Z')
    monkeypatch.setattr(Q, 'ready_pair_clock', lambda: now)
    candidates = [dict(id=item['task'], priority=100-i, state='ready', unit_key=f'unit-{i}',
                       dependencies=list(dependency[i]), dependencies_complete=True)
                  for i, item in enumerate(report['ready'])]
    cut = dict(schema_version=1, observed_at='2031-01-10T00:00:00Z',
               valid_until='2031-01-10T00:10:00Z', candidates=candidates)
    cut_path = tmp_path / 'cut.json'
    cut_path.write_text(json.dumps(cut), encoding='utf-8')
    before = [Path(p).read_bytes() for p in (*paths, cut_path)]
    assert Q.main(['ready-pair', str(cut_path), '--parallel', '5']) == 0
    assert json.loads(capsys.readouterr().out)['suggested'] == ['q1', 'q3', 'q4', 'q5', 'q6']
    assert [Path(p).read_bytes() for p in (*paths, cut_path)] == before


def test_restriction_follows_explicit_copy_aliases_but_not_names_or_other_periods(tmp_path):
    copy_url = 'https://archivo.example/records/copy-a'
    alternate_url = 'https://archivo.example/records/copy-b'
    tasks = [(f'q{i}', 'open') for i in range(1, 7)]
    access = row()
    access[14:16] = ['', copy_url]
    first_bridge = row('q2', level='inventory', kind='', first='', last='')
    first_bridge[14:16] = ['EX/3', copy_url]
    second_bridge = row('q3', level='inventory', kind='', first='', last='')
    second_bridge[14:16] = ['EX/3', alternate_url]
    restriction = row('q4', level='restriction', kind='', first='', last='')
    restriction[14:16] = ['', alternate_url]
    separate = row('q5')
    separate[14:16] = ['OTHER/3', '']  # same label, not an alias
    another_scope = row('q6')
    another_scope[1] = 'Archivo Segundo'
    another_scope[14:16] = ['', copy_url]  # no alias across repository scopes
    records = [access, first_bridge, second_bridge, restriction, separate, another_scope]
    for data in (records, list(reversed(records))):
        out = A.ready_report(*files(tmp_path, data, tasks=tasks))
        assert {r['task'] for r in out['ready']} == {'q5', 'q6'}
        assert {r['task']: r['reason'] for r in out['not_ready']}['q1'] == 'access-contradicts-restriction'
    restriction[4:6] = [1798, 1799]
    out = A.ready_report(*files(tmp_path, records, tasks=tasks))
    assert {r['task'] for r in out['ready']} == {'q1', 'q5', 'q6'}


def test_not_ready_cli_only_emits_opaque_task_reason_and_scope_flags(tmp_path, capsys):
    wrong = row()
    wrong[2] = 'San Privado'
    wrong[12] = 'private-evidence-ref'
    wrong[14:18] = ['private-shelfmark', 'https://archivo.example/private-copy', '13', 'private-rubric']
    c, q, e, t = files(tmp_path, [wrong], tasks=[('q1', 'open')])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out['ready'] == []
    assert out['not_ready'] == [{'task': 'q1', 'reason': 'historical-parish-mismatch',
                                 'scope_match': {'commune': True, 'parish': False, 'record_type': True}}]


@pytest.mark.parametrize('value,reason', [('not-an-instant', 'invalid-next-at'), ('2031-01-11', 'not-due'),
                                         ('2031-01-09', None), ('', None)])
def test_ready_never_offers_a_task_with_bad_or_future_next_at(tmp_path, value, reason):
    c, q, e, t = files(tmp_path, [row()], tasks=[('q1', 'open')])
    header, line = Path(q).read_text().splitlines()
    fields = line.split('\t')
    fields[Q.COLUMNS.index('next_at')] = value
    Path(q).write_text(header + '\n' + '\t'.join(fields) + '\n')
    report = A.ready_report(c, q, e, t, now=Q.ready_pair_timestamp('2031-01-10T00:00:00Z'))
    if reason:
        assert not report['ready'] and report['not_ready'][0]['reason'] == reason
    else:
        assert report['ready'] and not report['not_ready']


@pytest.mark.parametrize('first,last', [('12', '14v'), ('12r', '14'), ('12', '14')])
def test_folio_boundaries_without_a_face_fail_without_partial_output(tmp_path, capsys, first, last):
    bad = row('q2', kind='folio', first=first, last=last)
    bad[16] = '13r'
    c, q, e, t = files(tmp_path, [row(), bad])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t]) == 2
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize('field,value', [(0, 'Otro Archivo'), (1, 'Parroquia Ajena'),
                                         (2, 'burials'), (0, 'archivo ejemplo'),
                                         (1, 'San Ejemplo '), (1, 'San Éjemplo')])
def test_ready_ignores_coverage_outside_the_literal_scope(tmp_path, field, value):
    unrelated = cov('restricted')
    unrelated[field] = value
    out = A.ready_report(*files(tmp_path, [row()], [cov('online'), unrelated]))
    assert out['ready'][0]['coverage'] == ['online']


def test_ready_keeps_every_matching_assertion_and_inclusive_year(tmp_path):
    earlier = cov('online')
    earlier[3:5] = [1799, 1800]
    later = cov('unknown')
    later[3:5] = [1801, 1802]
    outside = cov('restricted')
    outside[3:5] = [1798, 1799]
    out = A.ready_report(*files(tmp_path, [row()], [earlier, later, earlier, outside]))
    assert out['ready'][0]['coverage'] == ['online', 'unknown']
    conflict = cov('restricted')
    conflict[3:5] = [1800, 1800]
    for coverage in ([earlier, conflict], [conflict, earlier]):
        out = A.ready_report(*files(tmp_path, [row()], coverage))
        assert out['ready'] == []
        assert out['not_ready'][0]['reason'] == 'access-contradicts-coverage'


def test_ready_parses_unused_coverage_even_without_tasks(tmp_path):
    invalid = cov('online')
    invalid[0] = 'Otro Archivo'
    invalid[3:5] = [1801, 1800]
    c, q, e, t = files(tmp_path, [], [cov('online'), invalid], tasks=())
    with pytest.raises(ValueError, match='coverage TSV line 3'):
        A.ready_report(c, q, e, t)


def same_file(tmp_path, rows):
    p = tmp_path / 'o.tsv'
    p.write_text('group\tarchive\tshelfmark\n' + ''.join('\t'.join(r) + '\n' for r in rows), encoding='utf-8')
    return str(p)


def test_two_copies_of_one_original_say_which_one_to_open(tmp_path):
    """Two shelfmarks of one original are one reading: the report names the other copy and which one is further."""
    here = row(first='12', last='15')
    there = row(first='20', last='25', book='Bautismos 4')
    c, q, e, t = files(tmp_path, [here, there], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    by_first = {r['first']: r for r in out['ready']}
    assert by_first['12']['same_original'] == ['Archivo Ejemplo EX/4']
    assert by_first['12']['same_original_preferred'] == 'Archivo Ejemplo EX/4'
    assert by_first['20']['same_original'] == ['Archivo Ejemplo EX/3']
    assert 'same_original_preferred' not in by_first['20'], 'the copy that is further along is the one to open'


def test_without_the_file_nothing_changes(tmp_path):
    c, q, e, t = files(tmp_path, [row()], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t)
    assert 'same_original' not in out['ready'][0]
    assert 'same_original_preferred' not in out['ready'][0]


@pytest.mark.parametrize('rows,why', [
    ([('g1', 'Archivo Ejemplo', 'EX/3')], 'one copy'),
    ([('g1', 'A', 'X/1'), ('g2', 'A', 'X/1')], 'already a copy'),
    ([('g1', 'A', 'X/1'), ('g1', 'A', 'X/2'), ('g2', 'A', 'X/2'), ('g2', 'A', 'X/3')], 'already a copy'),
])
def test_a_bad_groups_file_is_refused(tmp_path, rows, why):
    with pytest.raises(ValueError) as err:
        A.same_original_groups(same_file(tmp_path, rows))
    assert why in str(err.value)


def test_the_cli_refuses_a_bad_groups_file_without_printing_a_report(tmp_path, capsys):
    c, q, e, t = files(tmp_path, [row()], [cov('online')], [('q1', 'open')])
    bad = same_file(tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3')])
    assert A.main(['ready', '--coverage', c, '--queue', q, '--evidence', e, '--targets', t,
                   '--same-original', bad]) == 2
    assert capsys.readouterr().out == ''


def test_a_view_number_and_a_folio_number_are_not_ordered_by_size(tmp_path):
    """One copy counts views and the other folios: the larger number is not the copy that is further along."""
    folios = row(kind='folio', first='400r', last='1000v')
    folios[16] = '420r'
    views = row(first='5', last='40', book='Bautismos 4')
    views[16] = '30'
    c, q, e, t = files(tmp_path, [folios, views], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    by_first = {r['first']: r for r in out['ready']}
    assert by_first['400r']['same_original_preferred'] == 'Archivo Ejemplo EX/4'
    assert 'same_original_preferred' not in by_first['5'], 'the copy that is further along is the one to open'


def test_two_copies_of_one_original_are_compared_by_the_share_already_read(tmp_path):
    """Two view-numbered copies can still start at different numbers: the share read, not the number, says which."""
    ahead = row(first='10', last='100')
    ahead[16] = '60'
    behind = row(first='500', last='600', book='Bautismos 4')
    behind[16] = '505'
    c, q, e, t = files(tmp_path, [ahead, behind], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    by_first = {r['first']: r for r in out['ready']}
    assert by_first['500']['same_original_preferred'] == 'Archivo Ejemplo EX/3'
    assert 'same_original_preferred' not in by_first['10']


def test_a_copy_of_a_single_position_names_no_preferred_copy(tmp_path):
    """A copy whose range is one position has no share to compare, so the group is listed without a preference."""
    single = row(kind='folio', first='9v', last='9v')
    other = row(first='12', last='15', book='Bautismos 4')
    other[16] = '13'
    c, q, e, t = files(tmp_path, [single, other], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    assert {r['first']: r['same_original'] for r in out['ready']} == {
        '9v': ['Archivo Ejemplo EX/4'], '12': ['Archivo Ejemplo EX/3']}
    assert all('same_original_preferred' not in r for r in out['ready'])


def test_the_back_of_a_folio_is_further_along_than_its_front(tmp_path):
    """A folio has two faces, and a copy at 41v has read more than one at 41r: the face decides, not the number."""
    back = row(kind='folio', first='40r', last='41v')
    back[16] = '41v'
    front = row(kind='folio', first='40r', last='41v', book='Bautismos 4')
    front[16] = '41r'
    c, q, e, t = files(tmp_path, [back, front], [cov('online')], [('q1', 'open')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    by_shelfmark = {r['shelfmark']: r for r in out['ready']}
    assert by_shelfmark['EX/4']['same_original_preferred'] == 'Archivo Ejemplo EX/3'
    assert 'same_original_preferred' not in by_shelfmark['EX/3']


def test_a_copy_that_is_not_ready_is_named_as_a_copy(tmp_path):
    """A copy of the same original that is not ready is still a copy: the ready one names it and why it is not offered."""
    ready = row()
    waiting = row('q2', kind='', first='', last='', book='Bautismos 4')
    c, q, e, t = files(tmp_path, [ready, waiting], [cov('online')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    assert out['not_ready'][0]['reason'] == 'access-without-exact-locator'
    item = out['ready'][0]
    assert item['same_original_not_ready'] == ['Archivo Ejemplo EX/4 (access-without-exact-locator)']
    assert 'same_original' not in item, 'the only other copy is not ready, so there is no ready copy to open'
    assert 'same_original_preferred' not in item


def test_ready_copies_and_a_copy_that_is_not_ready_are_both_named(tmp_path):
    here = row(first='12', last='15')
    there = row(first='20', last='25', book='Bautismos 4')
    waiting = row('q2', kind='', first='', last='', book='Bautismos 5')
    c, q, e, t = files(tmp_path, [here, there, waiting], [cov('online')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4'),
                   ('g1', 'Archivo Ejemplo', 'EX/5')]))
    by_first = {r['first']: r for r in out['ready']}
    assert by_first['12']['same_original'] == ['Archivo Ejemplo EX/4']
    assert by_first['12']['same_original_not_ready'] == ['Archivo Ejemplo EX/5 (access-without-exact-locator)']
    assert by_first['20']['same_original'] == ['Archivo Ejemplo EX/3']
    assert by_first['20']['same_original_not_ready'] == ['Archivo Ejemplo EX/5 (access-without-exact-locator)']


def test_a_group_with_no_ready_copy_names_nothing(tmp_path):
    """Nothing to annotate when no copy of the original is ready: the notes ride on the ready rows."""
    a = row(kind='', first='', last='')
    b = row('q2', kind='', first='', last='', book='Bautismos 4')
    c, q, e, t = files(tmp_path, [a, b], [cov('online')])
    out = A.ready_report(c, q, e, t, same_original_path=same_file(
        tmp_path, [('g1', 'Archivo Ejemplo', 'EX/3'), ('g1', 'Archivo Ejemplo', 'EX/4')]))
    assert out['ready'] == []
    assert all('same_original' not in r for r in out['not_ready'])
