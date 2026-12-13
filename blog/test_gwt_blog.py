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


def save(workdir, data):
    (workdir / 'hallazgo.json').write_text(json.dumps(data), encoding='utf-8')


@pytest.mark.parametrize('field', ['titulo', 'libro', 'tipo'])
def test_dates_in_other_rendered_fields_block_creation(workdir, field):
    data = sheet()
    target = {'titulo': data, 'libro': data['leido'][0], 'tipo': data['descubierto'][0]}[field]
    target[field] = 'Informe de ２１００'
    save(workdir, data)
    assert B.problems(data, workdir / 'recortes', set(), 1900)
    assert run_borrador(workdir) == 1
    assert not (workdir / 'borrador.md').exists()


@pytest.mark.parametrize('people', [None, [None], [{}], [{'nombre': 'Example'}]])
def test_malformed_people_block_creation(workdir, people):
    data = sheet()
    data['descubierto'][0]['personas'] = people
    save(workdir, data)
    assert run_borrador(workdir) == 1


@pytest.mark.parametrize('field', ['personas', 'titulo', 'edit'])
def test_living_list_applies_to_prose_and_diagnostics_omit_names(workdir, capsys, field):
    living = workdir / 'living.txt'
    living.write_text('Ficticia Ejemplo', encoding='utf-8')
    data = sheet()
    if field == 'edit':
        assert run_borrador(workdir) == 0
        with (workdir / 'borrador.md').open('a', encoding='utf-8') as draft:
            draft.write('Fictícia **Ejemplo**.')
        assert run_revisar(workdir, '--vivos', str(living)) == 1
    else:
        if field == 'personas':
            data['descubierto'][0]['personas'] = [{'nombre': 'Fictícia Ejemplo', 'fecha': '1700'}]
        else:
            data['titulo'] = 'Historia de Fictícia Ejemplo'
        save(workdir, data)
        assert run_borrador(workdir, '--vivos', str(living)) == 1
    assert 'Ejemplo' not in capsys.readouterr().err


@pytest.mark.parametrize('name', ['../outside.png', 'link.png'])
def test_crop_must_be_in_crops_directory(workdir, name):
    outside = workdir / 'outside.png'
    outside.write_bytes(b'example')
    (workdir / 'recortes' / 'link.png').symlink_to(outside)
    data = sheet()
    data['descubierto'][0]['recorte'] = name
    save(workdir, data)
    assert run_borrador(workdir) == 1


@pytest.mark.parametrize('rid', ['indice', 'a b', [], 'x-->'])
def test_invalid_or_reserved_id(workdir, rid):
    data = sheet()
    data['descubierto'][0]['id'] = rid
    save(workdir, data)
    assert run_borrador(workdir) == 1


