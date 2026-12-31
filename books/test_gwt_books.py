import datetime, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_books as gb

D = datetime.date


def marks(*pairs):
    return [(n, D.fromisoformat(d), '') for n, d in pairs]


def test_interpolates_between_the_two_landmarks_around_the_target():
    m = marks((100, '1900-01-01'), (200, '1910-01-01'))
    image, _ = gb.suggest(m, D(1905, 1, 1))
    assert 140 <= image <= 160


def test_never_suggests_a_landmark_image_or_leaves_the_window():
    m = marks((100, '1900-01-01'), (102, '1900-12-31'))
    image, _ = gb.suggest(m, D(1900, 12, 30))
    assert image == 101
    m = marks((100, '1900-01-01'), (101, '1900-12-31'))
    assert gb.suggest(m, D(1900, 6, 1))[0] is None


def test_target_equal_to_a_landmark_is_found():
    m = marks((100, '1900-01-01'), (200, '1910-01-01'))
    image, why = gb.suggest(m, D(1910, 1, 1))
    assert image == 200 and 'already' in why


def test_no_landmarks_opens_the_middle_and_needs_the_size():
    assert gb.suggest([], D(1926, 1, 1), 400)[0] == 200
    assert gb.suggest([], D(1926, 1, 1))[0] is None


def test_all_earlier_looks_later_and_all_later_looks_earlier():
    assert gb.suggest(marks((100, '1900-01-01')), D(1950, 1, 1), 400)[0] > 100
    assert gb.suggest(marks((100, '1950-01-01')), D(1900, 1, 1), 400)[0] < 100


def test_partial_dates_and_bad_dates():
    assert gb.parse_date('1926') == D(1926, 1, 1)
    assert gb.parse_date('1926-03') == D(1926, 3, 1)
    with pytest.raises(SystemExit):
        gb.parse_date('March 1926')


def test_log_roundtrip_and_next_prints_the_window(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    for img, d in ((100, '1900-01-01'), (200, '1910-01-01')):
        assert gb.main(['--log', log, 'add', '--book', 'B1', '--image', str(img), '--date', d]) == 0
    assert gb.main(['--log', log, 'add', '--book', 'B2', '--image', '5', '--date', '1800']) == 0
    capsys.readouterr()
    assert gb.main(['--log', log, 'next', '--book', 'B1', '--target', '1905-01-01']) == 0
    out = capsys.readouterr().out
    assert 'open image' in out and 'remaining zone: image 101 to image 199 (99 images)' in out
    assert len(gb.landmarks(gb.read_log(log), 'B1')) == 2


def test_a_reread_image_keeps_its_latest_date(tmp_path):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '7', '--date', '1900'])
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '7', '--date', '1901'])
    assert gb.landmarks(gb.read_log(log), 'B') == [(7, D(1901, 1, 1), '')]


def test_a_blank_line_in_the_log_is_not_a_row(tmp_path):
    log = tmp_path / 'b.tsv'
    gb.main(['--log', str(log), 'add', '--book', 'B', '--image', '7', '--date', '1900'])
    want = gb.read_log(str(log))
    log.write_text(log.read_text() + '\n  \n')
    assert gb.read_log(str(log)) == want
    assert gb.main(['--log', str(log), 'next', '--book', 'B', '--target', '1890']) == 0


def test_a_tab_or_line_break_in_book_or_note_is_refused_and_the_log_stays_readable(tmp_path):
    log = str(tmp_path / 'b.tsv')
    for flag, bad in (('--book', 'a\tb'), ('--book', 'a\nb'), ('--note', 'x\ty'), ('--note', 'x\r\ny')):
        args = ['--log', log, 'add', '--book', 'B', '--image', '1', '--date', '1900', '--note', '']
        args[args.index(flag) + 1] = bad
        with pytest.raises(SystemExit):
            gb.main(args)
    assert not os.path.exists(log) or gb.read_log(log) == []
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'add', '--book', '  ', '--image', '1', '--date', '1900'])


def test_a_note_with_spaces_and_accents_roundtrips(tmp_path):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'Libro 1', '--image', '3', '--date', '1900', '--note', 'bautismos, año 1900'])
    assert gb.landmarks(gb.read_log(log), 'Libro 1') == [(3, D(1900, 1, 1), 'bautismos, año 1900')]


