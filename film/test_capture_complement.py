"""Invented facsimiles of one physical leaf, with different readable portions."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_film as F


def manifest():
    scope = dict(unit='UNIT-DEMO', folio=42, side='v', entry='ENTRY-DEMO')
    common = scope | dict(same_original_verified=True, kind='same-leaf-facsimile')
    return dict(schema_version=1, target=scope, needed=['parents','date'],
        baseline=common | dict(capture='CAP-A', sha256='a'*64, readable=['date']),
        alternatives=[common | dict(capture='CAP-B', sha256='b'*64, readable=['date','parents'])])


def test_only_newly_readable_field_is_proposed_as_same_original():
    assert F.capture_complement(manifest()) == dict(schema_version=1, status='review-alternative-capture',
        missing=['parents'], candidates=[dict(capture='CAP-B', review_fields=['parents'])],
        scope='same-original rereading only; not an independent record or verified transcription')


@pytest.mark.parametrize('change', [dict(unit='OTHER'), dict(entry='OTHER'), dict(side='r'), dict(folio=43),
    dict(same_original_verified=False), dict(kind='copy'), dict(sha256='a'*64), dict(readable=['date'])])
def test_reconstructions_other_faces_and_repeated_bytes_do_not_help(change):
    m = manifest()
    m['alternatives'][0].update(change)
    out = F.capture_complement(m)
    assert out['status'] == 'no-verified-complement' and out['candidates'] == []


def test_stops_when_baseline_already_readable_or_identity_not_proved():
    m = manifest()
    m['baseline']['readable'].append('parents')
    assert F.capture_complement(m)['status'] == 'nothing-requested-to-reread'
    m['baseline']['same_original_verified'] = False
    assert F.capture_complement(m)['status'] == 'insufficient-baseline'


def test_scope_and_byte_dedup_stay_conservative():
    m = manifest()
    m['alternatives'] += [m['alternatives'][0] | dict(capture='CAP-C')]
    assert len(F.capture_complement(m)['candidates']) == 1
    m['alternatives'][1]['readable'] = ['signature']
    assert F.capture_complement(m)['candidates'] == []
    m['alternatives'][1] = m['alternatives'][0] | dict(sha256='f'*64)
    with pytest.raises(ValueError): F.capture_complement(m)


def test_cli_prints_neither_input_digest_nor_prose_or_local_file(tmp_path, capsys):
    m = manifest() | dict(note='PRIVATE-MUST-NOT-APPEAR')
    p = tmp_path/'captures.json'
    raw = json.dumps(m)
    p.write_text(raw)
    assert F.main(['capture-complement',str(p)]) == 0
    result = capsys.readouterr()
    assert json.loads(result.out)['status'] == 'review-alternative-capture'
    assert 'SHA' not in result.out and 'b'*64 not in result.out and 'PRIVATE' not in result.out and p.read_text() == raw
