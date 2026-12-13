import contextlib, csv, io, json, os, tempfile
import gwt_fsrestrict as F

HEADER = ('pueblo,parroquia,catalogo_fs,tipo_libro,anos,pelicula,dgs,ubicacion_fisica,acceso,'
          'tipo_restriccion,comprobado_fecha\n')
ROWS = [
    'Villaverde,San Julian,koha:1,Bautismos,1683-1781,111,222,FS Library B1,restringido,solo microfilm en Salt Lake,2026-12-05',
    'Villaverde,San Julian,koha:1,Bautismos,1781-1863 (con lagunas),112,223,Granite Mountain,abierto (indice e imagen),,2026-12-05',
    'Villaverde,San Julian,koha:1,Matrimonios,1701-1923,113,224,FS Library B1,restringido,solo microfilm en Salt Lake,2026-12-05',
    'Villaverde,San Julian,koha:1,Confirmaciones,1767-1866 y 1893-1955,114,225,FS Library B1,restringido,solo microfilm,2026-12-05',
    'Alqueria,Nuestra Senora,koha:2,Defunciones,1884-1974,115,226,Granite Mountain,sin comprobar (probable abierto),,2026-12-05',
    'Alqueria,Nuestra Senora,koha:2,Matrimonios (desordenados),1852-1983,116,227,FS Library B1,restringido,solo microfilm,2026-12-05',
]


def write(rows=None, header=HEADER):
    rows = ROWS if rows is None else rows
    p = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header + '\n'.join(rows) + '\n')
    return p


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = F.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def test_a_restricted_book_in_the_needed_year_exits_1():
    code, out, _ = run('--registro', write(), '--pueblo', 'Villaverde', '--tipo', 'Bautismos', '--year', '1750')
    assert code == 1 and 'RESTRICTED' in out and 'Salt Lake' in out


def test_an_open_book_in_the_needed_year_exits_0():
    code, out, _ = run('--registro', write(), '--pueblo', 'Villaverde', '--tipo', 'Bautismos', '--year', '1800')
    assert code == 0 and 'OPEN' in out


def test_the_year_must_fall_inside_a_range():
    code, out, _ = run('--registro', write(), '--pueblo', 'Villaverde', '--tipo', 'Bautismos', '--year', '1670')
    assert code == 0 and out == ''


def test_a_second_range_after_an_y_counts():
    code, out, _ = run('--registro', write(), '--pueblo', 'Villaverde', '--tipo', 'Confirmaciones', '--year', '1900')
    assert code == 1 and 'Confirmaciones' in out
    code, out, _ = run('--registro', write(), '--pueblo', 'Villaverde', '--tipo', 'Confirmaciones', '--year', '1880')
    assert code == 0 and out == ''


def test_accents_and_case_do_not_matter_in_the_town():
    code, _, _ = run('--registro', write(), '--pueblo', 'villaverde', '--tipo', 'bautismos', '--year', '1750')
    assert code == 1


def test_the_kind_matches_its_start_only():
    _, out, _ = run('--registro', write(), '--tipo', 'Matrimonios', '--pueblo', 'Alqueria')
    assert 'desordenados' in out
    _, out, _ = run('--registro', write(), '--tipo', 'Bautismos')
    assert 'Matrimonios' not in out


def test_an_unchecked_row_is_unknown_not_restricted():
    code, out, _ = run('--registro', write(), '--pueblo', 'Alqueria', '--tipo', 'Defunciones')
    assert code == 0 and 'UNKNOWN' in out


def test_without_filters_restricted_rows_come_first():
    code, out, _ = run('--registro', write())
    assert code == 1
    lines = out.strip().split('\n')
    assert len(lines) == len(ROWS)
    statuses = [l.split('\t')[6] for l in lines]
    assert statuses == sorted(statuses, key={'RESTRICTED': 0, 'UNKNOWN': 1, 'OPEN': 2}.get)
    assert statuses[0] == 'RESTRICTED' and statuses[-1] in ('UNKNOWN', 'OPEN')


def test_json_lists_the_status_of_each_row():
    code, out, _ = run('--registro', write(), '--pueblo', 'Alqueria', '--json')
    got = json.loads(out)
    assert code == 1
    assert {e['tipo']: e['status'] for e in got} == {'Defunciones': 'unknown', 'Matrimonios (desordenados)': 'restricted'}
    assert got[0]['status'] == 'restricted'


def test_a_missing_file_is_an_empty_register():
    code, out, err = run('--registro', '/no/such/file.csv')
    assert code == 0 and out == '' and 'no register yet' in err


def test_a_missing_column_is_bad_input():
    code, _, err = run('--registro', write(header='pueblo,parroquia\n'))
    assert code == 2 and 'missing columns' in err


def test_a_header_without_rows_is_bad_input():
    code, _, err = run('--registro', write(rows=[]))
    assert code == 2 and 'no rows' in err


