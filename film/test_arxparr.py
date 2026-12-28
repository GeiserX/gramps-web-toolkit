import csv
import json
from pathlib import Path
import subprocess
import sys

import pytest

import gwt_arxparr as A
import gwt_atlas as Atlas


HOST = 'https://www.arxparrvalencia.org'
CAT = HOST + '/oriola_alacant/dio_parroquias_nou.php?codic=00017'
GALLERY = HOST + '/listado_categoria_nou.php?catpath=zorvalo%2Fprueba&cid=17'
INDEX = HOST + '/oriola_alacant/formulario_nou.php'


def row(**kw):
    values = dict.fromkeys(A.FIELDS, '')
    values.update(diocesis='orihuela-alicante', localidad='Villa Zorvalo', parroquia='Santa Quiréll',
                  tipos='matrimonio', clasificacion='1.1.5-01', rotulo='Libro de matrimonios',
                  fechas='1789-1852', fuente=CAT, cotejado='2026-12-24')
    values.update(kw)
    return [values[key] for key in A.FIELDS]


def catalog(tmp_path, records, header=A.FIELDS):
    path = tmp_path / 'catalogo.tsv'
    with path.open('w', newline='', encoding='utf-8-sig') as out:
        csv.writer(out, delimiter='\t').writerows([header, *records])
    return path


def query(path, *args, parish='Santa-Quirell'):
    return Atlas.main([str(path), '--arxparr', '--parroquia', parish, '--json', *args])


def test_exact_book_evidence_keeps_each_access_and_both_date_labels(tmp_path, capsys):
    path = catalog(tmp_path, [
        row(clasificacion='1.1.5-01'),
        row(clasificacion='1.1.5-02', galeria=GALLERY, imagen_verificada='003r'),
        row(clasificacion='1.1.5-03', indice=INDEX, rotulo_indice='LM 1789-1851', folio_indice='005v'),
    ])
    for year in ('1789', '1852'):
        assert query(path, '--anio', year, '--tipo', 'matrimonis') == 0
        report = json.loads(capsys.readouterr().out)
        assert report['busqueda_de_actas'] is False
        assert [b['acceso'] for b in report['libros']] == ['solo-inventario', 'imagen-abierta', 'solo-indice']
        index_book = report['libros'][2]
        assert index_book['fechas'] == '1789-1852'
        assert index_book['rotulo_indice'] == 'LM 1789-1851'
        assert index_book['indice'] == INDEX and index_book['galeria'] == ''
        assert index_book['folio_indice'] == '005v'
    assert query(path, '--acceso', 'solo-indice') == 0
    assert [b['clasificacion'] for b in json.loads(capsys.readouterr().out)['libros']] == ['1.1.5-03']
    assert query(path, '--anio', '1853') == 1
    assert json.loads(capsys.readouterr().out)['libros'] == []


def test_year_typo_and_disjoint_years_do_not_turn_into_coverage(tmp_path, capsys):
    path = catalog(tmp_path, [row(fechas='1879-1176'), row(clasificacion='2.1', fechas='1778 y 1890')])
    assert query(path, '--anio', '1789') == 1
    r = json.loads(capsys.readouterr().out)
    assert not r['busqueda_de_actas'] and not r['libros']
    assert [b['fechas'] for b in r['fechas_sin_confirmar']] == ['1879-1176', '1778 y 1890']


def test_homonyms_need_place_even_if_year_only_fits_one_book(tmp_path, capsys):
    valencia = HOST + '/listado_categoria_nou.php?catpath=brineda/prueba&cid=18'
    path = catalog(tmp_path, [row(), row(diocesis='valencia', localidad='Villa Brineda', fechas='1810',
                   fuente=valencia, galeria=valencia, imagen_verificada='6')])
    assert query(path, '--anio', '1800') == 2
    out, err = capsys.readouterr()
    assert out == '' and 'parroquia ambigua' in err
    assert query(path, '--localidad', 'villa zorvalo', '--diocesis', 'orihuela-alicante') == 0
    assert len(json.loads(capsys.readouterr().out)['libros']) == 1
    assert query(path, parish='Quirell') == 1


@pytest.mark.parametrize('invalid', [
    {'fuente': 'https://www.arxparrvalencia.org.ejemplo.invalid/oriola_alacant/dio_parroquias_nou.php?codic=17'},
    {'fuente': HOST + '/oriola_alacant/dio_parroquias_nou.php?codic=17&codic=18'},
    {'fuente': HOST + '/oriola_alacant/dio_parroquias_nou.php?codic=17&apellido=Zorvalo'},
    {'fuente': HOST + '/oriola_alacant/dio_parroquias_nou.php?codic=17&submit=buscar%0A'},
    {'indice': INDEX + '?apellido=Zorvalo', 'rotulo_indice': 'LM 1789-1851', 'folio_indice': '003r'},
    {'indice': HOST + '/estadisticas_parroquias.php', 'rotulo_indice': 'LM 1789-1851', 'folio_indice': '003r'},
    {'indice': INDEX, 'rotulo_indice': 'LM 1789-1851'},
    {'folio_indice': '003r'},
    {'galeria': GALLERY},
    {'imagen_verificada': '5'},
    {'fuente': GALLERY},
    {'galeria': HOST + '/listados_categorias_nou.php', 'imagen_verificada': '5'},
    {'galeria': GALLERY, 'imagen_verificada': 'se supone'},
    {'clasificacion': '---'},
    {'cotejado': '2026-02-31'},
    {'tipos': 'matrimonio,matrimonios'},
])
def test_invalid_second_row_fails_before_printing_a_first_match(tmp_path, capsys, invalid):
    invalid_row = {'clasificacion': '1.1.5-02', 'localidad': 'Otra villa'} | invalid
    path = catalog(tmp_path, [row(), row(**invalid_row)])
    assert query(path) == 2
    out, err = capsys.readouterr()
    assert out == '' and 'línea 3' in err
    assert 'apellido=' not in err


def test_duplicates_and_ambiguous_headers_are_not_partial(tmp_path, capsys):
    path = catalog(tmp_path, [row(), row(signatura='Otra')])
    assert query(path) == 2
    out, err = capsys.readouterr()
    assert out == '' and 'repetida' in err
    path = catalog(tmp_path, [row()], header=A.FIELDS[:-1] + ('fuente',))
    assert query(path) == 2
    out, err = capsys.readouterr()
    assert out == '' and 'cabecera' in err


def test_builtin_wires_checkout_cli_and_shows_partial_sample():
    wrapper = Path(__file__).with_name('gwt-atlas')
    p = subprocess.run([sys.executable, str(wrapper.with_name('gwt_atlas.py')), 'builtin:arxparr', '--arxparr',
                        '--parroquia', 'Alzira', '--anio', '1817', '--json'], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    r = json.loads(p.stdout)
    assert r['muestra'] and len(r['libros']) == 1
    assert r['libros'][0]['acceso'] == 'imagen-abierta'
    assert r['libros'][0]['galeria'].startswith(HOST + '/')


def test_text_output_does_not_count_catalogue_as_an_act(tmp_path, capsys):
    path = catalog(tmp_path, [row()])
    base = [str(path), '--arxparr', '--parroquia', 'Santa Quirell']
    assert Atlas.main(base) == 0
    assert '\tsolo-inventario\t' + CAT in capsys.readouterr().out
    assert Atlas.main(base + ['--tipo', 'bautismo']) == 1
    out, err = capsys.readouterr()
    assert out == '' and 'that is not a negative answer about the acts' in err