@pytest.mark.parametrize('bad', ['0', '-4', 'x', '1.5'])
def test_image_and_total_must_be_positive_whole_numbers(bad, tmp_path):
    log = str(tmp_path / 'b.tsv')
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'add', '--book', 'B', '--image', bad, '--date', '1900'])
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'next', '--book', 'B', '--target', '1900', '--total', bad])


def test_adjacent_images_say_review_both_not_that_the_date_is_missing():
    _, why = gb.suggest(marks((100, '1900-01-01'), (101, '1900-12-31')), D(1900, 6, 1))
    assert 'review both' in why and 'not in' not in why


@pytest.mark.parametrize('bad', ['1900\n', '1900\t', ' 1900', '1900-01-01\n', '1900-1', '19000', 'x'])
def test_a_date_with_anything_around_it_is_refused_and_nothing_is_written(bad, tmp_path):
    log = str(tmp_path / 'b.tsv')
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'add', '--book', 'B', '--image', '1', '--date', bad])
    assert not os.path.exists(log)


def test_total_below_a_marked_image_is_refused(tmp_path):
    log = str(tmp_path / 'b.tsv')
    for img, d in ((3, '1900'), (200, '1950')):
        gb.main(['--log', log, 'add', '--book', 'B', '--image', str(img), '--date', d])
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'next', '--book', 'B', '--target', '1960', '--total', '10'])
    assert gb.main(['--log', log, 'next', '--book', 'B', '--target', '1960', '--total', '400']) == 0


def test_book_label_edge_spaces_are_dropped_in_every_command(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', ' B ', '--image', '1', '--date', '1900'])
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '9', '--date', '1910'])
    capsys.readouterr()
    assert gb.main(['--log', log, 'next', '--book', ' B ', '--target', '1905']) == 0
    assert 'open image' in capsys.readouterr().out
    gb.main(['--log', log, 'show', '--book', ' B '])
    assert capsys.readouterr().out.count('1900') >= 1


def test_one_sided_landmarks_print_the_remaining_zone_to_the_end_or_the_start(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '100', '--date', '1900'])
    capsys.readouterr()
    gb.main(['--log', log, 'next', '--book', 'B', '--target', '1950', '--total', '400'])
    assert 'remaining zone: image 101 to image 400 (300 images)' in capsys.readouterr().out
    assert gb.main(['--log', log, 'next', '--book', 'B', '--target', '1950']) == 1
    out = capsys.readouterr().out
    assert 'remaining zone: image 101 onwards (pass --total' in out
    gb.main(['--log', log, 'next', '--book', 'B', '--target', '1800'])
    assert 'remaining zone: image 1 to image 99 (99 images)' in capsys.readouterr().out


def test_status_summarises_and_refuses_a_total_below_a_mark(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    assert gb.main(['--log', log, 'status', '--book', 'B']) == 1
    assert 'no landmarks yet' in capsys.readouterr().out
    for img, d in ((100, '1900'), (200, '1910')):
        gb.main(['--log', log, 'add', '--book', 'B', '--image', str(img), '--date', d])
    capsys.readouterr()
    assert gb.main(['--log', log, 'status', '--book', 'B', '--target', '1905']) == 0
    out = capsys.readouterr().out
    assert '2 landmarks, images 100 to 200' in out and 'next open image' in out and 'remaining zone' in out
    with pytest.raises(SystemExit):
        gb.main(['--log', log, 'status', '--book', 'B', '--total', '50'])


def test_export_writes_csv_with_quoting_and_to_a_file(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '5', '--date', '1900-02', '--note', 'a, "b"'])
    capsys.readouterr()
    gb.main(['--log', log, 'export', '--book', 'B'])
    assert capsys.readouterr().out.splitlines() == ['book,image,date,note,acts,priest', 'B,5,1900-02-01,"a, ""b""",,']
    out = str(tmp_path / 'o.csv')
    gb.main(['--log', log, 'export', '--book', 'B', '--out', out])
    assert open(out, encoding='utf-8').read().splitlines()[1].startswith('B,5,')


def _two_books(tmp_path):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'A', '--image', '1', '--date', '1900'])
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '2', '--date', '1901'])
    return log, open(log, encoding='utf-8').read()


