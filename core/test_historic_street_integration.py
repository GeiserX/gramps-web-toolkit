"""Synthetic end-to-end checks against the actual place-hints CLI."""
from copy import deepcopy
from dataclasses import replace
from datetime import date
import json
from pathlib import Path
import subprocess
import sys

from gwt_core.historic_street import Demarcation, StreetObservation, street_parish_clues

CLI = Path(__file__).resolve().parents[1] / 'leads' / 'gwt_leads.py'
OBS = StreetObservation('CASE-DEMO', 'baptism', 'confirmed', 'confirmed',
                        'LOC-DEMO', 'STREET-DEMO', '1840-02-19', 'OBS-A', True,
                        '1840-02-19', ('PREVIOUS-Z', 'PREVIOUS-A'))


def boundary(parish, start='1840-02-01', end='1840-02-29', extent='whole-street'):
    return Demarcation('LOC-DEMO', 'STREET-DEMO', parish, date.fromisoformat(start),
                       date.fromisoformat(end), extent, f'MAP-{parish}')


def cli(tmp_path, *results):
    manifest = deepcopy(results[0]['l_input'])
    assert all(result['l_input']['target'] == manifest['target'] for result in results)
    for result in results[1:]:
        manifest['signals'].extend(result['l_input']['signals'])
    path = tmp_path / 'manifest.json'
    data = json.dumps(manifest, ensure_ascii=False).encode()
    path.write_bytes(data)
    proc = subprocess.run([sys.executable, str(CLI), 'place-hints', str(path)],
                          capture_output=True, check=True, timeout=10)
    assert not proc.stderr and path.read_bytes() == data
    output = json.loads(proc.stdout)
    assert output['prior_places'] == ['PREVIOUS-Z', 'PREVIOUS-A']
    assert output['place_ids'][:2] == ['PREVIOUS-Z', 'PREVIOUS-A']
    return output


def routes(output):
    return {row['place_id']: row['status'] for row in output['routes']}


def test_multi_parish_temporal_conflict_vetoes_singleton(tmp_path):
    a = street_parish_clues(OBS, [boundary('A')])
    b = street_parish_clues(replace(OBS, evidence_id='OBS-BC'), [boundary('B'), boundary('C')])
    assert b['status'] == 'alternative'
    assert b['l_input']['signals'][0]['time_fit'] == 'verified'
    output = cli(tmp_path, a, b)
    assert routes(output) == {'A': 'alternative', 'B': 'alternative', 'C': 'alternative'}
    assert output['place_ids'] == ['PREVIOUS-Z', 'PREVIOUS-A', 'A', 'B', 'C']
    assert {r['place_id']: r['evidence_ids'] for r in b['candidates']} == {
        'B': ['OBS-BC', 'MAP-B'], 'C': ['OBS-BC', 'MAP-C']}
    assert all(x['observed_on'] == '1840-02-19' for r in output['routes'] for x in r['observations'])
    assert all('MAP-' not in x['evidence_id'] for r in output['routes'] for x in r['observations'])
    assert routes(cli(tmp_path, b, a)) == routes(output)


def test_single_partial_adds_an_alternative_but_cannot_veto(tmp_path):
    a = street_parish_clues(OBS, [boundary('A')])
    b = street_parish_clues(replace(OBS, evidence_id='OBS-PART'),
                            [boundary('B', extent='part-of-street')])
    assert b['l_input']['signals'][0]['time_fit'] == 'unverified'
    assert routes(cli(tmp_path, a, b)) == {'A': 'may-prioritise', 'B': 'alternative'}


def test_incomplete_boundary_or_back_projection_cannot_veto(tmp_path):
    m = replace(OBS, observed_on='1840-02', search_on='1840-02')
    a = street_parish_clues(m, [boundary('A')])
    incomplete = street_parish_clues(replace(m, evidence_id='OBS-GAP'),
                                     [boundary('B', end='1840-02-14'), boundary('C', start='1840-02-16')])
    later = street_parish_clues(replace(m, observed_on='1840-03-18', evidence_id='OBS-LATER'),
                                [boundary('D', '1840-03-01', '1840-03-31')])
    o = cli(tmp_path, a, incomplete, later)
    assert routes(o) == {'A': 'may-prioritise', 'B': 'alternative', 'C': 'alternative', 'D': 'alternative'}
    assert {r['place_id']: r['observations'][0]['observed_on'] for r in o['routes']} == {
        'A': '1840-02', 'B': '1840-02', 'C': '1840-02', 'D': '1840-03-18'}


def test_unlinked_confirmed_boundary_adds_no_route(tmp_path):
    b = street_parish_clues(replace(OBS, linked_to_target=False), [boundary('B'), boundary('C')])
    o = cli(tmp_path, b)
    assert not o['routes']
    assert o['place_ids'] == ['PREVIOUS-Z', 'PREVIOUS-A']
    assert o['held'] == [{'evidence_id': 'OBS-A', 'reason': 'not-linked-to-target'}]
