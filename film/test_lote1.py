"""Backlog 68 and 84. Arks, communes and ids are invented."""
import json

import gwt_ad37
import gwt_ad41


def test_ad41_url_pads_unit_to_three_and_view_to_four(capsys):
    assert gwt_ad41.main(['url', '--comuna', 'EXAMPLEVILLE', '--cote', 'DEMO-900/6', '--vue', '10']) == 0
    assert capsys.readouterr().out.strip() == (
        'https://www.archives41.fr/iiif/FRAD041_E_DEPOT/EXAMPLEVILLE/FRAD041_E_DEPOT_900_006/'
        'FRAD041_E_DEPOT_900_006_0010.JPG')  # the e-depot serves .JPG, the greffe .jpg
    assert gwt_ad41.main(['url', '--fondo', '4e', '--comuna', 'X', '--cote', 'DEMO-12/34', '--vue', '1']) == 0
    assert '/FRAD041_REGPAROI/X/FRAD041_4_E_012_034/FRAD041_4_E_012_034_0001.jpg' in capsys.readouterr().out


def test_ad41_url_can_give_the_whole_iiif_request_from_the_cote_alone(capsys):
    # la vista se abre desde la cota, sin ark ni catalogo ni navegador
    assert gwt_ad41.main(['url', '--iiif', '--comuna', 'EXAMPLEVILLE', '--cote', 'DEMO-900/6', '--vue', '10']) == 0
    assert capsys.readouterr().out.strip() == (
        'https://www.archives41.fr/iiif/FRAD041_E_DEPOT/EXAMPLEVILLE/FRAD041_E_DEPOT_900_006/'
        'FRAD041_E_DEPOT_900_006_0010.JPG/full/max/0/default.jpg')
    assert gwt_ad41.main(['url', '--iiif', '--fondo', '4e', '--comuna', 'X', '--cote', 'DEMO-12/34', '--vue', '1']) == 0
    assert capsys.readouterr().out.strip().endswith('FRAD041_4_E_012_034_0001.jpg/full/max/0/default.jpg')


def test_ad41_url_refuses_what_is_not_a_cote(capsys):
    assert gwt_ad41.main(['url', '--comuna', '../x', '--cote', 'DEMO-900/6', '--vue', '1']) == 2


def test_viewer_view_n_is_api_index_n_minus_one(tmp_path, capsys):
    ids = [f'00000000-0000-0000-0000-{i:012d}' for i in range(17)]
    base = tmp_path / 'base.json'
    base.write_text(json.dumps({'counts': {'media': 17}, 'media': [{'uuid': u} for u in ids[:15]]}))
    rest = tmp_path / 'rest.json'
    rest.write_text(json.dumps({str(i): {'uuid': ids[i]} for i in (15, 16)}))
    for vue in (8, 17):
        assert gwt_ad37.main(['vue', '--ark', 'abc123xyz456', '--vue', str(vue),
                              '--base', str(base), '--rest', str(rest)]) == 0
        assert f'api_index\t{vue - 1}\nuuid\t{ids[vue - 1]}' in capsys.readouterr().out
    assert gwt_ad37.main(['vue', '--ark', 'abc123xyz456', '--vue', '18', '--base', str(base)]) == 1


def test_ad41_url_builds_the_5mi_series_from_the_cote_alone(capsys):
    # la serie 5 MI va por la Image API v2 con la carpeta de la cota pegada y la anchura pedida: es la direccion
    # que el propio manifest del rollo da como servicio de cada canvas, y la que contesta 200
    assert gwt_ad41.main(['url', '--fondo', '5mi', '--cote', 'DEMO-298_R096', '--vue', '1']) == 0
    assert capsys.readouterr().out.strip() == (
        'https://www.archives41.fr/iiif/FRAD041_5_MI/5MI298R96/'
        'FRAD041_5_MI_298_R096_0001.jpg')
    assert gwt_ad41.main(['url', '--fondo', '5mi', '--iiif', '--cote', 'DEMO-298_R096', '--vue', '12']) == 0
    assert capsys.readouterr().out.strip().endswith('FRAD041_5_MI_298_R096_0012.jpg/full/1600,/0/default.jpg')


def test_ad41_5mi_needs_a_cote_of_its_own_shape(capsys):
    assert gwt_ad41.main(['url', '--fondo', '5mi', '--cote', 'DEMO-900/6', '--vue', '1']) == 2
    assert 'NNN_RNNN' in capsys.readouterr().err
