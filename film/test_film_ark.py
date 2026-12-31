"""The film-to-ark map and fsview lookup: invented films and arks only."""
import fcntl
import json
import os
import stat
import sys
import threading
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_film as gf

FILM = 'DEMO004444232'
FILM2 = 'DEMO004444233'
ARK = '3:1:3Q9M-CS00-0000-0'
ARK2 = '3:1:3Q9M-CS00-0000-1'


def run_cli(argv, capsys, monkeypatch, state_dir):
    monkeypatch.setenv('GWT_STATE_DIR', str(state_dir))
    code = gf.main(argv)
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def file_mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_record_lookup_and_fsview_from_film(tmp_path, capsys, monkeypatch):
    code, out, err = run_cli(['ark', '--film', FILM, '--ark', ARK, '--date', '2026-12-28'], capsys, monkeypatch, tmp_path)
    assert code == 0 and err == ''
    assert out == f'{FILM}\t{ARK}\tadded\n'

    code, out, err = run_cli(['ark', '--film', FILM], capsys, monkeypatch, tmp_path)
    assert code == 0 and err == ''
    assert out.strip() == ARK

    code, out, _ = run_cli(['fsview', '--film', FILM, '--image', '66'], capsys, monkeypatch, tmp_path)
    assert code == 1
    assert out.splitlines()[0] == f'https://www.familysearch.org/ark:/61903/{ARK}?i=65'
    assert 'unchecked' in out

    arkmap = tmp_path / 'arkmap.tsv'
    arkmap.write_text(f'image\tref\n66\t{ARK}\n67\t{ARK2}\n', encoding='utf-8')
    code, out, _ = run_cli(['fsview', '--film', FILM, '--image', '66', '--map', str(arkmap)], capsys, monkeypatch, tmp_path)
    assert code == 0
    assert out.splitlines()[0] == f'https://www.familysearch.org/ark:/61903/{ARK}?i=65'
    assert 'checked in the arkmap: image 66' in out

    code, out, _ = run_cli(['fsview', '--film', FILM, '--image', '67', '--map', str(arkmap)], capsys, monkeypatch, tmp_path)
    assert code == 1
    assert 'does NOT match' in out


def test_record_extracts_ark_from_viewer_url_and_fsview_ark_still_works(tmp_path, capsys, monkeypatch):
    url = f'https://www.familysearch.org/ark:/61903/{ARK}?i=12'
    code, out, _ = run_cli(['ark', '--film', FILM, '--ark', url], capsys, monkeypatch, tmp_path)
    assert code == 0 and f'{FILM}\t{ARK}\tadded' in out

    arkmap = tmp_path / 'arkmap.tsv'
    arkmap.write_text(f'image\tref\n10\thttps://www.familysearch.org/ark:/61903/{ARK}\n', encoding='utf-8')
    code, out, _ = run_cli(['fsview', '--ark', url, '--image', '10', '--map', str(arkmap)], capsys, monkeypatch, tmp_path)
    assert code == 0
    assert out.splitlines()[0] == f'https://www.familysearch.org/ark:/61903/{ARK}?i=9'


def test_same_pair_twice_is_idempotent_and_writes_nothing(tmp_path, capsys, monkeypatch):
    run_cli(['ark', '--film', FILM, '--ark', ARK, '--date', '2026-12-28'], capsys, monkeypatch, tmp_path)
    path = tmp_path / 'film-arks.tsv'
    before = path.read_bytes()
    code, out, err = run_cli(['ark', '--film', FILM, '--ark', ARK, '--date', '2026-12-30'], capsys, monkeypatch, tmp_path)
    assert code == 0 and err == ''
    assert out == f'{FILM}\t{ARK}\talready\n'
    assert path.read_bytes() == before
    assert path.read_text(encoding='utf-8').splitlines() == [
        'film\tark\trecorded',
        f'{FILM}\t{ARK}\t2026-12-28',
    ]


def test_repeat_json_reports_the_original_recording_date(tmp_path, capsys, monkeypatch):
    args = ['ark', '--film', FILM, '--ark', ARK, '--date']
    assert run_cli([*args, '2026-12-28'], capsys, monkeypatch, tmp_path)[0] == 0
    path = tmp_path / 'film-arks.tsv'
    before = path.stat()
    code, out, err = run_cli([*args, '2026-12-30', '--json'], capsys, monkeypatch, tmp_path)
    assert code == 0 and err == ''
    result = json.loads(out)
    assert result['result'] == 'already'
    assert result['date'] == '2026-12-28'
    assert path.stat().st_ino == before.st_ino
    assert path.stat().st_mtime_ns == before.st_mtime_ns


