"""Invented cases: digital views and manuscript folio faces are separate evidence."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_books as B


def view(image, surfaces=(), legibility='legible', whole=True):
    return dict(image=image, legibility=legibility, whole_view_checked=whole,
                surfaces=[dict(folio=n, side=side) for n, side in surfaces])


def manifest(*views, pagination='verified-folio-sequence'):
    return dict(schema_version=1, book_id='DEMO-B', edition_id='DEMO-E', section_id='DEMO-S',
                pagination=pagination, views=list(views))


def test_jump_between_consecutive_fully_checked_views_is_only_a_review_cue():
    m = manifest(view(210, [(88, 'v')]), view(211, [(90, 'r')]))
    out = B.review_views(m)
    assert out['status'] == 'review-folio-run'
    assert out['images'] == [210, 211]
    assert out['folio_run'] == [{'folio': 89, 'side': 'r'}, {'folio': 89, 'side': 'v'}]
    assert out['scope'] == 'review cues only; not evidence of coverage or an absent leaf'


@pytest.mark.parametrize('left,right,status,expected', [
    ([(88, 'v')], [(89, 'r')], 'no-discontinuity-detected', []),
    ([(88, 'r')], [(88, 'v')], 'no-discontinuity-detected', []),
    ([(88, 'v')], [(89, 'v')], 'review-folio-run', [(89, 'r'), (89, 'r')]),
    ([(88, 'v'), (89, 'r')], [(89, 'v'), (90, 'r')], 'no-discontinuity-detected', []),
    ([(89, 'v')], [(89, 'v')], 'ambiguous', []),
    ([(89, 'v')], [(88, 'v')], 'ambiguous', []),
    ([(88, 'r'), (89, 'r')], [(92, 'r')], 'ambiguous', []),
    ([(88, 'r'), (89, 'r')], [(89, 'v')], 'ambiguous', []),
    ([], [(89, 'v')], 'insufficient', []),
])
def test_faces_stay_literal_and_repeated_or_unread_faces_never_infer_a_gap(left, right, status, expected):
    out = B.review_views(manifest(view(210, left), view(211, right)))
    assert out['status'] == status
    assert [(x['folio'], x['side']) for x in out.get('folio_run', [])] == expected


def test_nonconsecutive_images_and_unconfirmed_pagination_do_not_infer_a_folio_run():
    left, right = view(210, [(88, 'v')]), view(211, [(90, 'r')])
    assert B.review_views(manifest(left, dict(right, image=212)))['status'] == 'insufficient'
    assert B.review_views(manifest(left, right, pagination='unknown'))['status'] == 'insufficient'
    assert B.review_views(manifest(left, dict(right, whole_view_checked=False)))['status'] == 'insufficient'
    assert B.review_views(manifest(left, dict(right, legibility='unknown')))['status'] == 'insufficient'


@pytest.mark.parametrize('quality', ['illegible', 'partial'])
def test_explicitly_unreadable_view_needs_a_copy_not_an_inferred_folio(quality):
    out = B.review_views(manifest(view(210, [(88, 'v')]), view(211, [(90, 'r')], quality)))
    assert out['status'] == 'review-copy'
    assert out['copy_images'] == [211] and 'folio_run' not in out


def test_cli_reads_only_explicit_manifest_and_opaque_ids(tmp_path, capsys):
    path = tmp_path / 'review.json'
    m = manifest(view(210, [(88, 'v')]), view(211, [(90, 'r')]))
    m['local_note'] = 'NEVER-OUTPUT-THIS'
    data = json.dumps(m)
    path.write_text(data)
    assert B.main(['--log', str(tmp_path / 'ignored.tsv'), 'review-views', str(path)]) == 0
    captured = capsys.readouterr()
    assert 'NEVER-OUTPUT-THIS' not in captured.out
    assert json.loads(captured.out)['status'] == 'review-folio-run'
    assert path.read_text() == data and sorted(p.name for p in tmp_path.iterdir()) == ['review.json']


@pytest.mark.parametrize('bad', [
    '{"schema_version": 1, "schema_version": 1}',
    {'book_id': 'https://example.org/private'}, {'schema_version': True},
    {'views': [view(True), view(211)]}, {'views': [view(211), view(211)]},
    {'views': [view(210, [(False, 'r')]), view(211)]},
    {'views': [view(210, [(89, 'u')]), view(211)]},
    {'views': [view(210, [(89, 'r')], whole='yes'), view(211)]},
])
def test_bad_inputs_fail_without_output(tmp_path, capsys, bad):
    path = tmp_path / 'review.json'
    m = manifest(view(210, [(88, 'v')]), view(211, [(90, 'r')]))
    path.write_text(bad if isinstance(bad, str) else json.dumps(m | bad))
    assert B.main(['review-views', str(path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and 'gwt-books review-views:' in captured.err


def test_large_jump_abstains_instead_of_suggesting_a_run_of_unverified_leaves():
    report = B.review_views(manifest(view(210, [(88, 'r')]), view(211, [(90, 'r')])))
    assert report['status'] == 'ambiguous' and 'folio_run' not in report