def test_export_refuses_the_log_itself_by_path_symlink_and_hard_link(tmp_path):
    log, before = _two_books(tmp_path)
    sym, hard = str(tmp_path / 'sym.tsv'), str(tmp_path / 'hard.tsv')
    os.symlink(log, sym)
    os.link(log, hard)
    for out in (log, os.path.join(str(tmp_path), '.', 'b.tsv'), sym, hard):
        with pytest.raises(SystemExit):
            gb.main(['--log', log, 'export', '--book', 'A', '--out', out])
        assert open(log, encoding='utf-8').read() == before


def test_export_to_a_new_file_leaves_no_temporary_file(tmp_path):
    log, _ = _two_books(tmp_path)
    out = str(tmp_path / 'a.csv')
    assert gb.main(['--log', log, 'export', '--book', 'A', '--out', out]) == 0
    assert sorted(os.listdir(tmp_path)) == ['a.csv', 'b.tsv']
    assert open(out, encoding='utf-8').read().splitlines()[1] == 'A,1,1900-01-01,,,'


def test_an_empty_zone_is_said_plainly_never_as_the_end_of_the_book_or_an_inverted_range():
    assert 'none' in gb.zone_line(gb.zone(marks((1, '1900-01-01')), D(1800, 1, 1), 10))
    z = gb.zone(marks((100, '1900-01-01'), (101, '1900-12-31')), D(1900, 6, 1))
    assert z == (101, 100, 0) and 'none' in gb.zone_line(z) and '101 to 100' not in gb.zone_line(z)
    z = gb.zone(marks((10, '1900-01-01')), D(1950, 1, 1), 10)
    assert 'none' in gb.zone_line(z)
    assert 'image 11 onwards' in gb.zone_line(gb.zone(marks((10, '1900-01-01')), D(1950, 1, 1)))


def test_export_never_writes_through_a_preexisting_temporary_name(tmp_path, monkeypatch):
    log, before = _two_books(tmp_path)
    out = str(tmp_path / 'out.csv')
    for name in (f'{out}.tmp{os.getpid()}', str(tmp_path / '.gwt-books-x.tmp')):
        for link in (os.link, os.symlink):
            if os.path.lexists(name):
                os.remove(name)
            link(log, name)
    assert gb.main(['--log', log, 'export', '--book', 'A', '--out', out]) == 0
    assert open(log, encoding='utf-8').read() == before
    assert open(out, encoding='utf-8').read().splitlines()[1] == 'A,1,1900-01-01,,,'


def test_acts_and_priest_roundtrip_through_add_show_and_export(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '5', '--date', '1900-02',
             '--acts', 'bautismos', '--priest', 'J. Example'])
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '9', '--date', '1900-03'])
    capsys.readouterr()
    gb.main(['--log', log, 'show', '--book', 'B'])
    lines = capsys.readouterr().out.splitlines()
    assert 'acts: bautismos' in lines[0] and 'priest: J. Example' in lines[0]
    assert 'acts:' not in lines[1] and 'priest:' not in lines[1]
    gb.main(['--log', log, 'export', '--book', 'B'])
    rows = capsys.readouterr().out.splitlines()
    assert rows[1] == 'B,5,1900-02-01,,bautismos,J. Example'
    assert rows[2] == 'B,9,1900-03-01,,,'
    # the binary search still works on a log with the new columns
    gb.main(['--log', log, 'next', '--book', 'B', '--target', '1900-02-15', '--total', '100'])
    assert 'image' in capsys.readouterr().out


def test_acts_and_priest_refuse_a_tab_or_line_break(tmp_path):
    log = str(tmp_path / 'b.tsv')
    for flag in ('--acts', '--priest'):
        with pytest.raises(SystemExit):
            gb.main(['--log', log, 'add', '--book', 'B', '--image', '5', '--date', '1900-02',
                     flag, 'a\tb'])
    assert not os.path.exists(log)


