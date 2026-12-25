"""How gwt-film and gwt-viewmap write their logs: the file keeps its mode, a failed write leaves nothing behind,
and two writers do not lose each other's row. Every film and reference here is invented."""
import fcntl, json, os, stat, sys, threading
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_film as gf
import gwt_viewmap as gv

HEAD = '\t'.join(gf.COLUMNS) + '\n'


def add(log, image, folio='12', side='r'):
    return gf.main(['--log', str(log), 'add', '--film', 'FILM-1', '--image', str(image), '--folio', folio, '--side', side])


def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_an_anchor_log_keeps_the_mode_it_had(tmp_path):
    log = tmp_path / 'films.tsv'
    assert add(log, 40) == 0
    for wanted in (0o664, 0o640, 0o600):
        os.chmod(log, wanted)
        assert add(log, 41) == 0
        assert mode(log) == wanted


def test_an_arkmap_keeps_the_mode_it_had(tmp_path):
    res = tmp_path / 'res.json'
    mp = tmp_path / 'map.tsv'
    mp.write_text('image\tref\n1\tTH-1-1\n', encoding='utf-8')
    os.chmod(mp, 0o664)
    res.write_text(json.dumps([{'parentId': 'PX-0', 'childIds': ['TH-1-1', 'TH-1-2']}]), encoding='utf-8')
    assert gf.main(['arks-save', str(res), '--map', str(mp)]) == 0
    assert mp.read_text(encoding='utf-8') == 'image\tref\n1\tTH-1-1\n2\tTH-1-2\n'
    assert mode(mp) == 0o664


def test_a_failed_log_write_keeps_the_old_log_and_leaves_no_temp_file(tmp_path, monkeypatch):
    log = tmp_path / 'films.tsv'
    assert add(log, 40) == 0
    before = log.read_bytes()

    def fail_replace(_src, _dst):
        raise OSError('disk full')

    monkeypatch.setattr(os, 'replace', fail_replace)
    with pytest.raises(OSError):
        gf.write_log(str(log), [{'film': 'FILM-1', 'image': '41', 'folio': '13', 'side': 'r', 'note': '', 'seen': ''}])
    assert log.read_bytes() == before
    assert sorted(p.name for p in tmp_path.iterdir()) == ['films.tsv', 'films.tsv.lock']


def test_a_log_write_leaves_only_the_log_and_its_lock(tmp_path):
    log = tmp_path / 'films.tsv'
    assert add(log, 40) == 0
    assert add(log, 41, folio='13') == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ['films.tsv', 'films.tsv.lock']
    assert [line.split('\t')[1] for line in log.read_text(encoding='utf-8').splitlines()[1:]] == ['40', '41']


def held(target):
    """An exclusive lock on a file or folder, as another writer would hold it."""
    fd = os.open(str(target), os.O_RDONLY)
    fcntl.flock(fd, fcntl.LOCK_EX)
    return fd


def test_a_second_writer_of_the_anchor_log_waits_for_the_first(tmp_path):
    log = tmp_path / 'films.tsv'
    assert add(log, 40) == 0
    before = log.read_bytes()
    fd = held(tmp_path / 'films.tsv.lock')
    try:
        writer = threading.Thread(target=add, args=(log, 41, '13'), daemon=True)
        writer.start()
        writer.join(0.5)
        assert writer.is_alive(), 'the add did not wait for the writer that holds the log'
        assert log.read_bytes() == before
    finally:
        os.close(fd)
    writer.join(10)
    assert not writer.is_alive()
    assert [line.split('\t')[1] for line in log.read_text(encoding='utf-8').splitlines()[1:]] == ['40', '41']


@pytest.mark.skipif(os.geteuid() == 0, reason='root lists any folder')
def test_an_anchor_is_added_in_a_folder_that_may_be_written_but_not_listed(tmp_path):
    folder = tmp_path / 'shared'
    folder.mkdir()
    log = folder / 'films.tsv'
    folder.chmod(0o300)
    try:
        assert add(log, 40) == 0
        assert add(log, 41, folio='13') == 0
        assert [line.split('\t')[1] for line in log.read_text(encoding='utf-8').splitlines()[1:]] == ['40', '41']
    finally:
        folder.chmod(0o700)


def add_under(mask, *args, **kw):
    before = os.umask(mask)
    try:
        return add(*args, **kw)
    finally:
        os.umask(before)


