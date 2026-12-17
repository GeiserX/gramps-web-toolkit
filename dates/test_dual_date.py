"""Two date literals on the same invented record, not a choice of date."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_dates as D


def pair():
    return dict(schema_version=1, same_act_verified=True,
                republican=dict(role='marriage', literal='14 germinal an XIII', exact=True),
                gregorian=dict(role='marriage', literal='4 avril 1805', exact=True))


def test_two_exact_same_fact_dates_checked_without_electing_one():
    m = pair()
    assert D.dual_date(m) == dict(schema_version=1, status='agree', republican_as_gregorian='1805-04-04',
        gregorian_date='1805-04-04', scope='comparison only; neither date chosen or changed')
    m['gregorian']['literal'] = '1805-04-05'
    assert D.dual_date(m)['status'] == 'review-disagreement'


@pytest.mark.parametrize('kind', ['role','act','exact','uncertain','two-dates','partial','bad-days','bad-year','bad-iso','republic-ended'])
def test_does_not_compare_incomplete_or_mixed_fact_dates(kind):
    m = pair()
    if kind == 'role': m['gregorian']['role'] = 'birth'
    if kind == 'act': m['same_act_verified'] = False
    if kind == 'exact': m['republican']['exact'] = False
    if kind == 'uncertain': m['republican']['literal'] = 'vers 14 germinal an XIII'
    if kind == 'two-dates': m['gregorian']['literal'] = '4 avril 1805 ou 5 avril 1805'
    if kind == 'partial': m['gregorian']['literal'] = 'avril 1805'
    if kind == 'bad-days': m['gregorian']['literal'] = '31 avril 1805'
    if kind == 'bad-year': m['republican']['literal'] = '14 germinal an XV'
    if kind == 'bad-iso': m['gregorian']['literal'] = '1805-04-00'
    if kind == 'republic-ended': m['republican']['literal'] = '11 nivose an XIV'
    got = D.dual_date(m)
    assert got['status'] == 'insufficient' and 'gregorian_date' not in got


@pytest.mark.parametrize('bad', [dict(schema_version=True), dict(same_act_verified='yes'),
                                dict(republican={'role':'marriage','literal':4,'exact':True})])
def test_bad_shape_is_invalid(bad):
    with pytest.raises(ValueError): D.dual_date(pair() | bad)


def test_cli_does_not_echo_text_and_ignores_extra_fields(tmp_path, capsys):
    p = tmp_path/'dates.json'
    text = json.dumps(pair() | dict(note='NEVER-RETURN-THIS'))
    p.write_text(text)
    assert D.main(['dual-date',str(p)]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)['status'] == 'agree'
    assert 'NEVER-RETURN-THIS' not in got.out and 'germinal' not in got.out and p.read_text() == text
