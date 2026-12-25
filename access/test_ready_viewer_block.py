import json
from pathlib import Path

import pytest

import gwt_access as A
from test_ready import cov, files, row

ROUTE = 'https://viewer.example.test/open/unit-demo'
OTHER_ROUTE = 'https://viewer.example.test/open/unit-neighbor'
ALTERNATE = 'https://other.example.test/open/different-copy'


def positive(task='q1', route=ROUTE, book='Bautismos 3', first_unread='12'):
    item = row(task, book=book)
    item[15], item[16] = route, first_unread
    return item


def forbidden(task='q1', route=ROUTE, view='', book='Bautismos 3'):
    item = row(task, level='facsimile-forbidden', kind='image' if view else '',
               first=view, last=view, book=book)
    item[12], item[15], item[16:19] = 'private:forbidden-demo', route, ['', '', '']
    return item


def test_visible_catalogue_and_thumbnail_cannot_override_a_blocked_facsimile(tmp_path):
    index = row(level='index', kind='', first='', last=''); index[15:19] = [ROUTE, '', '', '']
    c, q, e, t = files(tmp_path, [index, positive(), forbidden(), positive('q2', OTHER_ROUTE, 'Bautismos 4')], [cov('online')])
    out = A.ready_report(c, q, e, t)
    assert [x['task'] for x in out['ready']] == ['q2']
    reasons = [x['reason'] for x in out['not_ready'] if x['task'] == 'q1']
    assert 'facsimile-forbidden' in reasons and 'index-only' in reasons
    assert ROUTE not in json.dumps(out) and 'private:forbidden' not in json.dumps(out)


def test_one_view_failing_does_not_blacklist_a_distinct_view_or_copy(tmp_path):
    c, q, e, t = files(tmp_path, [positive(), forbidden(view='12'),
                                  positive('q2', ROUTE, first_unread='13'), positive('q2', ALTERNATE)], [cov('online')])
    out = A.ready_report(c, q, e, t)
    assert [(x['task'], x['permalink'], x['first_unread']) for x in out['ready']] == [
        ('q2', ALTERNATE, '12'), ('q2', ROUTE, '13')]
    assert next(x for x in out['not_ready'] if x['task']=='q1')['reason'] == 'facsimile-forbidden'


def test_no_shelfmark_only_ready_when_its_declared_viewer_route_has_failed(tmp_path):
    c, q, e, t = files(tmp_path, [positive(route=''), forbidden(), positive('q2', ALTERNATE)], [cov('online')])
    out = A.ready_report(c, q, e, t)
    assert [x['task'] for x in out['ready']] == ['q2']
    assert 'facsimile-route-unconfirmed' in [x['reason'] for x in out['not_ready'] if x['task']=='q1']


def test_viewer_failure_does_not_migrate_between_parishes_or_nonoverlapping_years(tmp_path):
    failed = forbidden(); failed[4:6]=[1780, 1790]
    other = forbidden(); other[2]='San Otro'
    out = A.ready_report(*files(tmp_path, [positive(), failed, other], [cov('online')]))
    assert [x['task'] for x in out['ready']] == ['q1']


@pytest.mark.parametrize('case',['missing-route','scope-too-wide','positive-cursor','bracket-without-kind'])
def test_invalid_forbidden_receipt_has_no_partial_output(tmp_path,capsys,case):
    denied=forbidden(view='12')
    if case=='missing-route': denied[15]=''
    if case=='scope-too-wide': denied[10]='15'
    if case=='positive-cursor': denied[16:19]=['12','Bautismos','rubric-confirmed-unread']
    if case=='bracket-without-kind': denied[8]=''
    c,q,e,t=files(tmp_path,[positive(),denied],[cov('online')]); before=[Path(x).read_bytes() for x in (c,q,e,t)]
    assert A.main(['ready','--coverage',c,'--queue',q,'--evidence',e,'--targets',t])==2
    out=capsys.readouterr()
    assert not out.out and ROUTE not in out.err and e not in out.err
    assert [Path(x).read_bytes() for x in (c,q,e,t)]==before


def test_same_route_with_unrelated_numbering_is_not_proven_open_for_the_target(tmp_path):
    bad = forbidden(view='12')
    candidate = positive(); candidate[8:11] = ['folio','10r','12v']; candidate[16]='11r'
    out = A.ready_report(*files(tmp_path,[candidate,bad],[cov('online')]))
    assert not out['ready'] and 'facsimile-locator-unconfirmed' in [r['reason'] for r in out['not_ready']]


def test_failure_in_a_separate_task_applies_only_to_the_matching_exact_route(tmp_path):
    out = A.ready_report(*files(tmp_path,[positive(),forbidden('q2'),positive('q2',OTHER_ROUTE,'Bautismos 4')],[cov('online')]))
    assert [(r['task'],r['permalink']) for r in out['ready']] == [('q2',OTHER_ROUTE)]


def test_failed_route_does_not_join_aliases_when_assessing_a_separate_restriction(tmp_path):
    denied = forbidden(view='12'); denied[14]='EX/4'
    restriction = row('q2', level='restriction', kind='', first='', last='', book='Bautismos 4')
    restriction[15:19]=['','','','']
    candidate = positive('q1',first_unread='13')
    out = A.ready_report(*files(tmp_path,[candidate,denied,restriction],[cov('online')]))
    assert [(r['task'],r['permalink']) for r in out['ready']] == [('q1',ROUTE)]
