import base64, json, os, shutil, subprocess, sys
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


@pytest.mark.parametrize(('target', 'side', 'folio', 'anchor_side', 'face'), [
    (100, 'v', 101, 'r', 'left'), (101, 'r', 100, 'v', 'right'),
])
def test_locate_reports_unrecorded_spread_face_only_as_manual_check(
        tmp_path, capsys, target, side, folio, anchor_side, face):
    path = tmp_path / 'log.tsv'
    log = ['--log', str(path)]
    for image, n, s in ((98, 99, 'r'), (99, folio, anchor_side), (100, 102, 'r')):
        assert gf.main(log + ['add', '--film', 'FICT', '--image', str(image), '--folio', str(n),
                              '--side', s]) == 0
    capsys.readouterr()
    query = log + ['locate', '--film', 'FICT', '--folio', str(target), '--side', side]
    before = path.read_bytes()
    assert gf.main(query) == 1
    out = capsys.readouterr()
    assert out.out == ''
    assert f'Manual check only: inspect the {face} side of image 99.' in out.err
    assert f'Only f.{folio} {anchor_side} is recorded there; f.{target} {side} is not confirmed.' in out.err
    assert path.read_bytes() == before

    assert gf.main(log + ['add', '--film', 'FICT', '--image', '99', '--folio', str(target), '--side', side]) == 0
    capsys.readouterr()
    assert gf.main(query) == 0
    out = capsys.readouterr()
    assert out.err == '' and 'anchor: image 99 is recorded' in out.out


def test_spread_review_does_not_suggest_a_view_with_two_anchors_or_the_wrong_face():
    assert gf.spread_review(anchors((99, 101, 'r'), (99, 98, 'v')), 100, 'v') is None
    assert gf.spread_review(anchors((99, 101, 'v')), 100, 'v') is None
    assert gf.spread_review(anchors((99, 100, 'r')), 100, 'v') is None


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


# ---- images-js / images-save: invented references, a fake fetch in node, no network ----

TEMPLATE = 'https://archive.invalid/iiif/{ref}/full/{w},/0/default.jpg'
NODE = shutil.which('node')


def arkmap(tmp_path, rows='1\tref/a.JPG\n2\tref/b.JPG\n3\tref/c.JPG\n5\tref/e.JPG\n'):
    path = tmp_path / 'map.tsv'
    path.write_text('image\tref\n' + rows, encoding='utf-8')
    return str(path)


def js_args(tmp_path, *extra, template=TEMPLATE):
    return ['images-js', '--film', 'F1', '--map', arkmap(tmp_path), '--url-template', template, *extra]


def test_images_js_lists_each_url_with_the_width_filled_in(tmp_path, capsys):
    assert gf.main(js_args(tmp_path, '--range', '1-3', '--width', '1500')) == 0
    out = capsys.readouterr().out
    assert 'https://archive.invalid/iiif/ref/a.JPG/full/1500,/0/default.jpg' in out
    assert 'https://archive.invalid/iiif/ref/c.JPG/full/1500,/0/default.jpg' in out
    assert '"pause": 5' in out


def test_images_js_names_the_images_the_map_lacks_and_prints_nothing(tmp_path, capsys):
    assert gf.main(js_args(tmp_path, '--range', '1-5')) == 2
    cap = capsys.readouterr()
    assert cap.out == ''
    assert '4' in cap.err


@pytest.mark.parametrize('template', ['http://archive.invalid/{ref}', 'https://archive.invalid/x', 'https://a.invalid/{ref}"x',
                                      "https://a.invalid/{ref}'x", 'https://a.invalid/{ref} x'])
def test_images_js_refuses_a_bad_template(tmp_path, capsys, template):
    assert gf.main(js_args(tmp_path, '--image', '1', template=template)) == 2
    assert capsys.readouterr().out == ''


def test_images_js_refuses_a_quick_pause_and_a_wild_width(tmp_path):
    assert gf.main(js_args(tmp_path, '--image', '1', '--pause', '2')) == 2
    assert gf.main(js_args(tmp_path, '--image', '1', '--pause', '3')) == 0
    assert gf.main(js_args(tmp_path, '--image', '1', '--width', '50')) == 2
    assert gf.main(js_args(tmp_path, '--image', '1', '--width', '4001')) == 2


def test_images_js_caps_the_number_of_images(tmp_path, capsys):
    rows = ''.join(f'{n}\tr{n}\n' for n in range(1, 60))
    mp = arkmap(tmp_path, rows)
    args = ['images-js', '--film', 'F', '--map', mp, '--url-template', TEMPLATE]
    assert gf.main(args + ['--range', '1-41']) == 2
    assert gf.main(args + ['--range', '1-40']) == 0