def test_an_old_log_without_the_new_columns_still_reads(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    open(log, 'w', encoding='utf-8').write(
        'book\timage\tdate\tnote\tseen\nB\t5\t1900-02\told note\t2024-01-01\n')
    gb.main(['--log', log, 'show', '--book', 'B'])
    out = capsys.readouterr().out
    assert 'old note' in out and 'acts:' not in out
    gb.main(['--log', log, 'export', '--book', 'B'])
    assert capsys.readouterr().out.splitlines()[1] == 'B,5,1900-02-01,old note,,'


def test_books_lists_every_book_with_its_span_and_index_progress(tmp_path, capsys):
    log = str(tmp_path / 'libros.tsv')
    gb.main(['--log', log, 'add', '--book', 'Libro B', '--image', '5', '--date', '1800'])
    gb.main(['--log', log, 'add', '--book', 'Libro A', '--image', '100', '--date', '1795',
             '--acts', '3 baptisms', '--priest', 'curate Example'])
    gb.main(['--log', log, 'add', '--book', 'Libro A', '--image', '200', '--date', '1808'])
    gb.main(['--log', log, 'add', '--book', 'Libro A', '--image', '200', '--date', '1809'])  # a re-read replaces
    capsys.readouterr()
    assert gb.main(['--log', log, 'books']) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == 'book\tlandmarks\timages\tdates\tacts\tpriest'
    assert lines[1] == 'Libro A\t2\t100..200\t1795-01-01..1809-01-01\t1\t1'
    assert lines[2] == 'Libro B\t1\t5..5\t1800-01-01..1800-01-01\t0\t0'


def test_books_on_an_empty_log_says_how_to_start(tmp_path, capsys):
    assert gb.main(['--log', str(tmp_path / 'none.tsv'), 'books']) == 1
    assert 'no books yet' in capsys.readouterr().out


def test_books_reads_a_log_from_before_acts_and_priest(tmp_path, capsys):
    log = tmp_path / 'libros.tsv'
    log.write_text('book\timage\tdate\tnote\tseen\nB\t5\t1900-02\told note\t2024-01-01\n')
    assert gb.main(['--log', str(log), 'books']) == 0
    assert 'B\t1\t5..5\t1900-02-01..1900-02-01\t0\t0' in capsys.readouterr().out


@pytest.mark.parametrize('sep', ['\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'])
def test_every_line_separator_the_reader_splits_on_is_refused(sep, tmp_path):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '1', '--date', '1900', '--note', 'ok'])
    with pytest.raises(SystemExit, match='line break'):
        gb.main(['--log', log, 'add', '--book', 'B', '--image', '2', '--date', '1901', '--note', f'x{sep}y'])
    assert [r['note'] for r in gb.read_log(log)] == ['ok']


def test_an_add_waits_for_the_writer_holding_the_log(tmp_path):
    import threading
    log = str(tmp_path / 'b.tsv')
    worker = threading.Thread(target=gb.main, args=(['--log', log, 'add', '--book', 'B', '--image', '2',
                                                       '--date', '1901'],))
    with open(log, 'a', encoding='utf-8') as held:
        gb.lock(held)
        worker.start()
        worker.join(0.3)
        assert worker.is_alive() and os.path.getsize(log) == 0  # it waits, and has not written a header
        held.write('\t'.join(gb.COLUMNS) + '\nB\t1\t1900\t\t\t\t\n')
    worker.join(5)
    with open(log, encoding='utf-8') as fh:
        assert fh.read().count('book\timage') == 1
    assert [r['image'] for r in gb.read_log(log)] == ['1', '2']


HEAD = '\t'.join(gb.COLUMNS)
COMMANDS = [['books'], ['show', '--book', 'B'], ['status', '--book', 'B'], ['export', '--book', 'B'],
            ['next', '--book', 'B', '--target', '1800'], ['add', '--book', 'B', '--image', '3', '--date', '1800']]


def refused(capsys, log, command):
    """The one stderr line of a command that refuses the log with exit 2, prints nothing else and leaves it as it was."""
    before = log.read_bytes()
    assert gb.main(['--log', str(log), *command]) == 2
    out, err = capsys.readouterr()
    assert out == '' and err.count('\n') == 1 and err.startswith('gwt-books: ') and str(log) in err
    assert log.read_bytes() == before
    return err


@pytest.mark.parametrize('command', COMMANDS, ids=lambda c: c[0])
def test_a_file_of_another_tool_is_refused_by_every_command(command, tmp_path, capsys):
    log = tmp_path / 'searches.tsv'
    log.write_text('person\tsource\tquery\tdate\nP1\tExample archive\tZorvalo\t1789\n')
    assert 'is not a gwt-books log' in refused(capsys, log, command)


@pytest.mark.parametrize('head', [
    'book', 'book\timage\tdate', HEAD.rsplit('\t', 1)[0], HEAD + '\textra', 'book\timage\tdate\tseen',
    'image\tbook\tdate\tnote', 'B\t5\t1800\t'])
