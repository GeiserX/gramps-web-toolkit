"""Invented access rows and anonymous demands; no web/account access."""
import csv
import datetime
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_fsrestrict as F


AS_OF = datetime.date(2026, 12, 17)


def row(**changes):
    return dict({key: '' for key in F.COLUMNS}, **{
        **dict(pueblo='Villazul', parroquia='P-DEMO', tipo_libro='Bautismos', anos='1800-1850',
               pelicula='900008', dgs='000000042', acceso='restringido', comprobado_fecha='2025-01-09'), **changes})


def demand(**changes):
    return dict(schema_version=1, demands=[{
        **dict(dgs='000000042', film='900008', parish='P-DEMO', kind='Bautismos', from_year=1810,
               to_year=1815, pending=True, scope_verified=True), **changes}])


def result(rows, data=None, days=180):
    return F.recheck_candidates(rows, demand() if data is None else data, AS_OF, days)


def test_old_record_is_cue_to_recheck_not_a_new_access_state():
    got = result([row()])
    assert got['candidates'] == [dict(dgs='000000042', film='900008', parish='P-DEMO', kind='Bautismos',
                                      checked_on='2025-01-09', recorded_status='restricted')]
    assert got['scope'] == 'recorded access only; no live access verified'


@pytest.mark.parametrize('change', [dict(comprobado_fecha='2026-11-30'), dict(comprobado_fecha=''),
    dict(comprobado_fecha='2026-02-30'), dict(comprobado_fecha='2027-02-01'), dict(acceso='abierto'), dict(acceso='?'), dict(acceso=''),
    dict(tipo_libro='Bautismos (otro libro)'), dict(parroquia='P-OTHER'), dict(dgs='000000043'),
    dict(pelicula='900009'), dict(anos='1800-1811'), dict(anos='1800-1850 (con lagunas)'),
    dict(anos='1800-1810 y 1812-1850')])
def test_insufficient_or_fresh_record_keeps_the_demand_out_of_candidates(change):
    assert result([row(**change)])['candidates'] == []


def test_recent_access_wins_and_conflicts_are_not_resolved_from_row_order():
    assert result([row(comprobado_fecha='2026-11-30'), row()])['candidates'] == []
    assert result([row(), row(acceso='abierto')])['candidates'] == []
    assert result([row(), row(comprobado_fecha='')])['candidates'] == []
    assert result([row(), row(anos='1810-1820')])['candidates'] == []
    assert result([row(), row(tipo_restriccion='only centre')])['candidates'] == []


def test_distinct_demands_for_same_book_are_deduplicated_and_unverified_status_is_preserved():
    data = demand()
    data['demands'] += demand(from_year=1822, to_year=1823)['demands']
    assert len(result([row()], data)['candidates']) == 1
    assert result([row(acceso='sin comprobar')])['candidates'][0]['recorded_status'] == 'unknown'
    assert result([row()], demand(pending=False))['candidates'] == []
    assert result([row()], demand(scope_verified=False))['candidates'] == []


def test_threshold_is_strict_and_adjacent_year_spans_are_not_assumed_to_be_one_edition():
    cutoff = AS_OF - datetime.timedelta(days=180)
    assert result([row(comprobado_fecha=cutoff.isoformat())])['candidates'] == []
    assert result([row(comprobado_fecha=(cutoff-datetime.timedelta(days=1)).isoformat())])['candidates']
    assert result([row(anos='1800-1812 y 1813-1850')])['candidates'] == []


@pytest.mark.parametrize('changes', [dict(from_year=True), dict(dgs=42), dict(to_year=1799), dict(pending='yes')])
def test_bad_demand_never_gives_cue(changes):
    with pytest.raises(ValueError):
        result([row()], demand(**changes))


def test_subcommand_uses_only_inputs_preserving_csv_and_opaque_output(tmp_path, capsys):
    register, pending = tmp_path/'register.csv', tmp_path/'pending.json'
    with register.open('w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=F.COLUMNS)
        writer.writeheader()
        writer.writerow(row(ubicacion_fisica='LOCAL-NOTE-MUST-NOT-BE-RETURNED'))
    pending.write_text(json.dumps(demand(local_note='LOCAL-NOTE-MUST-NOT-BE-RETURNED')))
    before = [p.read_bytes() for p in (register, pending)]
    args = ['recheck', '--registro', str(register), '--pending', str(pending), '--as-of', '2026-12-17', '--older-than-days', '180']
    assert F.main(args) == 0
    got = capsys.readouterr()
    assert not got.err and 'LOCAL-NOTE-MUST-NOT-BE-RETURNED' not in got.out
    assert json.loads(got.out)['candidates'][0]['dgs'] == '000000042'
    assert before == [p.read_bytes() for p in (register, pending)]


@pytest.mark.parametrize('malformed', ['duplicate-keys', 'future-reference', 'missing-register'])
def test_invalid_recheck_input_emits_no_json(tmp_path, capsys, malformed):
    register, pending = tmp_path/'register.csv', tmp_path/'pending.json'
    if malformed != 'missing-register':
        with register.open('w', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=F.COLUMNS)
            writer.writeheader()
            writer.writerow(row())
    pending.write_text('{"schema_version":1,"schema_version":1,"demands":[]}' if malformed == 'duplicate-keys'
                       else json.dumps(demand()))
    day = '2026-02-30' if malformed == 'future-reference' else '2026-12-17'
    assert F.main(['--registro', str(register), 'recheck', '--pending', str(pending), '--as-of', day,
                   '--older-than-days', '180']) == 2
    got = capsys.readouterr()
    assert not got.out and 'gwt-fsrestrict recheck:' in got.err


def test_future_dated_log_entry_is_never_resolved_as_a_check():
    assert F._matching_check([row(comprobado_fecha='2027-02-01')], 1810, 1815, AS_OF) is None
