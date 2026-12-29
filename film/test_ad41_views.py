import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import test_gwt_ad41 as t
from test_gwt_ad41 import a


def test_views_lists_every_view_and_says_why_one_is_left_out():
    doc = t.synthetic_bound_book()
    doc['sequences'][0]['canvases'][1]['ligeoRestrictedAccess'] = True
    pages = a.parse_manifest(json.dumps(doc).encode(), t.MANIFEST)
    rows = a.view_list(pages, t.MANIFEST)
    assert [r['vista'] for r in rows] == [1, 2, 3]
    assert rows[0]['imagen'].endswith('SYNTHETIC_0001.JPG/full/full/0/default.jpg') and rows[0]['rotulo'] == 'Cubierta'
    assert 'no_disponible' in rows[1] and 'imagen' not in rows[1]


def run(*argv):
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = a.main(['caja', *argv])
    return code, out.getvalue().strip(), err.getvalue()


def test_a_screen_box_becomes_image_pixels_on_both_axes():
    assert run('--caja', '100,150,200,100', '--pantalla', '0,50,900,600', '--tamano', '2700x1800') == (
        0, '300,300,600,300', '')


def test_the_box_is_clipped_and_uneven_scales_are_warned():
    code, out, err = run('--caja', '800,0,200,100', '--pantalla', '0,0,900,500', '--tamano', '2700x1800')
    assert (code, out) == (0, '2400,0,300,360') and 'do not match' in err
    assert run('--caja', '950,0,10,10', '--pantalla', '0,0,900,600', '--tamano', '2700x1800')[0] == 2
