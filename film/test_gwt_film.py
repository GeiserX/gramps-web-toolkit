import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_film as gf


def anchors(*triples):
    """(image, folio, side) as anchor tuples, the way gf.anchors returns them."""
    return sorted((n, s, img) for img, n, s in triples)


def test_folio_order_runs_recto_then_verso_so_a_spread_stays_consecutive():
    assert gf.folio_index(160, 'r') < gf.folio_index(160, 'v') < gf.folio_index(161, 'r') < gf.folio_index(161, 'v')


def test_exact_anchor_hit_returns_its_image_and_nothing_else():
    m = anchors((57, 59, 'r'), (160, 160, 'v'), (160, 161, 'r'))
    found = gf.candidates(m, 160, 'v')
    assert found == [(160, 'anchor: image 160 is recorded showing f.160 v')]


def test_stable_offset_predicts_the_middle_and_widens_by_one():
    m = anchors((55, 57, 'r'), (158, 160, 'r'))  # offset -2 at both ends
    found = gf.candidates(m, 100, 'r')
    images = [img for img, _ in found]
    assert images[0] == 98
    assert sorted(images) == [97, 98, 99]


def test_drift_between_anchors_widens_the_window():
    # Offset -2 at f.57 r but 0 at f.160 r: the film gained two images in between.
    m = anchors((55, 57, 'r'), (160, 160, 'r'))
    found = gf.candidates(m, 100, 'r')
    images = [img for img, _ in found]
    assert len(images) == 5 and images[0] not in (55, 160)
    assert min(images) >= 55 and max(images) <= 160


def test_an_anchored_image_is_never_suggested_for_another_folio():
    m = anchors((57, 59, 'r'), (60, 62, 'r'))
    found = gf.candidates(m, 60, 'v')
    assert all(img not in (57, 60) for img, _ in found)


def test_the_other_side_of_the_same_folio_anchors_the_search():
    m = anchors((159, 160, 'r'))
    images = [img for img, _ in gf.candidates(m, 160, 'v')]
    assert images[0] == 159 or images[0] == 160
    assert 159 not in images  # anchored to f.160 r, known not to be f.160 v alone
    assert all(img >= 159 for img in images)  # verso never comes before its recto


def test_one_sided_anchor_uses_its_offset_with_radius_one():
    m = anchors((57, 59, 'r'))
    images = [img for img, _ in gf.candidates(m, 62, 'r')]
    assert images == [60, 59, 61]


def test_no_anchors_suggests_nothing():
    assert gf.candidates([], 60, 'r') == []


def test_bad_folio_side_and_image_are_refused():
    with pytest.raises(SystemExit):
        gf.parse_folio('160v')
    with pytest.raises(SystemExit):
        gf.parse_folio('0')
    with pytest.raises(SystemExit):
        gf.parse_side('left')
    with pytest.raises(SystemExit):
        gf.parse_image('-3')


def test_tab_or_linebreak_in_labels_is_refused():
    with pytest.raises(SystemExit):
        gf.clean('a\tb', '--film')
    with pytest.raises(SystemExit):
        gf.clean('a\nb', '--note')


def test_log_roundtrip_and_correcting_a_folio_keeps_the_latest_image(tmp_path):
    log = str(tmp_path / 'f.tsv')
    assert gf.main(['--log', log, 'add', '--film', 'B1', '--image', '57', '--folio', '59', '--side', 'r']) == 0
    assert gf.main(['--log', log, 'add', '--film', 'B1', '--image', '58', '--folio', '59', '--side', 'r']) == 0
    assert gf.main(['--log', log, 'add', '--film', 'B2', '--image', '9', '--folio', '9', '--side', 'r']) == 0
    marks = gf.anchors(gf.read_log(log), 'B1')
    assert marks == [(59, 'r', 58)]
    assert len(gf.anchors(gf.read_log(log), 'B2')) == 1


def test_spread_image_keeps_two_anchors(tmp_path):
    log = str(tmp_path / 'f.tsv')
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '160', '--folio', '160', '--side', 'v'])
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '160', '--folio', '161', '--side', 'r'])
    marks = gf.anchors(gf.read_log(log), 'B1')
    assert [img for _, _, img in marks] == [160, 160]


def test_locate_prints_candidates_and_map_references(tmp_path, capsys):
    log = str(tmp_path / 'f.tsv')
    mapfile = tmp_path / 'map.tsv'
    mapfile.write_text('image\tref\n58\tark:/1/AAA\n59\tark:/1/BBB\n', encoding='utf-8')
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '57', '--folio', '56', '--side', 'v'])
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '60', '--folio', '59', '--side', 'v'])
    capsys.readouterr()
    assert gf.main(['--log', log, 'locate', '--film', 'B1', '--folio', '58', '--side', 'r',
                    '--map', str(mapfile)]) == 0
    out = capsys.readouterr().out
    assert 'f.58 r' in out and 'open image 58\tark:/1/AAA' in out


