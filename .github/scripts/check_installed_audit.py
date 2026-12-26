"""Offline functional audit checks supplementing the wheel's help-only sweep."""
from pathlib import Path
import json
import re
import subprocess
import sys
import tempfile


def rule_coverage(registered, plants):
    observed = {row[1] for row in plants}
    return {'registered': len(registered), 'fixture_rules': len(registered & observed),
            'outside_registry': sorted(observed - registered), 'missing': sorted(registered - observed)}


def inventory(scripts, aliases, sources, controls):
    tested = {'gwt-check': ('check-selftest',), 'gwt-ledger': ('ledger-partial-is-not-negative',
              'ledger-fixture-mark', 'ledger-fixture-readback'),
              'gwt-mailcheck': ('mailcheck-same-reference-changed-subject',),
              'gwt-film': ('film-alias-locate', 'film-console-locate')}
    outcomes = {row['check']: row['outcome'] for row in controls}
    return {'console_entry_points': [dict(entry=name, packaging_probe='version' if name == 'gwt' else 'help',
                functional=[dict(mode=mode, outcome=outcomes[mode]) for mode in tested.get(name, ())],
                reason='only listed modes are tested here' if name in tested else 'no enumerated wheel functional case')
                for name in sorted(scripts)],
            'dispatcher_aliases': [dict(alias=name, probe='help', entry='gwt-' + name) for name in sorted(aliases)],
            'read_sources': [dict(mode=name, probe='help', behavior='not exercised here') for name in sorted(sources)]}


def selftest_passed(stdout, expected_plants):
    """Require one exact, final summary matching this installed fixture registry."""
    lines = [line for line in stdout.splitlines() if line.strip()]
    summaries = [line for line in lines if line.startswith(('OK:', 'FAIL:'))]
    if len(summaries) != 1 or not lines or summaries[0] != lines[-1]:
        return False
    if any(line.startswith(('FAIL ', 'FAIL:')) for line in lines):
        return False
    match = re.fullmatch(r'OK: (0|[1-9][0-9]*) planted errors, 0 problem\(s\)', summaries[0])
    return bool(match and match[1] == str(expected_plants))


def exercise(bin_dir, registered, plants):
    coverage = rule_coverage(set(registered), plants)
    checks = []

    def test(name, argv, wanted, accepts):
        try:
            result = subprocess.run([str(bin_dir / argv[0]), *argv[1:]], check=False, text=True,
                                    capture_output=True, timeout=45)
            passed = result.returncode == wanted and accepts(result.stdout)
            reason = 'expected result' if passed else f'unexpected exit or output (exit={result.returncode})'
        except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as exc:
            passed = False
            reason = type(exc).__name__
        checks.append({'check': name, 'outcome': 'pass' if passed else 'fail', 'reason': reason})

    test('check-selftest', ['gwt', 'check', 'selftest'], 0, lambda out: selftest_passed(out, len(plants)))
    test('ledger-partial-is-not-negative', ['gwt', 'ledger', 'assess', '--method', 'catalog', '--outcome', 'none',
         '--access', 'open', '--coverage', 'partial', '--scope', 'invented-source-unit', '--ref', 'invented-local-ref'],
         0, lambda out: json.loads(out)['result'] == 'partial' and json.loads(out)['kinship_proven'] is False)
    with tempfile.TemporaryDirectory() as private:
        ledger = Path(private) / 'fixture.tsv'
        lane_dir = Path(private) / 'fixture-lanes'
        lane_dir.mkdir()
        ark = 'invented-test-ark'
        ledger_args = ['gwt', 'ledger', '--ledger', str(ledger), '--ledger-dir', str(lane_dir)]
        test('ledger-fixture-mark', ledger_args + ['mark', '--ark', ark, '--image-from', '2', '--image-to', '3',
             '--reader', 'fixture-reader', '--date', '2026-01-01', '--result', 'negative', '--ref', 'fixture-ref'],
             0, lambda out: len(list(lane_dir.glob('*.tsv'))) == 1 and not ledger.exists())
        test('ledger-fixture-readback', ledger_args + ['query', '--ark', ark, '--total', '4'], 0,
             lambda out: json.loads(out)['covered'] == [[2, 3]] and json.loads(out)['unread'] == [[1, 1], [4, 4]])
        film = Path(private) / 'films.tsv'
        fixture = 'film\timage\tfolio\tside\tnote\tseen\nfixture-film\t42\t7\tv\t\t2026-01-01\n'
        film.write_text(fixture, encoding='utf-8')
        locate = ['--log', str(film), 'locate', '--film', 'fixture-film', '--folio', '7', '--side', 'v']
        def located(out):
            return out.splitlines()[-1:] == ['open image 42'] and film.read_text(encoding='utf-8') == fixture
        test('film-alias-locate', ['gwt', 'film', *locate], 0, located)
        test('film-console-locate', ['gwt-film', *locate], 0, located)
        sent = Path(private) / 'sent.json'
        sent.write_text(json.dumps([dict(to='archive@example.invalid', subject='original subject', id='m-fixture',
                                         date='2026-01-01', ref='invented-book-89-folio-3-entry-1')]), encoding='utf-8')
        test('mailcheck-same-reference-changed-subject', ['gwt-mailcheck', 'check', '--to', 'archive@example.invalid',
             '--subject', 'changed subject', '--ref', 'invented-book-89-folio-3-entry-1', '--sent', str(sent)],
             1, lambda out: out.startswith('ref\tm-fixture\t'))
    return {'rule_fixtures': coverage, 'functional_checks': checks,
            'other_lifecycle': {'entry_points': 'help/import smoke counted by check_wheel.sh, not by this script',
                                'live_tree': 'skipped by design: offline CI',
                                'real_writes_and_mail': 'skipped by design: effect test writes only a temporary invented TSV'}}


def main(argv):
    if len(argv) != 3:
        return 2
    import tomllib
    from gwt_check.checks import CHECKS
    from gwt_check.selftest import PLANTS
    from gwt_core.cli import TOOLS, console_aliases
    from gwt_read import sources
    with Path(argv[2]).open('rb') as project:
        scripts = tomllib.load(project)['project']['scripts']
    result = exercise(Path(argv[1]), CHECKS, PLANTS)
    result['entry_inventory'] = inventory(scripts, TOOLS.keys() | console_aliases().keys(), sources(), result['functional_checks'])
    print(json.dumps(result, sort_keys=True))
    return int(bool(result['rule_fixtures']['missing']) or any(row['outcome'] != 'pass'
               for row in result['functional_checks']))


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))
