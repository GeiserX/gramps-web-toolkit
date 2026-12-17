"""Invented local original-image fragment boundaries."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_acts as A


def manifest():
    scope = dict(book='B-DEMO', edition='E-DEMO', section='S-DEMO')
    return dict(schema_version=1, layout='spread', continuity_verified=True,
        tail=scope | dict(image=111, side='right', edge='tail-open', evidence='EV-DEMO', source_key='FRAG-A', original_image=True),
        head=scope | dict(image=112, side='left', edge='head-continuation', evidence='EV-DEMO', source_key='FRAG-B', original_image=True))


def test_verified_continuation_produces_one_reading_packet_two_references():
    got = A.continuation(manifest())
    assert got['status'] == 'review-together'
    assert got['fragments'] == [dict(image=111, side='right', source_key='FRAG-A'),
                                dict(image=112, side='left', source_key='FRAG-B')]
    assert got['scope'] == 'reading packet only; no merged text or confirmed act'


@pytest.mark.parametrize('change', ['unverified','contradiction','other-edition','other-section','skipped','same-source',
                                   'text-only','new-act','wrong-side','identity'])
def test_discontinuity_keeps_fragments_apart(change):
    m = manifest()
    left, right = m['tail'], m['head']
    if change == 'unverified': m['continuity_verified'] = False
    if change == 'contradiction': right['evidence'] = 'EV-OTHER'
    if change == 'other-edition': right['edition'] = 'E-OTHER'
    if change == 'other-section': right['section'] = 'S-OTHER'
    if change == 'skipped': right['image'] += 1
    if change == 'same-source': right['source_key'] = left['source_key']
    if change == 'text-only': right['original_image'] = False
    if change == 'new-act': right['edge'] = 'new-act'
    if change == 'wrong-side': right['side'] = 'right'
    if change == 'identity': left['edge'] = 'tail-closed'
    got = A.continuation(m)
    assert got['status'] == 'keep-separate' and 'fragments' not in got


def test_covers_same_spread_and_one_page_per_view_when_layout_verified():
    m = manifest()
    m['tail']['side'], m['head']['side'], m['head']['image'] = 'left', 'right', 111
    assert A.continuation(m)['status'] == 'review-together'
    m = manifest()
    m['layout'] = 'single'
    m['tail']['side'] = m['head']['side'] = 'single'
    assert A.continuation(m)['status'] == 'review-together'
    m['layout'] = 'unknown'
    assert A.continuation(m)['status'] == 'keep-separate'


def test_cli_returns_no_private_text_or_change(tmp_path, capsys):
    m = manifest()
    m['head']['literal'] = 'NEVER-RETURN-THIS'
    p = tmp_path/'continuation.json'
    s = json.dumps(m)
    p.write_text(s)
    assert A.main(['continuation', str(p)]) == 0
    result = capsys.readouterr()
    assert json.loads(result.out)['status'] == 'review-together' and 'NEVER-RETURN-THIS' not in result.out
    assert p.read_text() == s


@pytest.mark.parametrize('bad', [dict(schema_version=True), dict(continuity_verified='yes'), dict(layout='unfamiliar'),
                                 dict(head=manifest()['head'] | dict(image=True)),
                                 dict(head=manifest()['head'] | dict(source_key='https://example.org'))])
def test_bad_inputs_never_emit_a_packet(bad):
    with pytest.raises(ValueError): A.continuation(manifest() | bad)
