import json

import pytest

import gwt_cite
import gwt_film
import gwt_fulltext as ft

ARK = '3:1:DEMO-AAAA'


def run(capsys, main, *args):
    code = main([str(a) for a in args])
    return code, capsys.readouterr().out


def test_parecido_lists_only_the_differences(tmp_path, capsys):
    a, b = tmp_path / 'a.txt', tmp_path / 'b.txt'
    a.write_text('Hijo de Benito Demoz y de Ana, veci-\nnos de Demovilla', encoding='utf-8')
    b.write_text('hijo de Antonio Demoz y de Ana vecinos de Demovilla', encoding='utf-8')
    assert run(capsys, ft.main, 'parecido', a, b) == (1, 'distinto\tBenito\tAntonio\tHijo de\n')
    assert run(capsys, ft.main, 'parecido', a, a) == (0, '')


def test_bloqueo_marks_the_ledger_rows_suspect(tmp_path, capsys):
    gwt_ledger = ft._sibling('ledger', 'gwt_ledger')
    calls = tmp_path / 'calls.tsv'
    rows = [f'2026-01-05T10:00:{i:02d}\tdemo{i}\t{1 if i < 5 else 0}' for i in range(7)]
    calls.write_text('time\tquery\thits\n' + '\n'.join(rows) + '\n', encoding='utf-8')
    book = str(tmp_path / 'ledger.tsv')
    for q in ('demo6', 'otro'):
        gwt_ledger.add_row(book, {'person_key': 'demo', 'source': 'x', 'query': q, 'date': '2026-01-05',
                                  'result': 'none', 'control': 'run-demo'})
    code, out = run(capsys, ft.main, 'bloqueo', calls, '--ledger', book)
    assert code == 1 and 'demo5' in out and 'demo6' in out and 'demo4' not in out
    live = {r['query']: r['result'] for r in gwt_ledger.live(gwt_ledger.read_rows(book))}
    assert live == {'demo6': 'suspect', 'otro': 'none'}


def test_indice_renglon_names_the_convention(capsys):
    code, out = run(capsys, ft.main, 'indice-renglon', '--anchor', '1:10', '--anchor', '101:15', '--entrada', 61)
    assert (code, out) == (0, 'imagen 13\tconvencion renglon\t20.0 por imagen\n')
    assert 'convencion folio' in run(capsys, ft.main, 'indice-renglon', '--anchor', '1:10', '--anchor', '11:20',
                                     '--entrada', 5)[1]
    assert run(capsys, ft.main, 'indice-renglon', '--anchor', '1:10', '--anchor', '9:2', '--entrada', 5)[0] == 2


def test_nombres_warns_of_dangerous_lookalikes(tmp_path, capsys):
    people = [{'primary_name': {'first_name': 'Demo', 'surname_list': [{'surname': s}]}}
              for s in ('Naval', 'Baster', 'Ruiz')]
    dump = tmp_path / 'dump.json'
    dump.write_text(json.dumps({'people': people, 'families': []}), encoding='utf-8')
    code, out = run(capsys, ft.main, 'nombres', dump, '--name', 'Nadal', '--name', 'Bastar')
    assert code == 1 and 'se parece a Naval' in out and 'se parece a Baster' in out and 'Ruiz' not in out
    assert run(capsys, ft.main, 'nombres', dump, '--name', 'Ruiz')[0] == 0


def test_fsview_checks_the_arkmap_and_names_the_volume(tmp_path, capsys):
    amap, books = tmp_path / 'map.tsv', tmp_path / 'tomos.tsv'
    amap.write_text(f'image\tref\n12\t{ARK}\n', encoding='utf-8')
    books.write_text('film\tfirst\tlast\ttomo\twaypoint\nDEMO\t1\t50\tT1\tWP-DEMO\n', encoding='utf-8')
    code, out = run(capsys, gwt_film.main, 'fsview', '--ark', 'ark:/61903/' + ARK, '--image', 12, '--map', amap,
                    '--tomos', books, '--film', 'DEMO')
    assert code == 0 and f'{ARK}?i=11' in out and 'tomo T1\twaypoint WP-DEMO' in out
    assert run(capsys, gwt_film.main, 'fsview', '--ark', ARK, '--image', 13, '--map', amap)[0] == 1
    assert run(capsys, gwt_film.main, 'fsview', '--ark', ARK, '--image', 12)[0] == 1


