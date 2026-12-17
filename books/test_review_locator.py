"""Invented visible locator row and verified same-edition interval."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_books as B


def manifest():
    scope = dict(book='B-DEMO', edition='E-DEMO', section='S-DEMO', source='S0007')
    return dict(schema_version=1,
                locator=dict(id='C0021', source='S0007', page='vista 212'),
                target=scope | dict(date='1825-05-12', date_verified=True),
                log=scope | dict(order_verified=True, anchors=[dict(image=i, date=d, verified=True) for i, d in (
                    (100, '1825-01-01'), (200, '1826-02-01'), (220, '1826-06-01'), (250, '1826-12-31'))]))


def test_locator_outside_checked_bracket_requests_recheck_not_relocation():
    m = manifest()
    expected = dict(schema_version=1, status='review-view', image=212, lower_image=200, upper_image=220,
                    scope='citation review only; no relocation or new original verified')
    assert B.review_locator(m) == expected


def test_exact_date_on_bracket_edge_is_compatible_not_a_new_find():
    m = manifest()
    m['target']['date'] = '1826-02-01'
    assert B.review_locator(m)['status'] == 'compatible'
    m['target']['date'] = '1826-06-01'
    assert B.review_locator(m)['status'] == 'compatible'


@pytest.mark.parametrize('change', ['older-edition', 'other-source', 'unverified-target', 'unverified-order', 'unverified-anchor',
                                   'partial-date', 'folio', 'page', 'range', 'missing-upper', 'inverted-anchors', 'same-image-only'])
def test_no_view_review_when_comparison_cannot_be_made(change):
    m = manifest()
    if change == 'older-edition': m['log']['edition'] = 'E-OTHER'
    if change == 'other-source': m['locator']['source'] = 'S0008'
    if change == 'unverified-target': m['target']['date_verified'] = False
    if change == 'unverified-order': m['log']['order_verified'] = False
    if change == 'unverified-anchor': m['log']['anchors'][1]['verified'] = False
    if change == 'partial-date': m['target']['date'] = '1825-05'
    if change == 'folio': m['locator']['page'] = 'folio 212'
    if change == 'page': m['locator']['page'] = 'página 212'
    if change == 'range': m['locator']['page'] = 'vista 210-212'
    if change == 'missing-upper': del m['log']['anchors'][2:]
    if change == 'inverted-anchors': m['log']['anchors'][2]['date'] = '1826-01-01'
    if change == 'same-image-only': m['log']['anchors'][2:] = [dict(image=212, date='1826-06-01', verified=True)]
    assert B.review_locator(m)['status'] == 'insufficient'


def test_duplicate_ordinal_or_malformed_scope_is_invalid():
    m = manifest()
    m['log']['anchors'].append(dict(m['log']['anchors'][1]))
    with pytest.raises(ValueError): B.review_locator(m)
    m = manifest()
    m['log']['book'] = 'https://example.org/private'
    with pytest.raises(ValueError): B.review_locator(m)


def test_cli_does_not_expose_citation_ids_notes_or_change_files(tmp_path, capsys):
    m = manifest()
    m['locator']['note'] = 'NEVER-RETURN-NOTE'
    p = tmp_path/'locator.json'
    body = json.dumps(m)
    p.write_text(body)
    assert B.main(['review-locator', str(p)]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)['status'] == 'review-view'
    assert 'C0021' not in out and 'S0007' not in out and 'NEVER-RETURN-NOTE' not in out
    assert p.read_text() == body