def test_images_js_needs_images(tmp_path):
    assert gf.main(js_args(tmp_path)) == 2


def test_images_js_refuses_a_reference_with_odd_characters(tmp_path, capsys):
    mp = arkmap(tmp_path, '1\ta b\n')
    assert gf.main(['images-js', '--film', 'F', '--map', mp, '--url-template', TEMPLATE, '--image', '1']) == 2


def test_images_js_missing_map_exits_2(tmp_path):
    assert gf.main(['images-js', '--film', 'F', '--map', str(tmp_path / 'none.tsv'), '--url-template', TEMPLATE, '--image', '1']) == 2


def node_images(script, plan, origin='https://archive.invalid', same=False):
    """plan: list of (status, content-type, byte count) answered in order."""
    harness = """
const same = %s === true; const plan = %s; const calls = []; const delays = [];
global.setTimeout = (fn, ms) => { delays.push(ms); fn(); };
global.location = {origin: %s};
global.window = {};
global.fetch = async (url) => { calls.push(url); const [status, type, n] = plan.shift() || [404, 'text/html', 10];
  return {status, headers: {get: () => type}, blob: async () => new Blob([new Uint8Array(n).fill(same ? 65 : 65 + calls.length)])}; };
(async () => { const r = await eval(%s); console.log(JSON.stringify({r, calls, delays})); })();
""" % (json.dumps(same), json.dumps(plan), json.dumps(origin), json.dumps(script))
    done = subprocess.run([NODE, '-e', harness], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def script_for(tmp_path, capsys, rng='1-3'):
    assert gf.main(js_args(tmp_path, '--range', rng, '--pause', '4')) == 0
    return capsys.readouterr().out


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_reads_each_image_in_order_with_the_pause_between(tmp_path, capsys):
    got = node_images(script_for(tmp_path, capsys), [(200, 'image/jpeg', 3000)] * 3)
    assert got['r']['done'] and got['r']['stopped'] is None
    assert list(got['r']['images']) == ['1', '2', '3']
    assert got['r']['images']['1'].startswith('data:image/jpeg;base64,')
    assert got['delays'] == [4000, 4000]
    assert got['calls'][0].endswith('ref/a.JPG/full/2000,/0/default.jpg')


@pytest.mark.skipif(not NODE, reason='node is not installed')
@pytest.mark.parametrize('status', [403, 429, 500])
def test_node_stops_on_the_first_error_status(tmp_path, capsys, status):
    got = node_images(script_for(tmp_path, capsys), [(200, 'image/jpeg', 3000), (status, 'text/html', 100)])
    assert got['r']['stopped'] == f'http {status} on image 2'
    assert list(got['r']['images']) == ['1']
    assert len(got['calls']) == 2


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_stops_when_the_answer_is_a_page_not_an_image(tmp_path, capsys):
    got = node_images(script_for(tmp_path, capsys), [(200, 'text/html; charset=utf-8', 3000)])
    assert 'not an image' in got['r']['stopped']
    assert got['r']['images'] == {}


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_stops_on_a_tiny_placeholder(tmp_path, capsys):
    got = node_images(script_for(tmp_path, capsys), [(200, 'image/png', 1999)])
    assert 'placeholder' in got['r']['stopped']
    got = node_images(script_for(tmp_path, capsys), [(200, 'image/png', 2000)] * 3)
    assert got['r']['done']


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_wrong_tab_stops_before_any_request(tmp_path, capsys):
    got = node_images(script_for(tmp_path, capsys), [(200, 'image/jpeg', 3000)], origin='https://other.invalid')
    assert got['r']['stopped'] == 'open a tab on https://archive.invalid first'
    assert got['calls'] == []


def result_file(tmp_path, images, stopped=None):
    path = tmp_path / 'res.json'
    path.write_text(json.dumps({'images': images, 'stopped': stopped, 'done': stopped is None}), encoding='utf-8')
    return str(path)


def data_url(kind, payload=b'abc'):
    return f'data:image/{kind};base64,' + base64.b64encode(payload).decode()


def test_images_save_writes_files_named_by_film_and_image(tmp_path, capsys):
    res = result_file(tmp_path, {'12': data_url('jpeg', b'JPEGDATA'), '7': data_url('png', b'PNGDATA')})
    out = tmp_path / 'out'
    assert gf.main(['images-save', res, '--film', 'AB 1/2', '--out', str(out)]) == 0
    assert (out / 'AB_1_2-0012.jpg').read_bytes() == b'JPEGDATA'
    assert (out / 'AB_1_2-0007.png').read_bytes() == b'PNGDATA'


def test_images_save_keeps_existing_files_unless_forced(tmp_path, capsys):
    res = result_file(tmp_path, {'1': data_url('jpeg', b'NEW')})
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'F-0001.jpg').write_bytes(b'OLD')
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 1
    assert (out / 'F-0001.jpg').read_bytes() == b'OLD'
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out), '--force']) == 0
    assert (out / 'F-0001.jpg').read_bytes() == b'NEW'


