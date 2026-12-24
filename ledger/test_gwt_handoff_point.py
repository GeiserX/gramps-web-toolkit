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
