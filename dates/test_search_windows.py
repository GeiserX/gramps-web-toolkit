"""Entirely invented date-evidence cases for the supplemental search contract."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import gwt_dates as D


def request(rule='roster-transition'):
    target = dict(target_key='death:I-DEMO', act_kind='death', direct_status='confirmed',
                  event_window=dict(act_kind='death', **{'from': '1930', 'to': '1937'}, evidence_id='EV-BASE'),
                  prior_search_windows=[dict(kind='search-priority', **{'from': '1931', 'to': '1934'})])
    base = dict(rule=rule, evidence_id='EV-1', identity_status='confirmed', linked_to_target=True)
    if rule == 'roster-transition':
        base.update(observed_before='1930', observed_after='1935', same_perimeter=True, coverage_complete=True,
                    household_identity='confirmed', present_before=True, household_persists=True,
                    absence_scope='person', continuity_expected=True, corroboration='widowhood-change')
    else:
        base.update(delay_attested=True, registration_window={'from': '1938-02', 'to': '1939', 'series_id': 'REG-DEMO'})
    return dict(schema_version=1, target=target, signals=[base])


def test_late_filing_adds_only_the_documented_registration_window():
    m = request('late-filing')
    m['signals'][0]['literal'] = 'local note must not pass into output'
    r = D.search_windows(m)
    assert r['proposed'] == [dict(kind='registration', **{'from': '1938-02', 'to': '1939'}, series_id='REG-DEMO', evidence_ids=['EV-1'])]
    assert r['event_window'] == m['target']['event_window']
    assert r['prior_search_windows'] == m['target']['prior_search_windows']
    assert 'local note' not in str(r)


@pytest.mark.parametrize('key,value,reason', [
    ('delay_attested', False, 'delay-not-attested'),
    ('registration_window', None, 'registration-window-unknown'),
    ('registration_window', {'from': '1937', 'to': '1939', 'series_id': 'REG-DEMO'}, 'registration-not-proven-later'),
    ('event_window', {'act_kind':'birth','from':'1880','to':'1881','evidence_id':'EV-B'}, 'event-window-not-for-target'),
    ('event_window', None, 'event-window-not-for-target'),
])
def test_late_filing_does_not_guess_a_delay_or_borrow_a_birth_year(key,value,reason):
    m=request('late-filing')
    (m['target'] if key=='event_window' else m['signals'][0])[key]=value
    r=D.search_windows(m)
    assert r['proposed']==[] and r['held']==[dict(evidence_id='EV-1',reason=reason)]
    assert r['event_window']==m['target']['event_window']


def test_person_leaves_a_persistent_household_with_corroboration():
    m=request()
    r=D.search_windows(m)
    assert r['proposed']==[dict(kind='search-priority', **{'from':'1930','to':'1935'}, evidence_ids=['EV-1'])]
    assert r['event_window']==m['target']['event_window'] and not r['held']


@pytest.mark.parametrize('key,value,reason', [
    ('same_perimeter',False,'incomparable-rosters'),
    ('coverage_complete',False,'incomparable-rosters'),
    ('household_identity','unresolved','incomparable-rosters'),
    ('present_before',False,'no-person-transition'),
    ('household_persists',False,'no-person-transition'),
    ('absence_scope','whole-household','no-person-transition'),
    ('continuity_expected',False,'no-continuity-support'),
    ('corroboration','none','no-continuity-support'),
    ('observed_after','1930-10','roster-order-uncertain'),
    ('observed_after',None,'roster-order-uncertain'),
    ('act_kind','birth','wrong-act-for-roster-priority'),
])
def test_incomparable_or_single_absence_does_not_narrow_an_event(key,value,reason):
    m=request()
    (m['target'] if key=='act_kind' else m['signals'][0])[key]=value
    r=D.search_windows(m)
    assert r['proposed']==[] and r['held']==[dict(evidence_id='EV-1',reason=reason)]
    assert r['event_window']==m['target']['event_window']


@pytest.mark.parametrize('key,value,reason',[('identity_status','unresolved','identity-unresolved'),
    ('linked_to_target',False,'not-linked-to-target'),('direct_status','unresolved','direct-line-unresolved')])
def test_unknown_identity_or_direct_line_is_held(key,value,reason):
    m=request()
    (m['target'] if key=='direct_status' else m['signals'][0])[key]=value
    assert D.search_windows(m)['held']==[dict(evidence_id='EV-1',reason=reason)]


def test_already_planned_window_is_not_reopened():
    m=request()
    m['target']['prior_search_windows'].append(dict(kind='search-priority', **{'from':'1930','to':'1935'}))
    r=D.search_windows(m)
    assert not r['proposed'] and r['held']==[dict(evidence_id='EV-1',reason='already-planned')]


def test_duplicates_share_one_window_but_conflicting_same_evidence_is_invalid():
    m=request()
    m['signals'].extend([dict(m['signals'][0]),dict(m['signals'][0],evidence_id='EV-2')])
    assert D.search_windows(m)['proposed'][0]['evidence_ids']==['EV-1','EV-2']
    m['signals'][1]['observed_after']='1936'
    with pytest.raises(ValueError,match='conflicting search-window evidence'):
        D.search_windows(m)


def test_cli_is_read_only_and_rejects_invalid_json(tmp_path,capsys):
    path=tmp_path/'input.json'
    raw=json.dumps(request())
    path.write_text(raw,encoding='utf-8')
    assert D.main(['search-windows',str(path)])==0
    out=capsys.readouterr()
    assert json.loads(out.out)['proposed'][0]['to']=='1935' and not out.err
    assert path.read_text(encoding='utf-8')==raw
    path.write_text('{"schema_version":1,"schema_version":1}',encoding='utf-8')
    assert D.main(['search-windows',str(path)])==2
    out=capsys.readouterr()
    assert not out.out and 'duplicate key' in out.err


def test_an_existing_window_deduplicates_only_in_the_same_series_and_scope():
    m=request('late-filing')
    m['target']['prior_search_windows'].append(dict(kind='registration', series_id='REG-OTHER', **{'from':'1938-01-01','to':'1939-12-31'}))
    assert len(D.search_windows(m)['proposed'])==1
    m['target']['prior_search_windows'][-1]['series_id']='REG-DEMO'
    r=D.search_windows(m)
    assert not r['proposed'] and r['held']==[dict(evidence_id='EV-1', reason='already-planned')]


def test_registration_and_roster_day_boundaries_must_be_strictly_ordered():
    m=request('late-filing')
    m['signals'][0]['registration_window']['from']='1937-12-31'
    assert D.search_windows(m)['held'][0]['reason']=='registration-not-proven-later'
    m=request()
    m['signals'][0].update(observed_before='1930',observed_after='1930-12-31')
    assert D.search_windows(m)['held'][0]['reason']=='roster-order-uncertain'


def test_union_of_prior_windows_applies_only_when_contiguous_in_the_same_scope():
    m = request('late-filing')
    m['signals'][0]['registration_window'] = {'from':'1938-02','to':'1938-04','series_id':'REG-DEMO'}
    a = dict(kind='registration', series_id='REG-DEMO', **{'from':'1938-02','to':'1938-03-15'})
    b = dict(kind='registration', series_id='REG-DEMO', **{'from':'1938-03-16','to':'1938-04'})
    for parts in ([a,b],[b,a],[a,dict(b, **{'from':'1938-03-10'})]):
        m['target']['prior_search_windows'] = parts
        out = D.search_windows(m)
        assert not out['proposed'] and out['held'] == [dict(evidence_id='EV-1',reason='already-planned')]
        assert out['prior_search_windows'] == parts
    for gap in (dict(b, **{'from':'1938-03-17'}),dict(b,series_id='REG-OTHER'),dict(b,kind='search-priority')):
        m['target']['prior_search_windows']=[a,gap]
        assert D.search_windows(m)['proposed'] and not D.search_windows(m)['held']


def test_roster_priority_disagreement_is_visible_and_does_not_replace_the_event():
    m=request()
    original_event=m['target']['event_window'].copy()
    for before,after in [('1914','1915'),('1940','1941')]:
        m['signals'][0].update(observed_before=before,observed_after=after)
        out=D.search_windows(m)
        assert out['event_window']==original_event and m['target']['event_window']==original_event
        assert out['proposed']==[]
        assert out['held']==[dict(evidence_id='EV-1',reason='conflicts-with-event-window',
                                   window={'kind':'search-priority','from':before,'to':after})]
    m['signals'][0].update(observed_before='1929',observed_after='1930')
    assert D.search_windows(m)['proposed']  # partial intersection is not a conflict and is not clipped
    m['target']['event_window']['act_kind']='birth'
    m['signals'][0].update(observed_before='1914',observed_after='1915')
    assert D.search_windows(m)['proposed']  # a date for another act does not veto this search