def test_images_save_says_why_a_read_stopped(tmp_path, capsys):
    res = result_file(tmp_path, {'1': data_url('jpeg')}, stopped='http 403 on image 2')
    gf.main(['images-save', res, '--film', 'F', '--out', str(tmp_path / 'o')])
    assert 'http 403 on image 2' in capsys.readouterr().err


@pytest.mark.parametrize('images', [{'x': 'data:image/jpeg;base64,AAAA'}, {'1': 'data:text/html;base64,AAAA'},
                                    {'1': 'not a data url'}, {'1': 5}, ['a']])
def test_images_save_refuses_bad_input_and_writes_nothing(tmp_path, images):
    res = result_file(tmp_path, images)
    out = tmp_path / 'out'
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 2
    assert not out.exists()


def test_images_save_a_file_that_is_not_json_exits_2(tmp_path):
    bad = tmp_path / 'bad.json'
    bad.write_text('nope')
    assert gf.main(['images-save', str(bad), '--film', 'F', '--out', str(tmp_path / 'o')]) == 2


# ---- arks-js: a paged image list walked by a fake fetch in node, no network ----

ARKS_TEMPLATE = 'https://archive.invalid/api/filmstrip?offset={offset}'


def arks_js_args(*extra, template=ARKS_TEMPLATE):
    return ['arks-js', '--url-template', template, '--count', '300', *extra]


def test_arks_js_prints_the_walk_with_the_numbers_filled_in(capsys):
    assert gf.main(arks_js_args('--page-size', '100', '--pause', '4')) == 0
    out = capsys.readouterr().out
    assert ARKS_TEMPLATE in out
    assert '"count": 300' in out and '"pageSize": 100' in out and '"pause": 4' in out
    assert 'window.gwtArks' in out


@pytest.mark.parametrize('template', ['http://archive.invalid/{offset}', 'https://archive.invalid/x',
                                      'https://a.invalid/{offset}"x', "https://a.invalid/{offset}'x",
                                      'https://a.invalid/{offset} x'])
def test_arks_js_refuses_a_bad_template(capsys, template):
    assert gf.main(arks_js_args(template=template)) == 2
    assert capsys.readouterr().out == ''


def test_arks_js_refuses_a_quick_pause_and_wild_bounds(capsys):
    assert gf.main(arks_js_args('--pause', '2')) == 2
    assert gf.main(arks_js_args('--pause', '3')) == 0
    assert gf.main(arks_js_args('--count', '0')) == 2
    assert gf.main(arks_js_args('--count', '10001')) == 2
    assert gf.main(arks_js_args('--count', '10000')) == 0
    assert gf.main(arks_js_args('--page-size', '0')) == 2
    assert gf.main(arks_js_args('--page-size', '301')) == 2
    assert gf.main(arks_js_args('--page-size', '300')) == 0
    assert gf.main(arks_js_args('--start', '-1')) == 2
    capsys.readouterr()


