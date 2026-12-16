"""Offline contract for the missing-acts JSON consumed by request planning."""
import json
import subprocess
import sys
from pathlib import Path

from test_missing_acts import tree


REPO = Path(__file__).resolve().parents[1]
AS_OF = '2026-12-13'


def cli(cwd, command, *args):
    run = subprocess.run([sys.executable, '-B', str(REPO / command), *map(str, args)],
                         cwd=cwd, capture_output=True, timeout=15)
    assert run.returncode == 0, run.stderr.decode('utf-8', errors='replace')
    return run.stdout


def report_and_plan(tmp_path, name, fixture, sent):
    dump = tmp_path / f'{name}.dump.json'
    gaps = tmp_path / f'{name}.gaps.json'
    snapshot = json.dumps({key: list(rows.values()) for key, rows in fixture.T.items()}).encode()
    dump.write_bytes(snapshot)
    report = cli(tmp_path, 'report/gwt-report', 'missing-acts', dump, '--root', 'R')
    gaps.write_bytes(report)
    result = cli(tmp_path, 'ledger/gwt-request-plan', gaps, '--sent', sent, '--as-of', AS_OF)
    assert dump.read_bytes() == snapshot
    assert gaps.read_bytes() == report
    return report, result


def sent_history(tmp_path):
    sent = tmp_path / 'sent.json'
    sent.write_text(json.dumps([{'to': 'archive@example.org', 'id': '<fixture@example.org>',
                                 'date': AS_OF, 'topic': 'acta/birth:F'}]), encoding='utf-8')
    return sent


def test_missing_acts_json_drives_the_real_request_plan(tmp_path):
    sent = sent_history(tmp_path)
    before = sent.read_bytes()
    fixture = tree(f_events=('father-death-uncited',))
    fixture.ev('father-death-uncited', 'Death', 1930)
    gaps, plan = report_and_plan(tmp_path, 'base', fixture, sent)
    assert json.loads(gaps)['schema_version'] == 1
    data = json.loads(plan)
    assert (data['schema_version'], data['as_of'], data['scope']) == (
        1, AS_OF, 'local review only; nothing sent')
    expected = {
        'birth:F': 'already-requested',
        'death:F': 'unverified-route',
        'birth:M': 'unverified-route',
        'birth:H': 'unverified-route',
        'death:G': 'unverified-route',
        'marriage:G+H': 'unverified-route',
    }
    assert len(data['requests']) == len(expected)
    by_key = {row['key']: row for row in data['requests']}
    assert len(by_key) == len(data['requests'])
    assert {key: row['status'] for key, row in by_key.items()} == expected
    assert by_key['death:F']['sent'] == []
    assert by_key['birth:F']['sent'] == [
        {'id': '<fixture@example.org>', 'date': AS_OF}]
    assert sent.read_bytes() == before


def test_private_cited_birth_changes_neither_default_output(tmp_path):
    sent = sent_history(tmp_path)
    absent = tree(f_events=('fd',))
    del absent.T['events']['fb']
    base = report_and_plan(tmp_path, 'base', absent, sent)
    changed = tree()
    changed.T['events']['fb']['private'] = True
    assert report_and_plan(tmp_path, 'private', changed, sent) == base

    # Positive control: the same act matters when visible; this is not a test of a no-op fixture.
    changed.T['events']['fb']['private'] = False
    gaps, plan = report_and_plan(tmp_path, 'visible', changed, sent)
    assert not any(row['person'] == 'F' for row in json.loads(gaps)['people'])
    assert 'birth:F' not in {row['key'] for row in json.loads(plan)['requests']}
