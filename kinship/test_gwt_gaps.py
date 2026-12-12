import gzip
import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).with_name('gwt_gaps.py')


def fixture(token):
    """Identical pedigree, independent labels and arbitrary private fields."""
    return {'objects': {
        'people': [dict(handle=token + str(n), gramps_id=f'{token}-id-{n}',
                        primary_name=token, private=(token == 'MASKED'),
                        note_list=[token], citation_list=[token] if token == 'MASKED' else [],
                        event_ref_list=[{'ref': token}]) for n in range(1, 4)],
        'families': [dict(handle=token + 'family', father_handle=token + '2', mother_handle=token + '3')],
        'events': [dict(handle=token, type='Birth', date={'dateval': [1, 1, 2000 if token == 'MASKED' else 1780]})],
    }}


def by_position(token):
    data = fixture(token)
    data['objects']['people'][0]['parent_family_list'] = [token + 'family']
    return data


def cli(path, *args):
    return subprocess.run([sys.executable, str(SCRIPT), str(path), *args], capture_output=True, text=True)


def test_structure_only_even_when_private_fields_and_all_ids_change(tmp_path):
    outputs = []
    for token, compress in [('MASKED', True), ('RELABELED', False)]:
        path = tmp_path / (token + '.json')
        raw = json.dumps(by_position(token)).encode()
        path.write_bytes(gzip.compress(raw) if compress else raw)
        result = cli(path, f'{token}-id-1')
        assert (result.returncode, result.stderr) == (0, '')
        assert token not in result.stdout
        outputs.append(result.stdout)
    assert outputs[0] == outputs[1]
    assert [json.loads(row) for row in outputs[0].splitlines()] == [
        dict(gen=0, teoricos=1, identificados=1, pct=100.0, extremos=0),
        dict(gen=1, teoricos=2, identificados=2, pct=100.0, extremos=2),
    ]


@pytest.mark.parametrize('case', ['missing', 'duplicate', 'argument', 'malformed', 'gzip', 'no-file'])
def test_diagnostics_never_echo_supplied_data(tmp_path, case):
    token = 'MASKED'
    path = tmp_path / token
    d = by_position(token)
    args = [f'{token}-id-1']
    if case == 'missing':
        args = [f'{token}-absent']
    elif case == 'duplicate':
        d['objects']['people'][1]['gramps_id'] = args[0]
    elif case == 'argument':
        args += ['--max-gen', token]
    elif case == 'malformed':
        d['objects']['people'][0].pop('handle')
    if case != 'no-file':
        path.write_bytes(b'\x1f\x8bMASKED' if case == 'gzip' else json.dumps(d).encode())
    result = cli(path, *args)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr.startswith('gwt-gaps: ')
    assert token not in result.stderr and 'Traceback' not in result.stderr


def test_collapse_counts_per_path_and_cycles_end(tmp_path):
    data = by_position('MASKED')
    people = data['objects']['people']
    people[1]['parent_family_list'] = people[2]['parent_family_list'] = ['loop-back']
    people.append(dict(handle='repeat', gramps_id='repeat', private=True))
    data['objects']['families'].append(dict(handle='loop-back', father_handle='repeat', mother_handle='MASKED1'))
    path = tmp_path / 'tree'
    path.write_text(json.dumps(data))
    result = cli(path, 'MASKED-id-1')
    assert result.returncode == 0
    rows = [json.loads(row) for row in result.stdout.splitlines()]
    assert [(r['identificados'], r['extremos']) for r in rows] == [(1, 0), (2, 0), (2, 2)]


@pytest.mark.parametrize('limit,code,gens', [(0, 0, [0]), (16, 0, [0, 1]), (17, 2, []), (-1, 2, [])])
def test_generation_limit_boundaries(tmp_path, limit, code, gens):
    path = tmp_path / 'tree'
    path.write_text(json.dumps(by_position('MASKED')))
    result = cli(path, 'MASKED-id-1', '--max-gen', str(limit))
    assert result.returncode == code
    assert [json.loads(row)['gen'] for row in result.stdout.splitlines()] == gens
    assert 'MASKED' not in result.stderr


def test_root_without_loaded_parents(tmp_path):
    path = tmp_path / 'tree'
    path.write_text(json.dumps(fixture('MASKED')))
    result = cli(path, 'MASKED-id-1')
    assert (result.returncode, result.stderr) == (0, '')
    assert json.loads(result.stdout) == dict(gen=0, teoricos=1, identificados=1, pct=100.0, extremos=1)


@pytest.mark.parametrize('raw', [b'not-json MASKED', b'[]', b'{"objects":{"people":{},"families":[]}}'])
def test_invalid_dump_shape_with_no_echo(tmp_path, raw):
    path = tmp_path / 'MASKED'
    path.write_bytes(raw)
    result = cli(path, 'MASKED-id-1')
    assert (result.returncode, result.stdout, result.stderr) == (
        2, '', 'gwt-gaps: could not read a valid tree dump\n')
