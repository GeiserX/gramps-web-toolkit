import json
from pathlib import Path

import pytest

import gwt_access as A
from test_ready import cov, files, row
from test_ready_viewer_block import ROUTE, OTHER_ROUTE, ALTERNATE, positive, forbidden


def unavailable(task='q1', route=ROUTE, view='', book='Bautismos 3'):
    item=forbidden(task,route,view,book)
    item[7]='facsimile-unavailable'
    item[12]='private:temporary-demo'
    return item


def test_503_cannot_be_catalogue_access_or_prohibition_and_leaves_neighbor_ready(tmp_path):
    index=row(level='index',kind='',first='',last='')
    index[15:19]=[ROUTE,'','','']
    out=A.ready_report(*files(tmp_path,[index,positive(),unavailable(),positive('q2',OTHER_ROUTE,'Bautismos 4')],[cov('online')]))
    assert [(x['task'],x['permalink']) for x in out['ready']]==[('q2',OTHER_ROUTE)]
    reasons={r['reason'] for r in out['not_ready'] if r['task']=='q1'}
    assert reasons=={'index-only','facsimile-unavailable'}
    assert ROUTE not in json.dumps(out) and 'private:temporary-demo' not in json.dumps(out)


def test_temporary_one_view_does_not_block_neighbor_or_second_copy(tmp_path):
    items=[positive(),unavailable(view='12'),positive('q2',ROUTE,first_unread='13'),positive('q2',ALTERNATE)]
    out=A.ready_report(*files(tmp_path,items,[cov('online')]))
    assert [(r['task'],r['permalink'],r['first_unread']) for r in out['ready']]==[('q2',ALTERNATE,'12'),('q2',ROUTE,'13')]


@pytest.mark.parametrize('mode',('missing-route','wide-range','invented-resume'))
def test_unsafe_temporary_receipt_fails_closed_without_writes(tmp_path,capsys,mode):
    failure=unavailable(view='12')
    if mode=='missing-route': failure[15]=''
    if mode=='wide-range': failure[10]='14'
    if mode=='invented-resume': failure[16:19]=['12','Bautismos','rubric-confirmed-unread']
    c,q,e,t=files(tmp_path,[positive(),failure],[cov('online')])
    before=[Path(x).read_bytes() for x in (c,q,e,t)]
    assert A.main(['ready','--coverage',c,'--queue',q,'--evidence',e,'--targets',t])==2
    captured=capsys.readouterr()
    assert not captured.out and ROUTE not in captured.err and e not in captured.err
    assert [Path(x).read_bytes() for x in (c,q,e,t)]==before


def test_503_reason_does_not_replace_a_separate_positive_403_observation(tmp_path):
    items=[positive(),unavailable(),forbidden()]
    out=A.ready_report(*files(tmp_path,items,[cov('online')]))
    assert not out['ready']
    assert {r['reason'] for r in out['not_ready'] if r['task']=='q1'}=={'facsimile-unavailable','facsimile-forbidden'}
    assert sum(r['reason']=='facsimile-forbidden' for r in out['not_ready'])==2


@pytest.mark.parametrize('view', ('','12'))
@pytest.mark.parametrize('failure_year', (1799,1802))
def test_years_do_not_revive_an_exact_unavailable_resource(tmp_path, view, failure_year):
    earlier=unavailable(view=view)
    earlier[4:6]=[failure_year,failure_year]
    candidate=positive('q2',ROUTE,first_unread='12')
    control=positive('q2',ALTERNATE,first_unread='12')
    out=A.ready_report(*files(tmp_path,[earlier,candidate,control],[cov('online')]))
    assert [(r['permalink'],r['first_unread']) for r in out['ready']]==[(ALTERNATE,'12')]
    assert any(r['task']=='q2' and r['reason']=='facsimile-unavailable' for r in out['not_ready'])


def test_view_identity_still_matters_outside_the_failure_rows_nominal_years(tmp_path):
    prior=unavailable(view='12')
    prior[4:6]=[1799,1799]
    out=A.ready_report(*files(tmp_path,[prior,positive('q2',ROUTE,first_unread='13')],[cov('online')]))
    assert [(r['permalink'],r['first_unread']) for r in out['ready']]==[(ROUTE,'13')]


def test_book_hint_without_exact_url_does_not_prove_same_resource_across_years(tmp_path):
    prior=unavailable()
    prior[4:6]=[1799,1799]
    out=A.ready_report(*files(tmp_path,[prior,positive('q2','')],[cov('online')]))
    assert [(r['permalink'],r['shelfmark']) for r in out['ready']]==[('','EX/3')]


def test_existing_403_keeps_its_nominal_year_filter(tmp_path):
    prior=forbidden()
    prior[4:6]=[1799,1799]
    out=A.ready_report(*files(tmp_path,[prior,positive('q2',ROUTE)],[cov('online')]))
    assert [(r['permalink'],r['first_unread']) for r in out['ready']]==[(ROUTE,'12')]