@pytest.mark.parametrize('removed', [B.BANNER, '<!-- lectura:L1 -->', '![Bautismo de Pedro Erbau, 1711]'])
def test_banner_marker_and_image_are_required_even_if_filename_remains(workdir, removed):
    assert run_borrador(workdir) == 0
    draft = workdir / 'borrador.md'
    draft.write_text(draft.read_text(encoding='utf-8').replace(removed, ''), encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_crop_links_follow_actual_draft_and_crop_paths(workdir):
    crops = workdir / 'crop files'
    (workdir / 'recortes').rename(crops)
    dest = workdir / 'drafts' / 'story.md'
    dest.parent.mkdir()
    args = ['--ficha', str(workdir / 'hallazgo.json'), '--recortes', str(crops)]
    assert B.main(['borrador', *args, '--salida', str(dest)]) == 0
    assert '](../crop%20files/l1.png)' in dest.read_text(encoding='utf-8')
    assert B.main(['revisar', *args, str(dest)]) == 0


def test_reordered_crops_are_not_evidence_for_other_readings(workdir):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    text = path.read_text(encoding='utf-8')
    path.write_text(text.replace('l1.png', 'temp.png').replace('l2.png', 'l1.png')
                    .replace('temp.png', 'l2.png'), encoding='utf-8')
    assert run_revisar(workdir) == 1


def test_duplicate_sheet_fields_do_not_hide_a_date(workdir):
    path = workdir / 'hallazgo.json'
    text = path.read_text(encoding='utf-8')
    path.write_text('{"titulo": "2100", ' + text[1:], encoding='utf-8')
    assert run_borrador(workdir) == 2
    assert not (workdir / 'borrador.md').exists()


@pytest.mark.parametrize(('key', 'value'), [('nombre', 'Persona 2100'), ('fecha', '1711 Familiar Ficticio')])
def test_person_fields_get_both_privacy_checks(workdir, key, value):
    data = sheet()
    data['descubierto'][0]['personas'][0][key] = value
    save(workdir, data)
    living = workdir / 'living.txt'
    living.write_text('Familiar Ficticio', encoding='utf-8')
    assert run_borrador(workdir, '--vivos', str(living)) == 1


def test_duplicate_markers_block_review(workdir):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    with path.open('a', encoding='utf-8') as stream:
        stream.write('\n![Crop](recortes/l1.png)\n<!-- lectura:L1 -->\n')
    assert run_revisar(workdir) == 1


@pytest.mark.parametrize('spelling', ['Ficticia&nbsp;Ejemplo', 'Ficticia&#32;Ejemplo', 'Ficticia Ejemplo'])
def test_character_references_do_not_hide_a_living_name(workdir, spelling):
    living = workdir / 'living.txt'
    living.write_text('Ficticia Ejemplo', encoding='utf-8')
    assert run_borrador(workdir) == 0
    with (workdir / 'borrador.md').open('a', encoding='utf-8') as draft:
        draft.write(f'\n{spelling}\n')
    assert run_revisar(workdir, '--vivos', str(living)) == 1


@pytest.mark.parametrize('spelling', ['[Ficticia](#persona) Ejemplo', '[Ficticia][r] Ejemplo'])
def test_a_link_target_does_not_hide_a_living_name(workdir, spelling):
    living = workdir / 'living.txt'
    living.write_text('Ficticia Ejemplo', encoding='utf-8')
    assert run_borrador(workdir) == 0
    with (workdir / 'borrador.md').open('a', encoding='utf-8') as draft:
        draft.write(f'\n{spelling}\n')
    assert run_revisar(workdir, '--vivos', str(living)) == 1


@pytest.mark.parametrize('note, code', [('19&#50;3', 1), ('1923', 1), ('18&#57;0', 0)])
def test_character_references_do_not_hide_a_late_year(workdir, note, code):
    assert run_borrador(workdir) == 0
    with (workdir / 'borrador.md').open('a', encoding='utf-8') as draft:
        draft.write(f'\nNota de {note}.\n')
    assert run_revisar(workdir) == code


@pytest.mark.parametrize('fence', ['```', '~~~~'])
def test_a_fenced_crop_line_is_not_a_crop(workdir, fence):
    assert run_borrador(workdir) == 0
    path = workdir / 'borrador.md'
    line = '![Bautismo de Pedro Erbau, 1711](recortes/l1.png)\n'
    path.write_text(path.read_text(encoding='utf-8').replace(line, f'{fence}\n{line}{fence}\n'), encoding='utf-8')
    assert run_revisar(workdir) == 1
    path.write_text(path.read_text(encoding='utf-8').replace(f'{fence}\n{line}{fence}\n', f'{fence}\nx\n{fence}\n{line}'),
                    encoding='utf-8')
    assert run_revisar(workdir) == 0


@pytest.mark.parametrize('command', ['borrador', 'revisar'])
def test_a_crop_name_the_filesystem_refuses_is_a_fatal_error(workdir, command):
    data = sheet()
    data['descubierto'][0]['recorte'] = 'x' * 300 + '.png'
    save(workdir, data)
    run = run_borrador if command == 'borrador' else run_revisar
    assert run(workdir) == 2


def test_unencodable_text_keeps_the_old_draft(workdir):
    path = workdir / 'borrador.md'
    path.write_text('borrador anterior', encoding='utf-8')
    data = sheet()
    data['titulo'] = 'Los Erbau \ud800'
    (workdir / 'hallazgo.json').write_text(json.dumps(data), encoding='utf-8')
    assert run_borrador(workdir) == 2
    assert path.read_text(encoding='utf-8') == 'borrador anterior'