def test_folio_map_is_shared_and_refuses_a_contradiction(tmp_path, capsys):
    base = ['folio', '--sheet', tmp_path / 'folios.tsv', '--book', 'DEMO']
    add = base + ['--side', 'v', '--reader', 'ana']
    assert run(capsys, gwt_film.main, *add, '--image', 5, '--folio', 3)[0] == 0
    assert run(capsys, gwt_film.main, *add, '--image', 7, '--folio', 5)[0] == 0
    assert run(capsys, gwt_film.main, *base, '--image', 6) == (0, '4v 5r\n')
    assert run(capsys, gwt_film.main, *add, '--image', 5, '--folio', 9)[0] == 1
    assert run(capsys, gwt_film.main, *add, '--image', 5, '--folio', 9, '--correct')[0] == 0


def test_cite_resolves_a_gramps_citation(tmp_path, capsys):
    cite, amap = tmp_path / 'c.json', tmp_path / 'map.tsv'
    cite.write_text(json.dumps({'page': f'ark:/61903/{ARK}, imagen 12, xywh=1,2,30,40, zoom 2'}), encoding='utf-8')
    amap.write_text(f'image\tref\n12\t{ARK}\n', encoding='utf-8')
    code, out = run(capsys, gwt_cite.main, 'fs', '--citation', cite, '--map', amap)
    assert code == 0 and 'region 1,2,30,40, zoom 2' in out and out.strip().endswith(f'{ARK}?i=11')
    assert run(capsys, gwt_cite.main, 'fs', '--page', f'{ARK} imagen 13', '--map', amap)[0] == 1
    assert run(capsys, gwt_cite.main, 'fs', '--page', 'sin ark')[0] == 2


def test_fsview_says_no_when_the_map_gives_another_ark(tmp_path, capsys):
    amap = tmp_path / 'map.tsv'
    amap.write_text('image\tref\n12\t3:1:DEMO-BBBB\n', encoding='utf-8')
    code, out = run(capsys, gwt_film.main, 'fsview', '--ark', ARK, '--image', 12, '--map', amap)
    assert code == 1 and 'does NOT match' in out


def test_fsview_does_not_take_a_volume_of_another_film(tmp_path, capsys):
    amap, books = tmp_path / 'map.tsv', tmp_path / 'tomos.tsv'
    amap.write_text(f'image\tref\n12\t{ARK}\n', encoding='utf-8')
    books.write_text('film\tfirst\tlast\ttomo\twaypoint\nOTRO\t1\t50\tT9\tWP-OTRO\n', encoding='utf-8')
    code, out = run(capsys, gwt_film.main, 'fsview', '--ark', ARK, '--image', 12, '--map', amap,
                    '--tomos', books, '--film', 'DEMO')
    assert code == 1 and 'unknown volume' in out and 'T9' not in out


def test_cite_refuses_image_zero():
    # una cita que dice "imagen 0" no resuelve a ninguna vista: el visor cuenta desde 1
    with pytest.raises(ValueError):
        gwt_cite.reference(f'{ARK} imagen 0')


def test_silent_blocks_go_on_after_the_burst_and_stop_at_a_hit():
    import datetime as dt
    t0 = dt.datetime(2026, 1, 5, 10, 0, 0)
    at = lambda s: t0 + dt.timedelta(seconds=s)  # noqa: E731
    calls = [(at(s), f'q{s}', 0) for s in (0, 10, 20, 30, 40, 50)]   # la rafaga de respuestas vacias
    calls += [(at(200), 'q200', 0)]                                   # sigue dentro del enfriamiento
    calls += [(at(210), 'q210', 3)]                                   # una respuesta de verdad
    calls += [(at(230), 'q230', 0)]                                   # sola, despues del acierto: no es bloqueo
    assert [q for _, q in ft.silent_blocks(calls)] == ['q50', 'q200']