def node_arks(script, plan, origin='https://archive.invalid'):
    """plan: list of (status, content-type, body) answered in order."""
    harness = """
const plan = %s; const calls = []; const delays = [];
global.setTimeout = (fn, ms) => { delays.push(ms); fn(); };
global.location = {origin: %s};
global.window = {};
global.fetch = async (url) => { calls.push(url); const [status, type, body] = plan.shift() || [404, 'text/html', null];
  return {status, headers: {get: () => type}, json: async () => { if (body === null) throw new Error('no JSON'); return body; }}; };
(async () => { const r = await eval(%s); console.log(JSON.stringify({r, calls, delays})); })();
""" % (json.dumps(plan), json.dumps(origin), json.dumps(script))
    done = subprocess.run([NODE, '-e', harness], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def arks_script_for(capsys, *extra):
    assert gf.main(arks_js_args('--pause', '4', *extra)) == 0
    return capsys.readouterr().out


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_walks_each_page_in_order_with_the_pause_between(capsys):
    got = node_arks(arks_script_for(capsys), [(200, 'application/json', {'n': i}) for i in range(3)])
    assert got['r']['done'] and got['r']['stopped'] is None
    assert [p['offset'] for p in got['r']['pages']] == [0, 100, 200]
    assert got['calls'] == ['https://archive.invalid/api/filmstrip?offset=%d' % n for n in (0, 100, 200)]
    assert got['delays'] == [4000, 4000]


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_walks_from_the_given_start(capsys):
    got = node_arks(arks_script_for(capsys, '--start', '100'), [(200, 'application/json', {})] * 3)
    assert [p['offset'] for p in got['r']['pages']] == [100, 200, 300]


@pytest.mark.skipif(not NODE, reason='node is not installed')
@pytest.mark.parametrize('status', [403, 429, 500])
def test_node_arks_stops_on_the_first_error_status(capsys, status):
    got = node_arks(arks_script_for(capsys), [(200, 'application/json', {}), (status, 'text/html', None)])
    assert got['r']['stopped'] == f'http {status} at offset 100'
    assert len(got['r']['pages']) == 1
    assert len(got['calls']) == 2


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_arks_stops_when_the_answer_is_a_page_not_json(capsys):
    got = node_arks(arks_script_for(capsys), [(200, 'text/html; charset=utf-8', {'x': 1})] * 3)
    assert 'came back as' in got['r']['stopped'] and 'not JSON' in got['r']['stopped']
    assert got['r']['pages'] == []


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_arks_stops_when_the_body_is_not_json(capsys):
    got = node_arks(arks_script_for(capsys), [(200, 'application/json', None)])
    assert 'is not JSON' in got['r']['stopped']
    assert got['r']['pages'] == []


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_arks_wrong_tab_stops_before_any_request(capsys):
    got = node_arks(arks_script_for(capsys), [(200, 'application/json', {})], origin='https://other.invalid')
    assert got['r']['stopped'] == 'open a tab on https://archive.invalid first: the walk reads with its session'
    assert got['calls'] == []


# ---- arks-save: a saved children/walk result into the arkmap, invented references ----


def children(*groups):
    return [{'parentId': f'PX-{i}', 'childIds': list(kids)} for i, kids in enumerate(groups)]


def result_json(tmp_path, data):
    path = tmp_path / 'res.json'
    path.write_text(json.dumps(data), encoding='utf-8')
    return str(path)


def test_arks_save_numbers_images_in_group_order(tmp_path, capsys):
    res = result_json(tmp_path, children(['TH-1-1', 'TH-1-2'], ['TH-2-1']))
    mp = str(tmp_path / 'map.tsv')
    assert gf.main(['arks-save', res, '--map', mp]) == 0
    assert open(mp).read() == 'image\tref\n1\tTH-1-1\n2\tTH-1-2\n3\tTH-2-1\n'
    assert '3 new' in capsys.readouterr().out


def test_arks_save_takes_a_walk_result_with_mixed_page_bodies(tmp_path):
    res = result_json(tmp_path, {'pages': [{'offset': 0, 'body': children(['TH-1-1'])},
                                           {'offset': 100, 'body': ['TH-2-1', 'TH-2-2']}], 'stopped': None, 'done': True})
    mp = str(tmp_path / 'map.tsv')
    assert gf.main(['arks-save', res, '--map', mp]) == 0
    assert open(mp).read() == 'image\tref\n1\tTH-1-1\n2\tTH-2-1\n3\tTH-2-2\n'


def test_arks_save_rerun_adds_nothing_and_keeps_the_map_byte_for_byte(tmp_path, capsys):
    res = result_json(tmp_path, children(['TH-1-1', 'TH-1-2']))
    mp = str(tmp_path / 'map.tsv')
    gf.main(['arks-save', res, '--map', mp])
    before = open(mp).read()
    assert gf.main(['arks-save', res, '--map', mp]) == 0
    assert open(mp).read() == before
    assert '0 new' in capsys.readouterr().out


def test_arks_save_merges_new_images_after_the_existing_rows(tmp_path):
    mp = tmp_path / 'map.tsv'
    mp.write_text('image\tref\n1\tTH-1-1\n2\tTH-1-2\n', encoding='utf-8')
    res = result_json(tmp_path, children(['TH-1-1', 'TH-1-2', 'TH-1-3', 'TH-1-4']))
    assert gf.main(['arks-save', res, '--map', str(mp)]) == 0
    assert open(mp).read() == 'image\tref\n1\tTH-1-1\n2\tTH-1-2\n3\tTH-1-3\n4\tTH-1-4\n'


def test_arks_save_refuses_a_conflict_and_writes_nothing(tmp_path, capsys):
    mp = tmp_path / 'map.tsv'
    mp.write_text('image\tref\n1\tTH-1-1\n2\tTH-OLD\n', encoding='utf-8')
    res = result_json(tmp_path, children(['TH-1-1', 'TH-NEW']))
    assert gf.main(['arks-save', res, '--map', str(mp)]) == 2
    assert open(mp).read() == 'image\tref\n1\tTH-1-1\n2\tTH-OLD\n'
    assert 'never renumbered' in capsys.readouterr().err


def test_arks_save_refuses_a_repeated_reference(tmp_path):
    res = result_json(tmp_path, children(['TH-1-1'], ['TH-1-1']))
    assert gf.main(['arks-save', res, '--map', str(tmp_path / 'm.tsv')]) == 2


@pytest.mark.parametrize('data', [[{'parentId': 'G'}], [{'childIds': 'nope'}], [{'childIds': [5]}],
                                  [42], 'x', 5, {'pages': [{'offset': 0}]}])
def test_arks_save_refuses_bad_shapes_and_writes_nothing(tmp_path, data):
    res = result_json(tmp_path, data)
    mp = tmp_path / 'm.tsv'
    assert gf.main(['arks-save', res, '--map', str(mp)]) == 2
    assert not mp.exists()


@pytest.mark.parametrize('data', [[], {'pages': []}, children()])
def test_arks_save_refuses_an_empty_result(tmp_path, data):
    res = result_json(tmp_path, data)
    assert gf.main(['arks-save', res, '--map', str(tmp_path / 'm.tsv')]) == 2


def test_arks_save_refuses_a_reference_with_odd_characters(tmp_path):
    res = result_json(tmp_path, children(['a b']))
    assert gf.main(['arks-save', res, '--map', str(tmp_path / 'm.tsv')]) == 2


def test_arks_save_a_file_that_is_not_json_exits_2(tmp_path):
    bad = tmp_path / 'bad.json'
    bad.write_text('nope')
    assert gf.main(['arks-save', str(bad), '--map', str(tmp_path / 'm.tsv')]) == 2


# ---- a page the archive answers with another page's file ----

def hashes(out, film='F'):
    rows = [l.split('\t') for l in (out / (film + '.hashes.tsv')).read_text().splitlines()]
    return rows[0], rows[1:]


def test_images_save_does_not_write_a_page_that_is_a_copy_of_the_one_before(tmp_path, capsys):
    res = result_file(tmp_path, {'710': data_url('jpeg', b'PAGE710'), '711': data_url('jpeg', b'PAGE710'),
                                 '712': data_url('jpeg', b'PAGE712')})
    out = tmp_path / 'out'
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 3
    assert sorted(p.name for p in out.glob('*.jpg')) == ['F-0710.jpg', 'F-0712.jpg']
    err = capsys.readouterr().err
    assert 'image 711 is the same file as image 710 (earlier in this run)' in err and 'not marked as read' in err
    head, rows = hashes(out)
    assert head == ['image', 'sha256', 'duplicate_of', 'state']
    assert [(r[0], r[2], r[3]) for r in rows] == [('710', '', 'on disk'), ('711', '710', 'not written'), ('712', '', 'on disk')]


def test_a_page_that_repeats_one_saved_by_an_earlier_run_is_refused_too(tmp_path, capsys):
    out = tmp_path / 'out'
    gf.main(['images-save', result_file(tmp_path, {'1': data_url('jpeg', b'A'), '2': data_url('jpeg', b'B')}),
             '--film', 'F', '--out', str(out)])
    res = result_file(tmp_path, {'3': data_url('jpeg', b'A')})
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 3
    assert not (out / 'F-0003.jpg').exists()
    assert 'image 3 is the same file as image 1 (already in the folder)' in capsys.readouterr().err


def test_a_lower_page_that_repeats_a_saved_higher_one_says_the_saved_one_was_kept(tmp_path, capsys):
    out = tmp_path / 'out'
    gf.main(['images-save', result_file(tmp_path, {'4': data_url('jpeg', b'A')}), '--film', 'F', '--out', str(out)])
    capsys.readouterr()
    res = result_file(tmp_path, {'2': data_url('jpeg', b'A')})
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 3
    err = capsys.readouterr().err
    assert 'image 2 is the same file as image 4 (already in the folder)' in err
    assert 'Image 4 was kept as it is' in err
    assert not (out / 'F-0002.jpg').exists() and (out / 'F-0004.jpg').read_bytes() == b'A'


def test_a_clean_run_writes_the_hash_file_and_exits_0(tmp_path):
    out = tmp_path / 'out'
    assert gf.main(['images-save', result_file(tmp_path, {'1': data_url('jpeg', b'A'), '2': data_url('jpeg', b'B')}),
                    '--film', 'F', '--out', str(out)]) == 0
    _, rows = hashes(out)
    assert [r[2] for r in rows] == ['', ''] and len({r[1] for r in rows}) == 2


def test_the_same_page_saved_again_is_kept_not_called_a_duplicate(tmp_path):
    out = tmp_path / 'out'
    res = result_file(tmp_path, {'1': data_url('jpeg', b'A')})
    gf.main(['images-save', res, '--film', 'F', '--out', str(out)])
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 1
    assert hashes(out)[1][0][2] == ''


def test_images_check_names_copies_already_on_disk(tmp_path, capsys):
    out = tmp_path / 'out'
    out.mkdir()
    for n, body in ((1, b'A'), (2, b'B'), (3, b'B'), (4, b'A')):
        (out / f'F-{n:04d}.jpg').write_bytes(body)
    (out / 'G-0001.jpg').write_bytes(b'A')          # another film in the same folder is not compared
    assert gf.main(['images-check', '--film', 'F', '--out', str(out)]) == 3
    cap = capsys.readouterr()
    rows = [l.split('\t') for l in cap.out.splitlines()[1:]]
    assert [(r[0], r[2]) for r in rows] == [('1', ''), ('2', ''), ('3', '2'), ('4', '1')]
    assert 'image 3 is the same file as image 2' in cap.err and 'image 4 is the same file as image 1' in cap.err
    assert not (out / 'F.hashes.tsv').exists()      # a check writes nothing


def test_images_check_on_distinct_pages_exits_0_and_a_missing_folder_exits_2(tmp_path):
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'F-0001.jpg').write_bytes(b'A')
    (out / 'F-0002.png').write_bytes(b'B')
    assert gf.main(['images-check', '--film', 'F', '--out', str(out)]) == 0
    assert gf.main(['images-check', '--film', 'F', '--out', str(tmp_path / 'none')]) == 2