def test_years_of_reads_every_range_and_ignores_notes():
    row = {'anos': '1767-1866 y 1893-1955'}
    assert F.years_of(row) == [(1767, 1866), (1893, 1955)]
    assert F.years_of({'anos': '1781-1863 (con lagunas)'}) == [(1781, 1863)]
    assert F.years_of({'anos': 'sin fecha'}) == []
    assert F.years_of({'anos': '1863-1781'}) == []


def test_a_year_on_the_edge_of_a_range_is_inside_it():
    path = write()
    for year in (1683, 1781):
        code, _, _ = run('--registro', path, '--pueblo', 'Villaverde', '--tipo', 'Bautismos', '--year', str(year))
        assert code == 1
    code, _, _ = run('--registro', path, '--pueblo', 'Villaverde', '--tipo', 'Matrimonios', '--year', '1923')
    assert code == 1


def test_a_one_year_range_counts():
    assert F.years_of({'anos': '1800-1800'}) == [(1800, 1800)]


def test_a_register_without_the_optional_columns_is_read():
    header = 'pueblo,parroquia,tipo_libro,anos,pelicula,dgs,acceso,tipo_restriccion\n'
    row = 'Villaverde,San Julian,Bautismos,1700-1750,1,2,restringido,solo microfilm en Salt Lake'
    code, out, _ = run('--registro', write([row], header), '--year', '1720')
    assert code == 1 and 'RESTRICTED' in out


def test_a_year_keeps_a_restricted_row_whose_years_cannot_be_read():
    rows = ROWS + ['Villaverde,San Julian,koha:1,Bautismos,s.f.,117,228,FS Library B1,restringido,solo microfilm,2026-12-05',
                   'Villaverde,San Julian,koha:1,Bautismos,1790 a 1850,118,229,FS Library B1,restringido,solo microfilm,2026-12-05']
    p = write(rows)
    code, out, _ = run('--registro', p, '--pueblo', 'Villaverde', '--tipo', 'Bautismos', '--year', '1795')
    assert code == 1
    assert out.count('YEARS-UNREADABLE') == 2
    assert 'RESTRICTED\tsolo microfilm\tYEARS-UNREADABLE' in out


def test_unreadable_years_are_not_marked_without_a_year_filter():
    p = write(['Villaverde,San Julian,koha:1,Bautismos,s.f.,117,228,FS Library B1,restringido,x,2026-12-05'])
    code, out, _ = run('--registro', p)
    assert code == 1 and 'YEARS-UNREADABLE' not in out


def test_json_marks_unreadable_years():
    p = write(['Villaverde,San Julian,koha:1,Bautismos,s.f.,117,228,FS Library B1,restringido,x,2026-12-05'])
    _, out, _ = run('--registro', p, '--year', '1795', '--json')
    assert json.loads(out)[0]['years_unreadable'] is True


def test_only_unknown_rows_exit_0_with_a_note():
    code, out, err = run('--registro', write(), '--pueblo', 'Alqueria', '--tipo', 'Defunciones')
    assert code == 0 and 'UNKNOWN' in out
    assert '1 unknown row(s)' in err


def test_a_missing_register_is_an_empty_one():
    code, out, err = run('--registro', '/nonexistent/gwt-fsrestrict-test.csv', '--pueblo', 'Villaverde')
    assert code == 0 and out == '' and 'no register yet' in err


def test_apuntar_creates_the_register_and_the_query_finds_the_row():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    code, out, _ = run('apuntar', '--registro', path, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
                       '--tipo', 'Bautismos', '--anos', '1683-1781', '--pelicula', '111', '--dgs', '222',
                       '--acceso', 'restringido', '--tipo-restriccion', 'solo microfilm en Salt Lake')
    assert code == 0 and 'RESTRICTED' in out
    code, out, _ = run('--registro', path, '--pueblo', 'Villaverde', '--year', '1750')
    assert code == 1 and 'Salt Lake' in out


def test_apuntar_fills_pelicula_from_the_fs_catalog_number():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    code, out, _ = run('apuntar', '--registro', path, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
                       '--tipo', 'Matrimonios', '--anos', '1852-1983', '--dgs', '333',
                       '--catalogo-fs', '1234567', '--acceso', 'restringido')
    assert code == 0 and 'RESTRICTED' in out
    with open(path, encoding='utf-8') as fh:
        row = list(csv.DictReader(fh))[0]
    assert row['pelicula'] == '1234567' and row['catalogo_fs'] == '1234567'


def test_apuntar_refuses_without_pelicula_or_catalog():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    code, _, err = run('apuntar', '--registro', path, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
                       '--tipo', 'Matrimonios', '--anos', '1852-1983', '--dgs', '333', '--acceso', 'restringido')
    assert code == 2 and 'pelicula' in err


def test_registro_before_the_subcommand_is_kept():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    code, out, _ = run('--registro', path, 'apuntar', '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
                       '--tipo', 'Bautismos', '--anos', '1683-1781', '--pelicula', '111', '--dgs', '222',
                       '--acceso', 'restringido')
    assert code == 0 and os.path.exists(path)


