"""Invented signature notes; the result never assigns literacy."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_transcription_review as T


def observation(**changes):
    return dict(act='ACT-1', evidence='EV-1', subject='SUB-DEMO', signer='OTHER-DEMO', kind='proxy',
                original_checked=True, attribution_verified=True) | changes


def manifest(*observations):
    return dict(schema_version=1, act='ACT-1', subject='SUB-DEMO', observations=list(observations))


def test_signed_on_behalf_is_not_subjects_signature_or_literacy():
    result = T.signature_check(manifest(observation()))
    assert result == dict(schema_version=1, status='proxy-only', observations=1,
                          scope='signature observations only; no literacy inferred')
    assert T.signature_check(manifest(observation(kind='own', signer='SUB-DEMO')))['status'] == 'own-signature-observed'


@pytest.mark.parametrize('change', [dict(act='ACT-2'), dict(subject='SOMEONE-ELSE'), dict(original_checked=False),
                                   dict(attribution_verified=False), dict(kind='unknown', signer=None),
                                   dict(kind='proxy', signer='SUB-DEMO'), dict(kind='own', signer='OTHER-DEMO')])
def test_unattributed_signature_elsewhere_is_not_identity_evidence(change):
    assert T.signature_check(manifest(observation(**change)))['status'] == 'insufficient'


@pytest.mark.parametrize('kind,expected', [('mark','mark-observed'),('no-signature','no-signature-observed')])
def test_mark_and_absence_are_not_literacy_claims(kind, expected):
    assert T.signature_check(manifest(observation(kind=kind, signer=None)))['status'] == expected


def test_mixed_observations_trigger_readback_without_dropping_either():
    proxy = observation()
    own = observation(evidence='EV-2', kind='own', signer='SUB-DEMO')
    got = T.signature_check(manifest(proxy, own, proxy))
    assert got['status'] == 'review-mixed' and got['observations'] == 2
    with pytest.raises(ValueError):T.signature_check(manifest(proxy, own | dict(evidence='EV-1')))


def test_cli_reads_without_echo_of_person_keys_or_write(tmp_path, capsys):
    p = tmp_path/'signature.json'
    text = json.dumps(manifest(observation()) | dict(notes='PRIVATE-TEXT'))
    p.write_text(text)
    assert T.main(['signature-check', str(p)]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)['status'] == 'proxy-only'
    assert all(a not in got.out for a in ('SUB-DEMO','OTHER-DEMO','EV-1','PRIVATE-TEXT'))
    assert p.read_text() == text and not got.err
