"""Offline runner partition checks with disposable, invented packages."""
from types import SimpleNamespace

import pytest

from test_mutant_control import runner


@pytest.fixture
def partitions(tmp_path, monkeypatch):
    controls = []
    monkeypatch.setattr(runner, 'ROOT', tmp_path)
    monkeypatch.setattr(runner, '_control', lambda name: controls.append(name) or SimpleNamespace(returncode=0))
    monkeypatch.setattr(runner, '_run_limited', lambda *args: SimpleNamespace(returncode=1))
    monkeypatch.setattr(runner, 'scan', lambda: (['a', 'b', 'c'], []))
    for name, count in [('a', 2), ('b', 2), ('c', 5)]:
        p = tmp_path / name
        p.mkdir()
        (p / 'v.py').write_text(''.join(f'V{i} = 1\n' for i in range(count)))
        (p / 'mutants.txt').write_text(''.join(f'v.py | V{i} = 1 | V{i} = 2 | change\n' for i in range(count)))
    return controls


def killed(text):
    return [line.split()[1] for line in text.splitlines() if line.startswith('killed ')]


def test_shards_partition_filtered_rows_without_overlap(tmp_path, partitions, capsys):
    changed = tmp_path / 'changed.txt'
    changed.write_text('b/v.py\nc/mutants.txt\n')
    args = ['--mutants', '--changed-files', str(changed)]
    assert runner.main(args) == 0
    expected = killed(capsys.readouterr().out)
    assert len(expected) == 7
    for i in range(1, 4):
        assert runner.main([*args, '--shard', f'{i}/3']) == 0
        assert killed(capsys.readouterr().out) == expected[i - 1::3]


def test_empty_shard_still_validates_all_selected_rows(tmp_path, partitions, capsys):
    args = ['--mutants', '--only', 'a', '--shard', '3/3']
    assert runner.main(args) == 0
    assert not killed(capsys.readouterr().out) and not partitions
    (tmp_path / 'a' / 'mutants.txt').write_text('v.py | missing string | replacement | invalid\n')
    assert runner.main(args) == 1
    assert 'no mutant was run' in capsys.readouterr().out and not partitions


@pytest.mark.parametrize('args', [['--mutants', '--shard', x] for x in ('0/4', '5/4', '1', 'x/4', '1/0')] +
                         [['--shard', '1/4'], ['--rows', '--shard', '1/4'],
                          ['--mutants', '--shard', '1/4', '--budget', '0']])
def test_invalid_mutation_partition_is_rejected_before_scan(monkeypatch, args):
    def scan_not_allowed():
        raise AssertionError('invalid CLI flags must stop before scanning')
    monkeypatch.setattr(runner, 'scan', scan_not_allowed)
    with pytest.raises(SystemExit) as err:
        runner.main(args)
    assert err.value.code == 2
