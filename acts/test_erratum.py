"""Invented serial publications and their verified printed corrections."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_acts as A


def manifest():
    scope = dict(periodical='DEMO-GAZ', series='DEMO-S', edition='DEMO-E')
    notice = scope | dict(issue='I-27', publication_day='1840-05-10', page=2, notice='NOTICE-A')
    correction = scope | dict(issue='I-30', publication_day='1840-05-15', page=3, notice='ERR-A')
    return dict(schema_version=1, notice=notice, corrections=[dict(location=correction, printed_reference=dict(notice),
                reference_verified=True, correction_verified=True)])


def test_exact_printed_reference_returns_both_for_review_without_the_replacement_fact():
    m = manifest()
    m['corrections'][0]['replacement'] = 'NEVER-RETURN-THIS'
    got = A.erratum(m)
    assert got == dict(schema_version=1, status='review-erratum', notice=m['notice'],
                       corrections=[m['corrections'][0]['location']], scope='cross-reference only; no corrected fact adopted')


@pytest.mark.parametrize('patch', [dict(page=1),dict(notice='NOTICE-B'),dict(issue='I-26'),dict(publication_day='1840-05-11'),
                                   dict(periodical='OTHER'),dict(edition='OTHER'),dict(series='OTHER')])
def test_similar_notice_in_a_different_publication_or_at_a_different_page_cannot_link(patch):
    m = manifest()
    m['corrections'][0]['printed_reference'].update(patch)
    assert A.erratum(m)['status'] == 'insufficient'


def test_uncertain_or_impossible_correction_does_not_link():
    m = manifest()
    for flag in ('reference_verified','correction_verified'):
        m = manifest()
        m['corrections'][0][flag] = False
        assert A.erratum(m)['status'] == 'insufficient'
    m = manifest()
    m['corrections'][0]['location']['publication_day'] = '1840-05-09'
    assert A.erratum(m)['status'] == 'insufficient'
    m = manifest()
    m['corrections'][0]['location']['series'] = 'OTHER'
    assert A.erratum(m)['status'] == 'insufficient'


def test_corrections_are_deduped_and_multiple_are_left_open():
    m = manifest()
    m['corrections'] *= 2
    assert len(A.erratum(m)['corrections']) == 1
    row = m['corrections'][0]
    m['corrections'].append(row | dict(location=row['location'] | dict(notice='ERR-B')))
    assert A.erratum(m)['status'] == 'review-multiple'
    assert len(A.erratum(m)['corrections']) == 2


def test_cli_reads_manifest_only_and_does_not_modify_or_echo_person_text(tmp_path, capsys):
    p = tmp_path/'errata.json'
    raw = json.dumps(manifest() | dict(notes='PRIVATE-MUST-NOT-APPEAR'))
    p.write_text(raw)
    assert A.main(['erratum',str(p)]) == 0
    out = capsys.readouterr()
    assert json.loads(out.out)['status'] == 'review-erratum' and 'PRIVATE' not in out.out and not out.err
    assert p.read_text() == raw


def test_inconsistent_cross_reference_at_same_location_does_not_pick_one():
    m = manifest()
    row = m['corrections'][0]
    m['corrections'].append(row | dict(printed_reference=row['printed_reference'] | dict(notice='NOTICE-B')))
    with pytest.raises(ValueError): A.erratum(m)


def test_same_day_cannot_show_which_notice_came_first():
    m = manifest()
    m['corrections'][0]['location']['publication_day'] = m['notice']['publication_day']
    assert A.erratum(m)['status'] == 'insufficient'