def test_different_ark_for_existing_film_is_conflict_and_writes_nothing(tmp_path, capsys, monkeypatch):
    run_cli(['ark', '--film', FILM, '--ark', ARK, '--date', '2026-12-28'], capsys, monkeypatch, tmp_path)
    path = tmp_path / 'film-arks.tsv'
    before = path.read_bytes()
    code, out, err = run_cli(['ark', '--film', FILM, '--ark', ARK2], capsys, monkeypatch, tmp_path)
    assert code == 1 and out == ''
    assert 'already carries another ark' in err
    assert path.read_bytes() == before


def test_unknown_film_in_ark_exits_1_and_creates_nothing(tmp_path, capsys, monkeypatch):
    code, out, err = run_cli(['ark', '--film', FILM], capsys, monkeypatch, tmp_path)
    assert code == 1 and out == ''
    assert 'has no ark recorded' in err
    assert not (tmp_path / 'film-arks.tsv').exists()


def test_fsview_missing_film_or_neither_ark_nor_film_exits_2(tmp_path, capsys, monkeypatch):
    code, out, err = run_cli(['fsview', '--image', '66'], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'give --ark, or --film' in err

    code, out, err = run_cli(['fsview', '--film', FILM, '--image', '66'], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'has no ark recorded' in err


@pytest.mark.parametrize('bad_ark', ['', 'not-an-ark', '3:1:NOHYPHEN', f'{ARK} extra', f'https://example.invalid/{ARK}', f'{ARK}\tbad'])
def test_malformed_ark_exits_2_and_writes_nothing(tmp_path, capsys, monkeypatch, bad_ark):
    code, out, err = run_cli(['ark', '--film', FILM, '--ark', bad_ark], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'bad ark' in err
    assert not (tmp_path / 'film-arks.tsv').exists()

    code, out, err = run_cli(['fsview', '--ark', bad_ark, '--image', '1'], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'bad ark' in err


@pytest.mark.parametrize('bad_date', ['28/12/2026', '20261228', '2026-02-30', '2026-13-01', '2026-12', 'yesterday'])
def test_invalid_date_exits_2_and_writes_nothing(tmp_path, capsys, monkeypatch, bad_date):
    code, out, err = run_cli(['ark', '--film', FILM, '--ark', ARK, '--date', bad_date], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'bad date' in err
    assert not (tmp_path / 'film-arks.tsv').exists()


def test_date_without_ark_and_bad_film_id_exit_2(tmp_path, capsys, monkeypatch):
    code, _, err = run_cli(['ark', '--film', FILM, '--date', '2026-12-28'], capsys, monkeypatch, tmp_path)
    assert code == 2 and '--date' in err

    for bad_film in ('DGS 1', 'ab', 'DEMO\t1'):
        code, _, err = run_cli(['ark', '--film', bad_film, '--ark', ARK], capsys, monkeypatch, tmp_path)
        assert code == 2 and 'bad film' in err
    assert not (tmp_path / 'film-arks.tsv').exists()


@pytest.mark.parametrize('bad_row', [
    f'{FILM}\t{ARK}',
    f'{FILM}\t{ARK}\t2026-12-28\textra',
    f'DGS 1\t{ARK}\t2026-12-28',
    f'{FILM}\tnot-an-ark\t2026-12-28',
    f'{FILM}\t{ARK}\t28/12/2026',
    f'{FILM}\t{ARK}\t20261228',
    f'{FILM}\t{ARK}\t2026-02-30',
])
def test_malformed_map_row_exits_2(tmp_path, capsys, monkeypatch, bad_row):
    (tmp_path / 'film-arks.tsv').write_text(f'film\tark\trecorded\n{bad_row}\n', encoding='utf-8')
    code, out, err = run_cli(['ark', '--film', FILM], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'not film, ark and date' in err

    code, out, err = run_cli(['fsview', '--film', FILM, '--image', '5'], capsys, monkeypatch, tmp_path)
    assert code == 2 and out == ''
    assert 'not film, ark and date' in err


def test_conflicting_rows_in_map_file_exit_2(tmp_path, capsys, monkeypatch):
    (tmp_path / 'film-arks.tsv').write_text(
        f'film\tark\trecorded\n{FILM}\t{ARK}\t2026-12-28\n{FILM}\t{ARK2}\t2026-12-29\n',
        encoding='utf-8',
    )
    code, _, err = run_cli(['ark', '--film', FILM], capsys, monkeypatch, tmp_path)
    assert code == 2 and 'conflicts with an earlier ark' in err


def test_non_utf8_map_file_exits_2(tmp_path, capsys, monkeypatch):
    (tmp_path / 'film-arks.tsv').write_bytes(b'\xff\xfe\x00')
    code, _, err = run_cli(['ark', '--film', FILM], capsys, monkeypatch, tmp_path)
    assert code == 2 and 'gwt-film:' in err


def test_json_output_and_explicit_file_and_xdg_fallback(tmp_path, capsys, monkeypatch):
    custom = tmp_path / 'custom' / 'my-arks.tsv'
    code, out, _ = run_cli(
        ['ark', '--film', FILM, '--ark', ARK, '--date', '2026-12-28', '--file', str(custom), '--json'],
        capsys, monkeypatch, tmp_path / 'ignored-state',
    )
    assert code == 0
    got = json.loads(out)
    assert got == {'film': FILM, 'ark': ARK, 'date': '2026-12-28', 'result': 'added', 'file': str(custom)}

    code, out, _ = run_cli(
        ['ark', '--film', FILM, '--file', str(custom), '--json'],
        capsys, monkeypatch, tmp_path / 'ignored-state',
    )
    assert code == 0
    assert json.loads(out) == {'film': FILM, 'ark': ARK, 'date': '2026-12-28', 'file': str(custom)}

    code, out, _ = run_cli(
        ['fsview', '--film', FILM, '--films-file', str(custom), '--image', '2'],
        capsys, monkeypatch, tmp_path / 'ignored-state',
    )
    assert code == 1 and f'{ARK}?i=1' in out

    monkeypatch.delenv('GWT_STATE_DIR', raising=False)
    monkeypatch.setenv('XDG_STATE_HOME', str(tmp_path / 'xdg'))
    assert gf.films_path() == tmp_path / 'xdg' / 'gwt' / 'film-arks.tsv'
    monkeypatch.setenv('XDG_STATE_HOME', 'relative/path')
    assert gf.films_path() == Path.home() / '.local' / 'state' / 'gwt' / 'film-arks.tsv'


def test_private_0600_permissions_even_under_permissive_umask(tmp_path, capsys, monkeypatch):
    before = os.umask(0o000)
    try:
        code, _, _ = run_cli(['ark', '--film', FILM, '--ark', ARK], capsys, monkeypatch, tmp_path)
    finally:
        os.umask(before)
    assert code == 0
    assert file_mode(tmp_path / 'film-arks.tsv') == 0o600
    assert file_mode(tmp_path / 'film-arks.tsv.lock') == 0o600


def test_symlinked_map_and_lock_are_refused(tmp_path, capsys, monkeypatch):
    target = tmp_path / 'elsewhere.tsv'
    target.write_text('do-not-touch\n', encoding='utf-8')
    link = tmp_path / 'link-arks.tsv'
    os.symlink(target, link)

    code, _, err = run_cli(['ark', '--film', FILM, '--ark', ARK, '--file', str(link)], capsys, monkeypatch, tmp_path)
    assert code == 2 and 'symlink' in err
    assert target.read_text(encoding='utf-8') == 'do-not-touch\n'
    assert not (tmp_path / 'link-arks.tsv.lock').exists()

    code, _, err = run_cli(['ark', '--film', FILM, '--file', str(link)], capsys, monkeypatch, tmp_path)
    assert code == 2 and 'symlink' in err

    broken = tmp_path / 'broken-arks.tsv'
    os.symlink(tmp_path / 'missing-target.tsv', broken)
    code, _, _ = run_cli(['ark', '--film', FILM, '--file', str(broken)], capsys, monkeypatch, tmp_path)
    assert code == 2

    locked_map = tmp_path / 'locked-arks.tsv'
    lock_target = tmp_path / 'lock-elsewhere'
    os.symlink(lock_target, str(locked_map) + '.lock')
    code, _, _ = run_cli(['ark', '--film', FILM, '--ark', ARK, '--file', str(locked_map)], capsys, monkeypatch, tmp_path)
    assert code == 2
    assert not locked_map.exists() and not lock_target.exists()


def test_failed_replace_keeps_existing_map_and_removes_temp_file(tmp_path, monkeypatch):
    path = tmp_path / 'film-arks.tsv'
    assert gf.record_film(path, FILM, ARK, '2026-12-28') == 'added'
    before = path.read_bytes()

    def fail_replace(_src, _dst):
        raise OSError('disk full')

    monkeypatch.setattr(os, 'replace', fail_replace)
    with pytest.raises(OSError):
        gf.record_film(path, FILM2, ARK2, '2026-12-29')
    assert path.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ['film-arks.tsv', 'film-arks.tsv.lock']


def test_second_writer_waits_on_private_lock(tmp_path):
    path = tmp_path / 'film-arks.tsv'
    assert gf.record_film(path, FILM, ARK, '2026-12-28') == 'added'
    before = path.read_bytes()
    fd = os.open(str(path) + '.lock', os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        writer = threading.Thread(target=gf.record_film, args=(path, FILM2, ARK2, '2026-12-29'), daemon=True)
        writer.start()
        writer.join(0.5)
        assert writer.is_alive(), 'second writer did not wait on film-arks.tsv.lock'
        assert path.read_bytes() == before
    finally:
        os.close(fd)
    writer.join(10)
    assert not writer.is_alive()
    assert gf.read_films(path) == {FILM: (ARK, '2026-12-28'), FILM2: (ARK2, '2026-12-29')}
