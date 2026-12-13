"""Synthetic-only tests for the offline aggregate links report."""
import json

import pytest

import gwt_report as R


def fake_dump():
    return {'people': [
        {'handle': 'fixture-root', 'gramps_id': 'I91001', 'family_list': ['fixture-first'], 'private': True},
        {'handle': 'fixture-reciprocal', 'gramps_id': 'I91002', 'parent_family_list': ['fixture-first'],
         'family_list': ['fixture-second'], 'event_ref_list': [{'ref': 'fixture-event'}]},
        {'handle': 'fixture-one-sided', 'gramps_id': 'I91003'},
        {'handle': 'fixture-outside', 'gramps_id': 'I91004', 'parent_family_list': ['fixture-missing-secret'],
         'event_ref_list': [{'ref': 'fixture-event'}]},
    ], 'families': [
        {'handle': 'fixture-first', 'father_handle': 'fixture-root',
         'child_ref_list': [{'ref': 'fixture-reciprocal'}]},
        {'handle': 'fixture-second', 'father_handle': 'fixture-reciprocal',
         'child_ref_list': [{'ref': 'fixture-one-sided'}, {'ref': 'fixture-unknown'}]},
    ]}


def test_counts_reciprocity_without_disclosing_private_or_dangling_handles(tmp_path, capsys):
    d = fake_dump(); f = tmp_path / 'fixture-private-dump.json'
    for permute in (False, True):
        if permute:
            for rows in d.values():
                rows.reverse()
        f.write_text(json.dumps({'objects': d}))
        assert R.main(['link-diagnostic', str(f), '--root', 'I91001']) == 0
        out, err = capsys.readouterr()
        assert not err and 'fixture' not in out and 'I9100' not in out
        assert json.loads(out) == {'people': 4, 'reciprocal': 2, 'one_sided_only': 1, 'outside': 1,
                                   'problems': {'family_only': 1, 'missing_family': 1, 'missing_person': 1},
                                   'deletion_authorized': False, 'private_report': True}


@pytest.mark.parametrize('fault', ['root', 'duplicate', 'malformed'])
def test_invalid_input_never_prints_handles_or_paths(tmp_path, capsys, fault):
    d = fake_dump()
    if fault == 'root':
        d['people'][1]['gramps_id'] = d['people'][0]['gramps_id']
    elif fault == 'duplicate':
        d['families'].append(dict(d['families'][0]))
    else:
        d['people'][0]['family_list'] = 'fixture-first'
    f = tmp_path / 'fixture-private-dump.json'; f.write_text(json.dumps(d))
    assert R.main(['link-diagnostic', str(f), '--root', 'I91001']) == 2
    assert capsys.readouterr() == ('', 'gwt-report: invalid link-diagnostic input\n')


def test_a_reciprocal_route_wins_over_one_sided_shortcut(tmp_path, capsys):
    d = fake_dump()
    d['people'][0]['family_list'].append('fixture-shortcut')
    d['people'][2]['parent_family_list'] = ['fixture-second']
    d['families'].append({'handle': 'fixture-shortcut', 'father_handle': 'fixture-root',
                          'child_ref_list': [{'ref': 'fixture-one-sided'}]})
    f = tmp_path / 'dump.json'; f.write_text(json.dumps(d))
    assert R.main(['link-diagnostic', str(f), '--root', 'I91001']) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result['reciprocal'], result['one_sided_only'], result['outside']) == (3, 0, 1)
    assert result['problems']['family_only'] == 1


def test_reciprocal_members_stay_connected_despite_one_sided_third_member(tmp_path, capsys):
    d = fake_dump()
    d['people'][0].update(family_list=[], parent_family_list=['fixture-first'])
    d['families'][0]['father_handle'] = 'fixture-outside'
    d['families'][0]['child_ref_list'].append({'ref': 'fixture-root'})
    f = tmp_path / 'dump.json'; f.write_text(json.dumps(d))
    assert R.main(['link-diagnostic', str(f), '--root', 'I91001']) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result['reciprocal'], result['one_sided_only'], result['outside']) == (2, 2, 0)


@pytest.mark.parametrize('opts', [[], ['--ro', 'I91001'], ['--root', 'I91001', 'fixture-extra']])
def test_argument_errors_use_fixed_diagnostic(tmp_path, capsys, opts):
    with pytest.raises(SystemExit) as exc:
        R.main(['link-diagnostic', str(tmp_path / 'fixture-private-dump.json'), *opts])
    assert exc.value.code == 2
    assert capsys.readouterr() == ('', 'gwt-report: invalid link-diagnostic input\n')


@pytest.mark.parametrize('gzip_input', [False, True])
def test_duplicate_json_key_fails_closed(tmp_path, capsys, gzip_input):
    import gzip
    d = fake_dump()
    payload = ('{"objects":' + json.dumps(d) + ',"objects":' + json.dumps(d) + '}').encode('utf-8')
    f = tmp_path / 'fixture-private-dump.json'
    f.write_bytes(gzip.compress(payload) if gzip_input else payload)
    assert R.main(['link-diagnostic', str(f), '--root', 'I91001']) == 2
    assert capsys.readouterr() == ('', 'gwt-report: invalid link-diagnostic input\n')


@pytest.mark.parametrize('failure', ['recursion', 'compressed'])
def test_read_failure_uses_fixed_diagnostic(tmp_path, capsys, monkeypatch, failure):
    import zlib
    error = RecursionError if failure == 'recursion' else zlib.error
    def read(*args, **kwargs):
        raise error('fixture-private-detail')
    monkeypatch.setattr(R, 'read_json', read)
    assert R.main(['link-diagnostic', str(tmp_path / 'fixture-private-dump.json'), '--root', 'I91001']) == 2
    assert capsys.readouterr() == ('', 'gwt-report: invalid link-diagnostic input\n')


def test_missing_member_does_not_disconnect_reciprocal_members(tmp_path, capsys):
    d = fake_dump()
    d['people'][0].update(family_list=[], parent_family_list=['fixture-first'])
    f = d['families'][0]
    f['father_handle'] = 'fixture-missing-parent'
    f['child_ref_list'].extend([{'ref': 'fixture-root'}, {'ref': 'fixture-root'}])
    p = tmp_path / 'dump.json'; p.write_text(json.dumps(d))
    assert R.main(['link-diagnostic', str(p), '--root', 'I91001']) == 0
    result = json.loads(capsys.readouterr().out)
    assert (result['reciprocal'], result['one_sided_only'], result['outside']) == (2, 1, 1)
    assert result['problems']['missing_person'] == 2
    assert result['problems']['family_only'] == 1


@pytest.mark.parametrize('mode', ['script', 'module'])
def test_cli_entrypoints_use_identical_fixed_diagnostic(tmp_path, mode):
    import subprocess
    import sys
    from pathlib import Path
    directory = Path(__file__).resolve().parent
    for args in ([str(tmp_path / 'fixture-dump'), '--root', 'I91001', '--extra'],
                 [str(tmp_path / 'fixture-missing'), '--root', 'I91001']):
        entry = ['-m', 'gwt_report'] if mode == 'module' else ['gwt_report.py']
        result = subprocess.run([sys.executable, *entry, 'link-diagnostic', *args], cwd=directory,
                                text=True, capture_output=True)
        assert (result.returncode, result.stdout, result.stderr) == (2, '', 'gwt-report: invalid link-diagnostic input\n')