def test_the_lower_image_number_is_the_original_whatever_the_order_in_the_file(tmp_path):
    out = tmp_path / 'out'
    res = result_file(tmp_path, {'711': data_url('jpeg', b'P'), '710': data_url('jpeg', b'P')})
    assert gf.main(['images-save', res, '--film', 'F', '--out', str(out)]) == 3
    assert [p.name for p in out.glob('*.jpg')] == ['F-0710.jpg']


@pytest.mark.skipif(not NODE, reason='node is not installed')
def test_node_asks_two_identical_views_again_at_another_size_and_skips_a_404(tmp_path, capsys):
    plan = [(200, 'image/jpeg', 3000), (200, 'image/jpeg', 3000), (200, 'image/jpeg', 3000),
            (200, 'image/jpeg', 2500), (404, 'text/html', 10)]
    got = node_images(script_for(tmp_path, capsys), plan, same=True)
    assert got['r']['done'] and got['r']['missing'] == [3]
    assert sorted(got['r']['confirm']) == ['1', '2'] and got['r']['width'] == 1900
    assert got['calls'][2].endswith('/full/1900,/0/default.jpg')


def test_images_save_keeps_twins_that_differ_at_another_size_and_records_absent_views(tmp_path, capsys):
    page = 'data:image/jpeg;base64,' + 'A' * 40
    res, out = tmp_path / 'r.json', tmp_path / 'out'
    res.write_text(json.dumps({'images': {'1': page, '2': page}, 'confirm': {'1': 'x', '2': 'y'}, 'missing': [3],
                               'width': 1900}), encoding='utf-8')
    assert gf.main(['images-save', str(res), '--film', 'F', '--out', str(out)]) == 0
    assert sorted(p.name for p in out.glob('*.jpg')) == ['F-0001.jpg', 'F-0002.jpg']
    assert '3' in capsys.readouterr().err
    assert gf.main(['images-check', '--film', 'F', '--out', str(out)]) is not None
    assert '3\t\t\tno such view' in capsys.readouterr().out
