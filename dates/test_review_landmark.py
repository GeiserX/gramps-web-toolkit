"""Invented written dates for checking one saved landmark without editing it."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_dates as D


def manifest(*, date='1812-07-30', literal='30 7bre 1812', stored=None, read=None):
    frame = dict(book='DEMO-B', edition='DEMO-E', section='DEMO-S', image=42, anchor='A-3', role='entry')
    return dict(schema_version=1, recorded=frame | dict(date=date) | (stored or {}),
                reading=frame | dict(literal=literal, calendar='gregorian', whole_date_checked=True) | (read or {}))


def test_same_act_old_month_mismatch_requests_review_not_correction():
    m = manifest()
    before = json.dumps(m)
    report = D.review_landmark(m)
    assert report == {'schema_version': 1, 'image': 42, 'status': 'review-date',
                      'recorded': '1812-07-30', 'read_month': '1812-09', 'scope': 'advice only; no date changed'}
    assert json.dumps(m) == before


@pytest.mark.parametrize('literal,date,role,status', [
    ('30 7bre 1812', '1812-09-30', 'entry', 'compatible'),
    ('1er de Xbre de 1812', '1812-10-01', 'entry', 'review-date'),
    ('7bre 1812', '1812-07', 'header', 'review-date'),
    ('7bre 1812', '1812-07-01', 'header', 'insufficient'),
    ('30 7bre 1812', '1812-07', 'entry', 'insufficient'),
    ('30 7bre 1812', '1812', 'entry', 'insufficient'),
    ('30 7bre 1812', '1813-07-30', 'entry', 'insufficient'),
    ('29 7bre 1812', '1812-07-30', 'entry', 'insufficient'),
    ('29 7bre 1812', '1812-09-30', 'entry', 'insufficient'),
    ('30 septembre 1812', '1812-07-30', 'entry', 'insufficient'),
    ('31 7bre 1812', '1812-07-31', 'entry', 'insufficient'),
    ('[30 7bre 1812]', '1812-07-30', 'entry', 'insufficient'),
    ('hacia 30 7bre 1812', '1812-07-30', 'entry', 'insufficient'),
    ('30 7bre 1812 o 1 8bre 1812', '1812-07-30', 'entry', 'insufficient'),
    ('30 7bre 1812; nacimiento 15 5bre 1812', '1812-07-30', 'entry', 'insufficient'),
])
def test_precision_and_full_literal_are_preserved(literal, date, role, status):
    got = D.review_landmark(manifest(date=date, literal=literal, stored={'role': role}, read={'role': role}))
    assert got['status'] == status
    if status == 'insufficient':
        assert 'read_month' not in got


@pytest.mark.parametrize('read', [dict(image=43), dict(edition='DEMO-F'), dict(book='DEMO-A'),
    dict(section='DEMO-T'), dict(role='header'), dict(anchor='A-4'), dict(calendar='unknown'),
    dict(whole_date_checked=False)])
def test_other_anchor_or_unverified_literal_does_not_make_a_comparison(read):
    assert D.review_landmark(manifest(read=read))['status'] == 'insufficient'


def test_cli_file_is_read_only_no_literal_or_unrelated_fields(tmp_path, capsys):
    path = tmp_path/'hitos.json'
    m = manifest() | {'notes': 'PRIVATE-CONTROL-TEXT'}
    raw = json.dumps(m)
    path.write_text(raw)
    assert D.main(['review-landmark', str(path)]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)['status'] == 'review-date' and 'PRIVATE-CONTROL-TEXT' not in got.out
    assert '30 7bre' not in got.out and not got.err and path.read_text() == raw


@pytest.mark.parametrize('bad', ['{"schema_version":1,"schema_version":1}', {'schema_version': True},
                             {'reading': None}, {'recorded': manifest()['recorded'] | {'image': True}},
                             {'reading': manifest()['reading'] | {'whole_date_checked': 'yes'}}])
def test_bad_inputs_fail_without_json(tmp_path, capsys, bad):
    path = tmp_path/'hitos.json'
    path.write_text(bad if isinstance(bad,str) else json.dumps(manifest() | bad))
    assert D.main(['review-landmark', str(path)]) == 2
    assert not capsys.readouterr().out


def test_duplicate_key_cannot_select_the_second_of_two_valid_records(tmp_path, capsys):
    path = tmp_path/'duplicate.json'
    path.write_text('{"schema_version":1,' + json.dumps(manifest())[1:])
    assert D.main(['review-landmark', str(path)]) == 2
    got = capsys.readouterr()
    assert not got.out and 'duplicate landmark JSON key' in got.err
