"""Tests for gwt-blog: every fixture is an invented find in an invented register."""
import json

import pytest

import gwt_blog as B


def sheet():
    return {
        'titulo': 'Los Erbau de Villafalsa',
        'buscaba': 'el bautismo de un tal Pedro Erbau hacia 1710',
        'leido': [
            {'signatura': 'E-depot 999', 'libro': 'bautismos 1700-1720', 'imagenes': '40-52', 'ark': 'zzzz1111zzzz'},
        ],
        'descubierto': [
            {'id': 'L1', 'texto': 'El acta nombra a Pedro, hijo de Juan Erbau y de María Sola.',
             'tipo': 'bautismo', 'fecha': '12-03-1711', 'signatura': 'E-depot 999',
             'libro': 'bautismos 1700-1720', 'imagen': 47, 'ark': 'zzzz1111zzzz',
             'recorte': 'l1.png', 'leyenda': 'Bautismo de Pedro Erbau, 1711', 'nivel': 'alta',
             'personas': [{'nombre': 'Pedro Erbau', 'fecha': '1711'}]},
            {'id': 'L2', 'texto': 'Tres años después se bautiza una hermana, Ana.',
             'tipo': 'bautismo', 'fecha': '02-07-1714', 'signatura': 'E-depot 999',
             'libro': 'bautismos 1700-1720', 'imagen': 51, 'ark': 'zzzz1111zzzz',
             'recorte': 'l2.png', 'leyenda': 'Bautismo de Ana Erbau, 1714', 'nivel': 'media',
             'personas': [{'nombre': 'Ana Erbau', 'fecha': '1714'}]},
        ],
    }


@pytest.fixture
def workdir(tmp_path):
    crops = tmp_path / 'recortes'
    crops.mkdir()
    (crops / 'l1.png').write_bytes(b'\x89PNG falso')
    (crops / 'l2.png').write_bytes(b'\x89PNG falso')
    ficha = tmp_path / 'hallazgo.json'
    ficha.write_text(json.dumps(sheet()), encoding='utf-8')
    return tmp_path


def run_borrador(workdir, *extra):
    return B.main(['borrador', '--ficha', str(workdir / 'hallazgo.json'),
                   '--recortes', str(workdir / 'recortes'),
                   '--salida', str(workdir / 'borrador.md'), *extra])


def test_borrador_ok(workdir):
    assert run_borrador(workdir) == 0
    text = (workdir / 'borrador.md').read_text(encoding='utf-8')
    assert 'BORRADOR' in text
    assert '## Qué se buscaba' in text and '## Qué se leyó' in text and '## Qué se descubrió' in text
    assert '![Bautismo de Pedro Erbau, 1711](recortes/l1.png)' in text
    assert 'imagen 47, ark zzzz1111zzzz. <!-- lectura:L1 -->' in text
    assert 'Nivel de lectura: alta.' in text
    assert 'E-depot 999, bautismos 1700-1720, imágenes 40-52' in text


def test_falta_nivel(workdir):
    roto = sheet()
    del roto['descubierto'][0]['nivel']
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_nivel_invalido(workdir):
    roto = sheet()
    roto['descubierto'][0]['nivel'] = 'segura'
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_texto_libre_con_fecha_tardia(workdir):
    roto = sheet()
    roto['descubierto'][0]['texto'] = 'El acta, copiada en 1923, nombra a Pedro.'
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_buscaba_con_fecha_tardia(workdir):
    roto = sheet()
    roto['buscaba'] = 'un tal Pedro Erbau hacia 1910'
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_indice_ok(workdir):
    con_indice = sheet()
    con_indice['indice'] = {'texto': 'El índice del libro lo da como Juan, no como Pedro.',
                            'leyenda': 'Entrada del índice', 'signatura': 'E-depot 999',
                            'libro': 'bautismos 1700-1720', 'imagen': 3, 'ark': 'zzzz1111zzzz',
                            'recorte': 'indice.png'}
    (workdir / 'recortes' / 'indice.png').write_bytes(b'\x89PNG falso')
    (workdir / 'hallazgo.json').write_text(json.dumps(con_indice), encoding='utf-8')
    assert run_borrador(workdir) == 0
    text = (workdir / 'borrador.md').read_text(encoding='utf-8')
    assert '## El índice' in text and '![Entrada del índice](recortes/indice.png)' in text
    assert '<!-- lectura:indice -->' in text
    assert run_revisar(workdir) == 0


