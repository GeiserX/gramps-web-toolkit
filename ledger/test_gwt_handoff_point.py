"""Synthetic exact handoff tests; every identifier and line is invented."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import subprocess
import sys

import pytest

import gwt_handoff_point as H
import gwt_ledger as L


@pytest.fixture
def cut():
    fields = L.COLUMNS + L.READING_COLUMNS + L.SCOPE_COLUMNS
    def line(first, last, scope, ref, source='ark:/fake/qrl'):
        row = dict(ark=source, image_from=str(first), image_to=str(last), date='2031-01-10', result='partial',
                   reader='reader-demo', scope=scope, ref=ref)
        return '\t'.join(row.get(key, '') for key in fields)
    raw = ('\n'.join(['\t'.join(fields), line(5, 8, '', 'closed-views'), line(9, 10, 'transcription', 'text'),
                      line(9, 9, 'crop', 'reviewed-crop'), line(9, 9, 'crop', 'other source', 'ark:/fake/other')]) + '\n').encode()
    mark = dict(case='Q1', subject='Ana Quirell (inventada)', place='Villa Brumazul', target_interval='mayo 1731',
                act_kind='baptism', unit='demo-unit', exemplar='demo-copy', state='resume-reviewed', at='2031-01-10T00:11:00Z',
                last=dict(view=9, screen_side='left', folio='17', face='verso', entry=2),
                next=dict(view=9, screen_side='left', folio='17', face='verso', entry=3),
                last_literal='  Primera línea\nSegunda línea, ñ.  ', next_instruction='Primer renglón del asiento 3.',
                sought='la partida de bautismo de 1731', missing='las vistas 10 a 12, sin abrir',
                receipt=dict(reader='reader-demo', date='2031-01-10', scope='crop',
                             ref_sha256=hashlib.sha256(b'reviewed-crop').hexdigest()),
                crop_custodian='demo-custodian', manifestations=['demo-copy-a', 'demo-copy-g'])
    return raw, {'version': 1, 'ledger_sha256': hashlib.sha256(raw).hexdigest(), 'source': 'ark:/fake/qrl',
                 'range': [5, 12], 'total': 18, 'cursor': mark}


def test_exact_point_retains_literal_and_does_not_promote_crop_to_complete(cut):
    raw, data = cut
    report = H.project(raw, data)
    assert report['next_visual_image'] == 9 and report['covered'] == [[5, 8]]
    assert report['pending_visual_after_transcription'] == [[9, 10]]
    assert report['no_full_read_or_transcription'] == [[11, 12]]
    assert report['handoff']['last_literal'] == data['cursor']['last_literal']
    assert report['handoff']['next'] == data['cursor']['next']
    assert report['handoff']['last']['folio'] == '17'
    assert 'receipt' not in report['handoff']
    for hidden in ('reviewed-crop', 'other source', 'ark:/fake', 'reader-demo'):
        assert hidden not in json.dumps(report)


def test_missing_and_blocked_use_distinct_results_and_require_no_guessed_point(cut):
    raw, data = cut
    pending = H.project(raw, dict(data, cursor=None))
    assert pending['handoff'] is None and pending['cursor_status'] == 'not_attested'
    blocked = dict(data['cursor'], state='blocked-reviewed', next=None, next_instruction='Falta que abra la imagen.')
    result = H.project(raw, dict(data, cursor=blocked))
    assert result['cursor_status'] == 'blocked-reviewed' and result['handoff']['next'] is None
    assert result['next_visual_image'] == 9  # view-level candidate only, never granted access


@pytest.mark.parametrize('failure', ('wrong-hash', 'different-source', 'unreviewed-scope', 'future-view',
                                     'same-entry', 'different-face-same-side', 'malformed-literal', 'missing-date',
                                     'overwide-window', 'wrong-ref', 'bad-digest-syntax', 'duplicate-ref', 'old-view',
                                     'future-receipt-day', 'blocked-with-next'))
def test_refuses_missing_or_ambiguous_authority_for_the_point(cut, failure):
    raw, d = cut
    data = deepcopy(d); m = data['cursor']
    if failure == 'wrong-hash': data['ledger_sha256'] = '0' * 64
    if failure == 'different-source': data['source'] = 'ark:/fake/other'
    if failure == 'unreviewed-scope': m['receipt']['scope'] = 'transcription'
    if failure == 'future-view': m['next'].update(view=10, entry=1)
    if failure == 'same-entry': m['next']['entry'] = 2
    if failure == 'different-face-same-side': m['next'].update(face='recto', entry=1)
    if failure == 'malformed-literal': m['last_literal'] = 'word\0'
    if failure == 'missing-date': m['receipt']['date'] = '2031-02-30'
    if failure == 'overwide-window': data['range'] = [5, 30]
    if failure == 'wrong-ref': m['receipt']['ref_sha256'] = '1' * 64
    if failure == 'bad-digest-syntax': m['receipt']['ref_sha256'] = 'z' * 64
    if failure == 'duplicate-ref':
        raw += [line for line in raw.splitlines() if b'reviewed-crop' in line][0] + b'\n'
        data['ledger_sha256'] = hashlib.sha256(raw).hexdigest()
    if failure == 'old-view':
        m['last']['view'] = 7
        m['next']['entry'] = 1
        m['receipt'].update(scope='full', ref_sha256=hashlib.sha256(b'closed-views').hexdigest())
    if failure == 'future-receipt-day': m['at'] = '2031-01-09T23:59:59Z'
    if failure == 'blocked-with-next': m['state'] = 'blocked-reviewed'
    with pytest.raises(ValueError):
        H.project(raw, data)


def test_receipt_day_granularity_does_not_invent_an_hour(cut):
    raw, data = cut
    for when in ('2031-01-10T00:00:00Z', '2031-01-11T00:00:00Z'):
        assert H.project(raw, dict(data, cursor=dict(data['cursor'], at=when)))['cursor_status'] == 'resume-reviewed'


def test_cli_keeps_input_bytes_and_fails_without_echo_for_duplicate_fields(cut, tmp_path):
    raw, packet = cut
    frozen, review = tmp_path / 'ledger.tsv', tmp_path / 'review.json'
    frozen.write_bytes(raw)
    review.write_text(json.dumps(packet), encoding='utf-8')
    cmd = [sys.executable, str(Path(H.__file__)), '--frozen-ledger', str(frozen), '--reviewed', str(review)]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True)
    assert json.loads(out.stdout)['handoff']['last_literal'] == packet['cursor']['last_literal']
    before = review.read_bytes()
    assert frozen.read_bytes() == raw and review.read_bytes() == before
    review.write_text('{"version":1,"version":2,"sensitive":"no-echo"}', encoding='utf-8')
    out = subprocess.run(cmd, capture_output=True, text=True)
    assert not out.stdout and out.returncode == 2 and not any(word in out.stderr for word in ('no-echo', str(review)))
    assert frozen.read_bytes() == raw


def view_only(cut):
    raw, data = cut
    packet = deepcopy(data)
    for step in ('last', 'next'):
        packet['cursor'][step].update(folio=None, face=None)
    return raw, packet


def test_exact_resume_on_same_screen_when_printed_leaf_is_not_readable(cut):
    raw, data = view_only(cut)
    out = H.project(raw, data)
    assert out['cursor_status'] == 'resume-reviewed'
    assert out['handoff']['last'] == data['cursor']['last']
    assert out['handoff']['next'] == data['cursor']['next']
    assert out['covered'] == [[5, 8]] and out['next_visual_image'] == 9


def test_blocked_handoff_can_keep_view_and_literal_without_guessing_the_leaf(cut):
    raw, data = view_only(cut)
    data['cursor'].update(state='blocked-reviewed', next=None, next_instruction='Falta una imagen legible.')
    out = H.project(raw, data)
    assert out['cursor_status'] == 'blocked-reviewed' and out['handoff']['next'] is None
    assert out['handoff']['last']['folio'] is None and out['handoff']['last']['face'] is None
    assert out['covered'] == [[5, 8]]


@pytest.mark.parametrize('leading, step, field, value', (
    ('last', 'last', 'face', 'verso'), ('last', 'last', 'folio', '17'),
    ('last', 'next', 'screen_side', 'right'), ('last', 'next', 'entry', 4),
    ('last', 'next', 'view', 10), ('last', 'next', 'view', 8),
    ('last', 'next', 'folio', '17'), ('next', 'last', 'folio', '17'),
))
def test_no_view_only_resume_with_partial_leaf_data_or_an_uncertain_next_entry(cut, leading, step, field, value):
    raw, data = view_only(cut)
    data['cursor'][leading]['face'] = 'verso' if leading != step and field == 'folio' else None
    data['cursor'][step][field] = value
    with pytest.raises(ValueError):
        H.project(raw, data)


@pytest.mark.parametrize('known', ['last', 'next'])
def test_no_view_only_resume_when_only_one_side_attests_physical_coordinates(cut, known):
    raw, data = view_only(cut)
    data['cursor'][known].update(folio='17', face='verso')
    with pytest.raises(ValueError):
        H.project(raw, data)


def test_verified_previous_view_cannot_extend_view_only_resume_to_another_screen(cut):
    raw, data = view_only(cut)
    data['cursor']['last']['view'] = 8
    data['cursor']['receipt'].update(scope='full', ref_sha256=hashlib.sha256(b'closed-views').hexdigest())
    with pytest.raises(ValueError):
        H.project(raw, data)


@pytest.mark.parametrize('last_literal,next_literal', (('17','17'),('17','017'),('f. 017v','FOL. 17V'),
                                                       ('XVII','17'),('17','17r')))
def test_contiguous_take_keeps_last_if_leaf_advance_is_not_proven(cut,last_literal,next_literal):
    raw, data = cut
    fields = raw.decode().splitlines()[0].split('\t')
    marker = dict(ark=data['source'], image_from='9', image_to='9', date='2031-01-10', result='partial',
                  reader='reader-demo', scope='full', ref='recent-full')
    raw += ('\t'.join(marker.get(field, '') for field in fields) + '\n').encode()
    data['ledger_sha256'] = hashlib.sha256(raw).hexdigest()
    mark = data['cursor']
    mark['receipt'].update(scope='full', ref_sha256=hashlib.sha256(b'recent-full').hexdigest())
    mark['last']['folio'] = last_literal
    mark['next'] = dict(mark['last'], view=10, entry=1, folio=next_literal)
    blocked = H.project(raw, data)
    assert blocked['cursor_status'] == 'advance-not-attested'
    assert blocked['handoff']['next'] is None
    assert blocked['handoff']['last'] == mark['last']
    assert blocked['handoff']['last']['folio'] == last_literal
    assert blocked['next_visual_image'] == 10  # number only, never an exact approved point
    mark['last']['folio'] = 'F. 017v'
    mark['next'].update(folio='18', face='recto')
    assert H.project(raw, data)['handoff']['next'] == mark['next']


def test_same_view_equivalent_leaf_keeps_both_literals_and_exactly_advances_one_entry(cut):
    raw, data = cut
    mark = data['cursor']
    mark['last']['folio'] = 'F. 017v'
    mark['next']['folio'] = '17'
    result = H.project(raw, data)
    assert (result['handoff']['last']['folio'], result['handoff']['next']['folio']) == ('F. 017v','17')
    mark['next']['entry'] = mark['last']['entry']
    with pytest.raises(ValueError): H.project(raw, data)


def test_the_handoff_carries_what_was_sought_what_is_missing_and_the_last_view(cut):
    raw, data = cut
    result = H.project(raw, data)
    handoff = result['handoff']
    assert handoff['sought'] == 'la partida de bautismo de 1731'
    assert handoff['missing'] == 'las vistas 10 a 12, sin abrir'
    assert handoff['last']['view'] == 9, 'la ultima vista leida viaja con los otros dos campos'
    assert handoff['next_instruction'] == 'Primer renglón del asiento 3.'


@pytest.mark.parametrize('field', ['sought', 'missing'])
def test_a_mark_without_what_was_sought_or_what_is_missing_is_refused(cut, field):
    raw, data = cut
    broken = deepcopy(data)
    del broken['cursor'][field]
    with pytest.raises(ValueError):
        H.project(raw, broken)