def test_locate_without_anchors_exits_1(tmp_path, capsys):
    log = str(tmp_path / 'f.tsv')
    assert gf.main(['--log', log, 'locate', '--film', 'B1', '--folio', '1', '--side', 'r']) == 1
    assert 'no anchors' in capsys.readouterr().err


def test_show_marks_the_drift(tmp_path, capsys):
    log = str(tmp_path / 'f.tsv')
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '55', '--folio', '57', '--side', 'r'])
    gf.main(['--log', log, 'add', '--film', 'B1', '--image', '160', '--folio', '160', '--side', 'r'])
    capsys.readouterr()
    assert gf.main(['--log', log, 'show', '--film', 'B1']) == 0
    out = capsys.readouterr().out
    assert 'offset moved +2' in out and 'the film drifts here' in out


def test_arks_reports_missing_images(tmp_path, capsys):
    mapfile = tmp_path / 'map.tsv'
    mapfile.write_text('image\tref\n58\tark:/1/AAA\n', encoding='utf-8')
    assert gf.main(['arks', '--film', 'B1', '--map', str(mapfile), '--image', '58']) == 0
    assert gf.main(['arks', '--film', 'B1', '--map', str(mapfile), '--image', '58', '99']) == 1
    assert 'not in' in capsys.readouterr().err


def test_images_below_one_are_never_suggested():
    m = anchors((3, 5, 'r'))  # offset -2: folio 2 would sit at image 0
    found = gf.candidates(m, 2, 'r')
    assert found and all(img >= 1 for img, _ in found)


def test_one_per_folio_jumps_straight_to_the_image():
    m = anchors((1106, 1, 'r'), (1205, 100, 'r'))  # offset +1105 at both ends
    assert gf.one_per_folio(m, 57)[0] == 1162


def test_one_per_folio_refuses_when_anchors_disagree_on_the_offset():
    m = anchors((1106, 1, 'r'), (1210, 100, 'r'))
    image, why = gf.one_per_folio(m, 57)
    assert image is None and 'disagree' in why


def test_one_per_folio_refuses_without_anchors():
    assert gf.one_per_folio([], 5)[0] is None


def test_one_per_folio_refuses_an_image_before_the_first():
    assert gf.one_per_folio(anchors((3, 10, 'r')), 2)[0] is None  # offset -7: f.2 -> image -5


def test_locate_one_per_folio_prints_one_image_with_its_ref(tmp_path, capsys):
    log, amap = tmp_path / 'films.tsv', tmp_path / 'map.tsv'
    amap.write_text('image\tref\n1162\tARK-X\n')
    for image, folio in (('1106', '1'), ('1205', '100')):
        gf.main(['--log', str(log), 'add', '--film', 'B', '--image', image, '--folio', folio, '--side', 'r'])
    capsys.readouterr()
    code = gf.main(['--log', str(log), 'locate', '--film', 'B', '--folio', '57', '--one-per-folio', '--map', str(amap)])
    out = capsys.readouterr().out
    assert code == 0 and out.splitlines()[-1] == 'open image 1162\tARK-X'


def test_locate_without_side_and_without_the_flag_is_refused(tmp_path):
    assert gf.main(['--log', str(tmp_path / 'f.tsv'), 'locate', '--film', 'B', '--folio', '5']) == 2


def test_as_ranges_collapses_runs():
    assert gf.as_ranges([711, 709, 710, 720, 709]) == ['709-711', '720']
    assert gf.as_ranges([]) == []


@pytest.mark.parametrize('bad', ['5', '9-3', '0-4', 'a-b', '', '3-'])
def test_parse_range_refuses_what_is_not_an_ascending_range(bad):
    with pytest.raises(SystemExit):
        gf.parse_range(bad)


def test_arks_range_prints_each_known_image_and_names_the_gaps(tmp_path, capsys):
    amap = tmp_path / 'map.tsv'
    amap.write_text('image\tref\n1\tA1\n2\tA2\n5\tA5\n')
    code = gf.main(['arks', '--film', 'B', '--map', str(amap), '--range', '1-6'])
    cap = capsys.readouterr()
    assert code == 1
    assert cap.out.splitlines() == ['image 1\tA1', 'image 2\tA2', 'image 5\tA5']
    assert '3-4, 6' in cap.err


def test_arks_range_with_no_gap_exits_0(tmp_path, capsys):
    amap = tmp_path / 'map.tsv'
    amap.write_text('image\tref\n1\tA1\n2\tA2\n')
    assert gf.main(['arks', '--film', 'B', '--map', str(amap), '--range', '1-2']) == 0


def test_arks_needs_an_image_or_a_range(tmp_path):
    amap = tmp_path / 'map.tsv'
    amap.write_text('image\tref\n1\tA1\n')
    assert gf.main(['arks', '--film', 'B', '--map', str(amap)]) == 2
