"""Scale checks must not treat a child killed by a signal as a successful run."""

import os
import signal
import subprocess
import sys

import pytest

from gwt_check import scale


@pytest.mark.parametrize(('child_exit', 'expected'), [(0, 0), (1, 0), (2, 1), (-15, 1), (-9, 1)])
def test_scale_accepts_only_success_or_findings(monkeypatch, child_exit, expected):
    monkeypatch.setattr(scale, 'COMMANDS', (['check'],))
    monkeypatch.setattr(scale.subprocess, 'run', lambda *args, **kwargs: None)
    monkeypatch.setattr(scale, 'run', lambda *args: ('check', 0.0, 0, child_exit))

    assert scale.main(['--people', '2']) == expected


@pytest.mark.skipif(os.name != 'posix', reason='negative signal return codes are POSIX-specific')
def test_scale_fails_when_a_real_child_is_terminated(monkeypatch, capsys):
    real_run = subprocess.run
    observed = []

    def run_with_terminated_check(argv, **kwargs):
        if len(argv) > 1 and argv[1] == '-c':
            # Terminate only this newly spawned local test child, never another process.
            result = real_run([sys.executable, '-c',
                               'import os,signal; os.kill(os.getpid(), signal.SIGTERM)'], **kwargs)
            observed.append(result.returncode)
            return result
        return real_run(argv, **kwargs)

    monkeypatch.setattr(scale, 'COMMANDS', (['check'],))
    monkeypatch.setattr(scale.subprocess, 'run', run_with_terminated_check)

    assert scale.main(['--people', '2']) == 1
    assert observed == [-signal.SIGTERM]
    assert '-15' in capsys.readouterr().out


def test_scale_reports_remaining_commands_after_a_terminated_child(monkeypatch):
    calls = []

    def run_command(cmd, tree):
        calls.append((cmd[0], tree))
        rc = -signal.SIGTERM if len(calls) == 1 else 0
        return cmd[0], 0.0, 0, rc

    monkeypatch.setattr(scale, 'COMMANDS', (['check'], ['repos']))
    monkeypatch.setattr(scale.subprocess, 'run', lambda *args, **kwargs: None)
    monkeypatch.setattr(scale, 'run', run_command)

    assert scale.main(['--people', '2', '--real', 'invented-dump.json']) == 1
    assert [command for command, _ in calls] == ['check', 'check', 'repos', 'repos']
    assert calls[1][1] == calls[3][1] == 'invented-dump.json'


def test_scale_never_prints_child_diagnostics_or_tree_contents(monkeypatch, capsys):
    def fake_command(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 2, "invented private record", "private error path")

    monkeypatch.setattr(scale.subprocess, "run", fake_command)
    assert scale.main(["--people", "2", "--real", "private.dump"]) == 1
    captured = capsys.readouterr()
    assert "private" not in captured.out + captured.err


def test_a_child_that_raises_is_a_failure_not_findings(tmp_path, monkeypatch, capsys):
    bad = tmp_path / 'bad.json'
    bad.write_text('{"people": [{}]}')
    assert scale.run(['check', '--limit', '0'], str(bad))[-1] == 2

    # Malformed input is handled. Exercise the wrapper with a genuinely crashing child module.
    (tmp_path / 'gwt_check.py').write_text('raise RuntimeError("simulated child failure")')
    real_run = subprocess.run

    def crashing_child(argv, **kwargs):
        if argv[1] == '-c':
            kwargs['cwd'] = tmp_path
        return real_run(argv, **kwargs)

    monkeypatch.setattr(scale.subprocess, 'run', crashing_child)
    name, _, _, rc = scale.run(['check', '--limit', '0'], str(bad))
    assert rc == scale.CRASHED and rc not in (0, 1)
    monkeypatch.setattr(scale, 'COMMANDS', (['check', '--limit', '0'],))
    assert scale.main(['--people', '2', '--real', str(bad)]) == 1
    assert 'Traceback' not in capsys.readouterr().out