def test_indice_sin_recorte(workdir):
    con_indice = sheet()
    con_indice['indice'] = {'texto': 'El índice del libro lo da como Juan.',
                            'leyenda': 'Entrada del índice', 'signatura': 'E-depot 999',
                            'libro': 'bautismos 1700-1720', 'imagen': 3, 'ark': 'zzzz1111zzzz',
                            'recorte': 'indice.png'}
    (workdir / 'hallazgo.json').write_text(json.dumps(con_indice), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_revisar_indice_sin_imagen(workdir):
    test_indice_ok(workdir)
    path = workdir / 'borrador.md'
    text = path.read_text(encoding='utf-8')
    path.write_text(text.replace('![Entrada del índice](recortes/indice.png)\n\n', ''),
                    encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_revisar_texto_editado_con_fecha_tardia(workdir):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    path.write_text(path.read_text(encoding='utf-8') + '\nNota añadida en 1925.\n', encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_falta_recorte(workdir):
    (workdir / 'recortes' / 'l2.png').unlink()
    assert run_borrador(workdir) == 1
    assert not (workdir / 'borrador.md').exists()


def test_falta_ark(workdir):
    roto = sheet()
    roto['descubierto'][0]['ark'] = ''
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_persona_posterior_al_umbral(workdir):
    roto = sheet()
    roto['descubierto'][0]['personas'] = [{'nombre': 'Pedro Erbau', 'fecha': '1923'}]
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_fecha_de_lectura_posterior_al_umbral(workdir):
    roto = sheet()
    roto['descubierto'][1]['fecha'] = '02-07-1914'
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def test_umbral_configurable(workdir):
    roto = sheet()
    roto['descubierto'][1]['fecha'] = '02-07-1914'
    roto['descubierto'][1]['personas'] = [{'nombre': 'Ana Erbau', 'fecha': '1914'}]
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir, '--umbral', '1920') == 0


def test_persona_viva(workdir):
    vivos = workdir / 'vivos.txt'
    vivos.write_text('pédro  ERBAU\n', encoding='utf-8')
    assert run_borrador(workdir, '--vivos', str(vivos)) == 1


def test_json_roto(workdir):
    (workdir / 'hallazgo.json').write_text('{esto no es json', encoding='utf-8')
    assert run_borrador(workdir) == 2


def test_falta_bloque(workdir):
    roto = sheet()
    del roto['descubierto']
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 2


def test_directorio_recortes_ausente(tmp_path):
    ficha = tmp_path / 'hallazgo.json'
    ficha.write_text(json.dumps(sheet()), encoding='utf-8')
    assert B.main(['borrador', '--ficha', str(ficha), '--recortes', str(tmp_path / 'no-hay'),
                   '--salida', str(tmp_path / 'borrador.md')]) == 1


def test_ids_repetidos(workdir):
    roto = sheet()
    roto['descubierto'][1]['id'] = 'L1'
    (workdir / 'hallazgo.json').write_text(json.dumps(roto), encoding='utf-8')
    assert run_borrador(workdir) == 1


def run_revisar(workdir, *extra):
    return B.main(['revisar', '--ficha', str(workdir / 'hallazgo.json'),
                   '--recortes', str(workdir / 'recortes'),
                   str(workdir / 'borrador.md'), *extra])


def test_revisar_ok(workdir):
    assert run_borrador(workdir) == 0
    assert run_revisar(workdir) == 0


def test_revisar_sin_recorte_en_el_texto(workdir):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    text = path.read_text(encoding='utf-8')
    path.write_text(text.replace('![Bautismo de Ana Erbau, 1714](recortes/l2.png)\n\n', ''),
                    encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_revisar_marca_desconocida(workdir):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    path.write_text(path.read_text(encoding='utf-8') + '\n<!-- lectura:L9 -->\n', encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_revisar_borrador_ausente(workdir):
    assert run_revisar(workdir) == 2


def test_fold_quita_acentos_y_case():
    assert B.fold('  Pédro   ERBAU ') == 'pedro erbau'


def test_years_in():
    assert B.years_in('12-03-1711 y nota de 1810') == {1711, 1810}
    assert B.years_in('sin año') == set()