def test_only_a_whole_log_header_is_a_log(head, tmp_path, capsys):
    log = tmp_path / 'b.tsv'
    log.write_text(head + '\nB\t5\t1800\t\n')
    assert 'its first line must be the columns book, image, date' in refused(capsys, log, ['books'])


@pytest.mark.parametrize('columns', [4, 5, 7])
@pytest.mark.parametrize('bom', ['', '\ufeff'])
def test_a_log_of_any_version_reads_and_takes_a_new_row(columns, bom, tmp_path):
    log = tmp_path / 'b.tsv'
    log.write_text(bom + '\t'.join(gb.COLUMNS[:columns]) + '\nB\t5\t1800\tnote\n', encoding='utf-8')
    assert gb.main(['--log', str(log), 'add', '--book', 'B', '--image', '9', '--date', '1810', '--acts', 'baptisms']) == 0
    assert [(r['image'], r['note'], r['acts']) for r in gb.read_log(str(log))] == [('5', 'note', ''), ('9', '', 'baptisms')]


@pytest.mark.parametrize('image', ['', 'x', '0', '-4', '1.5', '\u00b2', '9' * 5000])
def test_a_row_without_an_image_number_names_its_line(image, tmp_path, capsys):
    log = tmp_path / 'b.tsv'
    log.write_text(f'{HEAD}\nB\t5\t1800\t\t\t\t\n\nB\t{image}\t1801\t\t\t\t\n', encoding='utf-8')
    assert 'line 4: image' in refused(capsys, log, ['status', '--book', 'B'])
    assert 'line 4: image' in refused(capsys, log, ['add', '--book', 'B', '--image', '3', '--date', '1801'])


@pytest.mark.parametrize('command', COMMANDS, ids=lambda c: c[0])
def test_a_log_with_a_row_that_cannot_be_read_is_refused_by_every_command(command, tmp_path, capsys):
    log = tmp_path / 'b.tsv'
    log.write_text(HEAD + '\nB1\t\t1800\n')
    assert "line 2: image ''" in refused(capsys, log, command)
    log.write_bytes(HEAD.encode() + b'\nB\t5\t1800\tcaf\xe9\n')
    assert 'it is not UTF-8 text' in refused(capsys, log, command)


@pytest.mark.parametrize('image', ['1000000000', '9' * 40])
def test_every_image_number_that_add_takes_can_be_read_back(image, tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    for number in (image, '7'):  # the second add reads the row of the first
        assert gb.main(['--log', log, 'add', '--book', 'B', '--image', number, '--date', '1800']) == 0
    for command in (['books'], ['show', '--book', 'B'], ['status', '--book', 'B'], ['export', '--book', 'B']):
        capsys.readouterr()
        assert gb.main(['--log', log, *command]) == 0
        assert image in capsys.readouterr().out
    assert [n for n, _, _ in gb.landmarks(gb.read_log(log), 'B')] == [7, int(image)]


def test_a_log_with_only_a_byte_order_mark_gets_its_header(tmp_path):
    log = tmp_path / 'b.tsv'
    log.write_bytes(b'\xef\xbb\xbf')
    assert gb.main(['--log', str(log), 'add', '--book', 'B', '--image', '3', '--date', '1800']) == 0
    assert [r['image'] for r in gb.read_log(str(log))] == ['3']


def test_an_empty_log_file_has_no_rows_and_is_not_refused(tmp_path, capsys):
    log = tmp_path / 'b.tsv'
    log.write_text('')
    assert gb.main(['--log', str(log), 'books']) == 1
    assert 'no books yet' in capsys.readouterr().out


@pytest.mark.parametrize('command', ['next', 'status'])
def test_without_a_total_the_book_is_never_said_to_end_at_the_last_landmark(command, tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '200', '--date', '1800'])
    capsys.readouterr()
    ask = ['--log', log, command, '--book', 'B', '--target', '1850']
    gb.main(ask)
    out = capsys.readouterr().out
    assert 'The log stops at image 200 and does not know how many images the book has: pass --total' in out
    assert 'remaining zone: image 201 onwards' in out
    assert 'no image after' not in out and 'the last of the book' not in out and 'end of the book' not in out
    gb.main(ask + ['--total', '200'])
    out = capsys.readouterr().out
    assert 'image 200 is the last of the book' in out and 'pass --total' not in out
