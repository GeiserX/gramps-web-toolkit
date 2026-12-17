"""Invented old/new year numbering, not a general historical calendar rule."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_dates as D


def manifest():
    return dict(schema_version=1, reading=dict(book='DEMO-B', edition='DEMO-E', calendar='julian', literal_year='1731/32',
                month=2, day=18, exact=True), convention=dict(book='DEMO-B', edition='DEMO-E', calendar='julian',
                new_year='march-25', effective_from='1700-01-01', effective_to='1749-12-31', evidence_verified=True))


def test_preserves_both_written_years_and_calendar_and_only_interprets_numbering():
    m = manifest()
    assert D.dual_year(m) == dict(schema_version=1, status='compatible-year-numbering', literal_year='1731/32',
        old_year=1731, new_year=1732, calendar='julian', month=2, day=18,
        scope='year numbering only; no calendar conversion or date written')


@pytest.mark.parametrize('updates', [dict(month=3,day=25),dict(month=9,day=5),dict(literal_year='1731/33')])
def test_outside_old_new_year_span_or_nonconsecutive_years_disagree(updates):
    m = manifest()
    m['reading'].update(updates)
    got = D.dual_year(m)
    assert got['status'] == 'review-disagreement' and 'new_year' not in got


@pytest.mark.parametrize('row,updates', [('convention',dict(evidence_verified=False)),('convention',dict(book='OTHER')),
    ('convention',dict(edition='OTHER')),('convention',dict(effective_to='1731-12-31')),('convention',dict(new_year='unknown')),
    ('reading',dict(exact=False)),('reading',dict(literal_year='hacia 1731/32')),('reading',dict(calendar='gregorian'))])
def test_never_borrows_convention_or_normalizes_uncertain_literal(row, updates):
    m = manifest()
    m[row].update(updates)
    assert D.dual_year(m)['status'] == 'insufficient'


def test_uses_stated_calendar_for_leap_day_and_keeps_century_rollover():
    m = manifest()
    m['reading'].update(literal_year='1699/00',day=29)
    assert D.dual_year(m)['new_year'] == 1700  # Julian leap day; not a Gregorian date
    m['reading']['calendar'] = m['convention']['calendar'] = 'gregorian'
    assert D.dual_year(m)['status'] == 'insufficient'


def test_cli_does_not_rewrite_manifest_or_publish_in_context_text(tmp_path, capsys):
    p = tmp_path/'years.json'
    raw = json.dumps(manifest() | dict(note='PRIVATE-CONTEXT'))
    p.write_text(raw)
    assert D.main(['dual-year',str(p)]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)['status'] == 'compatible-year-numbering' and 'PRIVATE-CONTEXT' not in out
    assert p.read_text() == raw