@pytest.mark.parametrize('log_mode, lock_mode', [(0o660, 0o640), (0o664, 0o644), (0o600, 0o600)])
def test_who_may_read_the_log_may_open_its_lock(tmp_path, log_mode, lock_mode):
    log, lock = tmp_path / 'films.tsv', tmp_path / 'films.tsv.lock'
    log.write_text(HEAD, encoding='utf-8')
    log.chmod(log_mode)
    assert add_under(0o077, log, 40) == 0
    assert (mode(log), mode(lock)) == (log_mode, lock_mode)


def test_a_lock_made_before_the_log_was_shared_is_opened_to_its_readers(tmp_path):
    log, lock = tmp_path / 'films.tsv', tmp_path / 'films.tsv.lock'
    assert add_under(0o077, log, 40) == 0
    assert mode(lock) == 0o600
    log.chmod(0o660)
    assert add_under(0o077, log, 41, folio='13') == 0
    assert mode(lock) == 0o640


def test_the_lock_of_another_writer_is_used_as_it_is(tmp_path, monkeypatch):
    log, lock = tmp_path / 'films.tsv', tmp_path / 'films.tsv.lock'
    lock.touch(0o600)
    log.write_text(HEAD, encoding='utf-8')
    log.chmod(0o660)
    ino, real = lock.stat().st_ino, os.fchmod

    def not_the_owner(fd, wanted):
        if os.fstat(fd).st_ino == ino:
            raise PermissionError(1, 'Operation not permitted')
        real(fd, wanted)

    monkeypatch.setattr(os, 'fchmod', not_the_owner)
    assert add(log, 40) == 0
    assert mode(lock) == 0o600


def test_a_lock_that_is_a_link_is_refused(tmp_path):
    log, elsewhere = tmp_path / 'films.tsv', tmp_path / 'elsewhere'
    os.symlink(elsewhere, str(log) + '.lock')
    assert add(log, 40) == 2
    assert not elsewhere.exists() and not log.exists()


def test_eight_writers_at_once_keep_eight_anchors(tmp_path):
    log = tmp_path / 'films.tsv'
    writers = [threading.Thread(target=add, args=(log, 100 + n, str(n + 1))) for n in range(8)]
    for w in writers:
        w.start()
    for w in writers:
        w.join(30)
    rows = log.read_text(encoding='utf-8').splitlines()
    assert rows[0] + '\n' == HEAD
    assert sorted(line.split('\t')[1] for line in rows[1:]) == [str(100 + n) for n in range(8)]


def test_a_second_writer_of_the_readings_waits_and_one_header_is_written(tmp_path):
    sheet = tmp_path / 'lecturas.tsv'
    sheet.write_text('', encoding='utf-8')
    fd = held(sheet)
    try:
        writer = threading.Thread(target=gv.append_row, args=(str(sheet), 'L1\tbautismos\t10\t1700\n'), daemon=True)
        writer.start()
        writer.join(0.5)
        assert writer.is_alive(), 'the append did not wait for the writer that holds the sheet'
        assert sheet.read_text(encoding='utf-8') == ''
    finally:
        os.close(fd)
    writer.join(10)
    assert not writer.is_alive()
    gv.append_row(str(sheet), 'L1\tbautismos\t20\t1710\n')
    assert sheet.read_text(encoding='utf-8') == 'libro\tseccion\tvue\tano\nL1\tbautismos\t10\t1700\nL1\tbautismos\t20\t1710\n'


def test_a_new_readings_file_gets_one_header(tmp_path):
    sheet = tmp_path / 'new.tsv'
    gv.append_row(str(sheet), 'L1\tbautismos\t10\t1700\n')
    gv.append_row(str(sheet), 'L1\tbautismos\t20\t1710\n')
    assert sheet.read_text(encoding='utf-8').count('libro\tseccion') == 1


def test_a_readings_file_the_csv_module_refuses_is_bad_input(tmp_path, capsys):
    sheet = tmp_path / 'lecturas.tsv'
    sheet.write_text('libro\tseccion\tvue\tano\n' + 'z' * 140000 + '\tbautismos\t10\t1700\n', encoding='utf-8')
    assert gv.read_rows(str(sheet)) is None
    assert capsys.readouterr().err == 'no puedo leer ' + str(sheet) + '\n'