def test_apuntar_appends_without_repeating_the_header():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    for tipo in ('Bautismos', 'Defunciones'):
        run('apuntar', '--registro', path, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
            '--tipo', tipo, '--anos', '1683-1781', '--pelicula', '111', '--dgs', '222', '--acceso', 'abierto')
    text = open(path, encoding='utf-8').read()
    assert text.count('pueblo,parroquia') == 1 and len(text.splitlines()) == 3


def test_apuntar_defaults_the_check_date_to_today():
    path = os.path.join(tempfile.mkdtemp(), 'fs.csv')
    run('apuntar', '--registro', path, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
        '--tipo', 'Bautismos', '--anos', '1683-1781', '--pelicula', '111', '--dgs', '222', '--acceso', 'abierto')
    import datetime
    assert datetime.date.today().isoformat() in open(path, encoding='utf-8').read()


def test_the_default_register_comes_from_the_environment(monkeypatch, tmp_path):
    path = tmp_path / 'env.csv'
    monkeypatch.setenv('GWT_FSRESTRICT', str(path))
    code, _, err = run('--pueblo', 'Villaverde')
    assert code == 0 and str(path) in err


def test_a_directory_as_the_register_is_bad_input(tmp_path):
    code, _, err = run('--registro', str(tmp_path))
    assert code == 2 and err != ''


def append_example(path):
    return run('apuntar', '--registro', str(path), '--pueblo', 'Exampleville', '--parroquia', 'Demo',
               '--tipo', 'Bautismos', '--anos', '1700-1799', '--pelicula', '111', '--dgs', '222',
               '--acceso', 'restringido')


def test_append_to_a_reordered_short_header_with_no_final_newline(tmp_path):
    path = tmp_path / 'register.csv'
    path.write_text('acceso,pueblo,parroquia,tipo_libro,anos,pelicula,dgs', encoding='utf-8-sig')
    assert append_example(path)[0] == 0
    assert run('--registro', str(path), '--pueblo', 'Exampleville')[0] == 1
    assert F.read_register(path)[0]['dgs'] == '222'


def test_empty_file_gets_header_and_a_bad_file_stays_untouched(tmp_path):
    path = tmp_path / 'register.csv'
    path.touch()
    assert append_example(path)[0] == 0
    assert F.read_register(path)[0]['acceso'] == 'restringido'
    for bad in ('unknown,columns\n', HEADER + 'truncated,row\n', HEADER.strip() + ',dgs\n'):
        path.write_text(bad)
        assert append_example(path)[0] == 2
        assert path.read_text() == bad
    assert append_example(tmp_path)[0] == 2


def test_a_partly_readable_year_field_keeps_the_row_and_marks_it():
    rows = ['Villaverde,San Julian,koha:9,Bautismos,1781-1863 y 1900 a 1910,119,229,FS Library B1,restringido,solo microfilm,2026-12-05',
            'Villaverde,San Julian,koha:9,Bautismos,1683-1700 y 1750-1760,120,230,FS Library B1,restringido,solo microfilm,2026-12-05',
            'Villaverde,San Julian,koha:9,Bautismos,1790-1780,121,231,FS Library B1,restringido,solo microfilm,2026-12-05',
            'Villaverde,San Julian,koha:9,Bautismos,1683-1700 y 1910-1900,122,232,FS Library B1,restringido,solo microfilm,2026-12-05']
    code, out, _ = run('--registro', write(rows), '--year', '1905')
    assert code == 1 and len(out.splitlines()) == 3
    assert all(l.endswith('YEARS-UNREADABLE') for l in out.splitlines())
    assert '119' in out and '121' in out and '122' in out and '120' not in out
    code, out, _ = run('--registro', write(rows), '--year', '1800')
    marks = {l.split('\t')[4]: l.endswith('YEARS-UNREADABLE') for l in out.splitlines()}
    assert marks == {'119': False, '121': True, '122': True}  # 1800 is in 119's readable range: no mark there
    _, out, _ = run('--registro', write(rows), '--year', '1905', '--json')
    assert [e['years_unreadable'] for e in json.loads(out)] == [True, True, True]


def test_an_apuntar_waits_for_the_writer_holding_the_register(tmp_path):
    import threading
    import gwt_books
    reg = str(tmp_path / 'fs.csv')
    args = ['apuntar', '--registro', reg, '--pueblo', 'Villaverde', '--parroquia', 'San Julian',
            '--tipo', 'Bautismos', '--anos', '1781-1863', '--dgs', '1', '--acceso', 'abierto', '--pelicula', '7']
    worker = threading.Thread(target=F.main, args=(args,))
    with open(reg, 'a', encoding='utf-8', newline='') as held:
        gwt_books.lock(held)
        worker.start()
        worker.join(0.3)
        assert worker.is_alive() and os.path.getsize(reg) == 0  # it waits: no stale "new" decision, no header yet
        held.write(HEADER + ROWS[0] + '\n')
    with contextlib.redirect_stdout(io.StringIO()):
        worker.join(5)
    with open(reg, encoding='utf-8') as fh:
        text = fh.read()
    assert text.count('pueblo,parroquia') == 1 and len(text.splitlines()) == 3
