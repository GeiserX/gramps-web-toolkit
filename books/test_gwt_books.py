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
    assert 'remaining zone: image 101 onwards' in out and 'give --total to bound it' in out
    assert 'the book has no image after 100' not in out, 'the log cannot say the book ends at its last landmark'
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
    open_ended = gb.zone_line(gb.zone(marks((10, '1900-01-01')), D(1950, 1, 1)))
    assert 'image 11 onwards' in open_ended and 'give --total to bound it' in open_ended
    assert 'end of the book' not in open_ended, 'the log does not know how long the book is'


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


def test_descending_dates_make_navigation_a_review_lead_not_a_search_gap(tmp_path, capsys):
    log = tmp_path / 'books.tsv'
    base = ['--log', str(log)]
    for image, date in ((10, '1869'), (20, '1868'), (30, '1870')):
        assert gb.main(base + ['add', '--book', 'Villazul', '--image', str(image), '--date', date]) == 0
    capsys.readouterr()
    before = log.read_bytes()
    target = ['--book', 'Villazul', '--target', '1868-06']
    for mode, expected in (('next', 1), ('status', 0), ('show', 0)):
        assert gb.main(base + [mode, *target]) == expected
        out = capsys.readouterr().out
        assert 'dates go backwards from image 10 (1869-01-01) to image 20 (1868-01-01)' in out
        assert 'open image' not in out and 'remaining zone' not in out and 'target 1868-06: from' not in out
    assert log.read_bytes() == before


def test_equal_dates_are_not_a_chronology_conflict_and_reread_can_clear_one():
    first = marks((10, '1868-01-01'), (20, '1868-01-01'), (30, '1870-01-01'))
    assert gb.suggest(first, D(1869, 1, 1))[0] in range(21, 30)
    assert gb.zone(first, D(1869, 1, 1)) == (21, 29, 9)
    bad = marks((10, '1871-01-01'), (20, '1868-01-01'), (30, '1870-01-01'))
    assert gb.suggest(bad, D(1868, 1, 1))[0] is None
    assert gb.zone(bad, D(1868, 1, 1)) is None
    rows = [{'book': 'B', 'image': str(n), 'date': d, 'note': ''}
            for n, d in ((10, '1871'), (20, '1868'), (30, '1870'), (10, '1868'))]
    assert gb.landmarks(rows, 'B') == first


def seam_notes():
    scope = dict(series='DEMO-1', parish='Villazul', kind='baptisms')
    return dict(schema_version=1, adjacency_verified=True,
                left=dict(scope, book='A', image=120, date='1840-08-29', evidence='read-entry', boundary_verified=True),
                right=dict(scope, book='B', image=1, date='1840-09-02', evidence='read-entry', boundary_verified=True))


def run_seam(tmp_path, capsys, notes, start, end):
    import json
    path = tmp_path / 'seam.json'
    text = notes if isinstance(notes, str) else json.dumps(notes)
    path.write_text(text, encoding='utf-8')
    code = gb.main(['order-volumes', '--seam', str(path), '--from', start, '--to', end])
    got = capsys.readouterr()
    assert path.read_text(encoding='utf-8') == text
    return code, json.loads(got.out) if got.out else None, got.err


@pytest.mark.parametrize('start,end,order', [
    ('1840-07-01', '1840-08-29', ['A', 'B']),
    ('1840-09-02', '1840-09-27', ['B', 'A']),
    ('1840-10', '1840-11', ['B', 'A']),
])
def test_order_volumes_ranks_only_on_the_checked_side(tmp_path, capsys, start, end, order):
    notes = seam_notes()
    notes['right']['reference'] = 'private local marker that must not appear'
    code, data, errors = run_seam(tmp_path, capsys, notes, start, end)
    assert (code, errors, data['status'], data['order']) == (0, '', 'start-with', order)
    assert data['scope'] == 'reading order only; neither book excluded'
    assert 'private local marker' not in str(data)


@pytest.mark.parametrize('change,start,end,reason', [
    (None, '1840', '1840', 'target-crosses-boundary'),
    (None, '1840-08-31', '1840-08-31', 'target-crosses-boundary'),
    (None, '1839', '1839', 'different-year'),
    (('root', 'adjacency_verified', False), '1840-09-20', '1840-09-21', 'adjacency-unverified'),
    (('right', 'evidence', 'heading'), '1840-09-20', '1840-09-21', 'boundary-unverified'),
    (('left', 'boundary_verified', False), '1840-09-20', '1840-09-21', 'boundary-unverified'),
    (('right', 'date', '1840-09'), '1840-09-20', '1840-09-21', 'boundary-not-day-precise'),
    (('left', 'date', '1840-09-02'), '1840-09-20', '1840-09-21', 'boundary-overlap'),
    (('left', 'date', '1840-10-03'), '1840-09-20', '1840-09-21', 'boundary-overlap'),
    (('right', 'kind', 'burials'), '1840-09-20', '1840-09-21', 'different-series'),
])
def test_order_volumes_abstains_without_hiding_either_book(tmp_path, capsys, change, start, end, reason):
    notes = seam_notes()
    if change:
        where, key, value = change
        (notes if where == 'root' else notes[where])[key] = value
    code, data, errors = run_seam(tmp_path, capsys, notes, start, end)
    assert (code, errors, data['status'], data['order'], data['reason']) == (1, '', 'review-both', ['A', 'B'], reason)


@pytest.mark.parametrize('case', ['duplicate-key', 'bad-view', 'same-book', 'bad-date', 'zero-day', 'reversed-window', 'wrong-version'])
def test_order_volumes_malformed_input_never_emits_an_order(tmp_path, capsys, case):
    notes = seam_notes()
    start, end = '1840-09-20', '1840-09-21'
    if case == 'duplicate-key':
        notes = '{"schema_version":1,"schema_version":1}'
    elif case == 'bad-view':
        notes['right']['image'] = True
    elif case == 'same-book':
        notes['right']['book'] = 'A'
    elif case == 'bad-date':
        notes['right']['date'] = '1840-02-30'
    elif case == 'zero-day':
        notes['right']['date'] = '1840-09-00'
    elif case == 'wrong-version':
        notes['schema_version'] = True
    else:
        start, end = end, start
    code, data, errors = run_seam(tmp_path, capsys, notes, start, end)
    assert code == 2 and data is None and 'gwt-books order-volumes:' in errors


def book_log(rows):
    import tempfile, os
    p = os.path.join(tempfile.mkdtemp(), 'libros.tsv')
    with open(p, 'w', encoding='utf-8') as fh:
        fh.write('\t'.join(gb.COLUMNS) + '\n')
        for book, image, date, acts, priest, seen in rows:
            fh.write('\t'.join([book, str(image), date, '', seen, acts, priest]) + '\n')
    return p


HANDOVER = [('Bautismos 3', 40, '1789-01-10', 'baptisms', 'Vicente', '2026-12-20'),
            ('Bautismos 3', 41, '1789-02-02', 'baptisms', '', '2026-12-20'),
            ('Bautismos 3', 42, '1789-03-02', 'baptisms, burials', 'Vicente', '2026-12-26'),
            ('Bautismos 3', 60, '1795-06-01', 'baptisms', '', '2026-12-26'),
            ('Bautismos 4', 1, '1800-01-01', 'baptisms', '', '2026-12-26')]


def test_read_so_far_names_the_last_view_and_the_next_one(capsys):
    """A second reader resumes where the first stopped: the last view read, the next to open, and what to record."""
    path = book_log(HANDOVER)
    assert gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 3',
                    '--from', '1789-01-10', '--to', '1789']) == 0
    out, err = capsys.readouterr()
    assert 'image\tdate\tacts\tpriest\trecorded' in out
    assert '42\t1789-03-02\tbaptisms, burials\tVicente\t2026-12-26' in out
    assert 'last view read: image 42 (1789-03-02, recorded 2026-12-26)' in out
    assert 'next view to open: image 43 (no landmark yet' in out
    assert 'resume needs: the date the image shows; the acts it holds, as read; the officiant named on it' in out
    assert '40\t1789-01-10' in out
    assert '60\t1795-06-01' not in out, 'a view outside the range is not part of this stretch'
    assert err == ''


def test_read_so_far_warns_when_the_range_reaches_past_the_log(capsys):
    """The log covers part of the range: saying so keeps a partial stretch from being read as finished."""
    path = book_log(HANDOVER)
    assert gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 3', '--from', '1780', '--to', '1799']) == 0
    out, err = capsys.readouterr()
    assert 'last view read: image 60' in out
    assert 'the range starts before the earliest view recorded (1789-01-10)' in err
    assert 'the range ends after the latest view recorded (1795-06-01)' in err


def test_read_so_far_json_carries_the_same_handover(capsys):
    import json as J
    path = book_log(HANDOVER)
    assert gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 3', '--json']) == 0
    got = J.loads(capsys.readouterr().out)
    assert got['last_view'] == {'image': 60, 'date': '1795-06-01', 'recorded': '2026-12-26'}
    assert got['next_image'] == 61
    assert [v['image'] for v in got['views']] == [40, 41, 42, 60]
    assert got['warnings'] == []


def test_read_so_far_refuses_a_book_with_nothing_recorded(capsys):
    path = book_log(HANDOVER)
    assert gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 9']) == 1
    assert capsys.readouterr().err.strip().endswith('there is nothing to hand over')


def test_read_so_far_refuses_a_range_no_view_falls_in(capsys):
    path = book_log(HANDOVER)
    assert gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 3', '--from', '1700', '--to', '1701']) == 1
    out, err = capsys.readouterr()
    assert out == ''
    assert 'the range cannot be resumed from this log' in err


def test_read_so_far_refuses_a_backwards_range():
    path = book_log(HANDOVER)
    with pytest.raises(SystemExit):
        gb.main(['--log', path, 'read-so-far', '--book', 'Bautismos 3', '--from', '1790', '--to', '1780'])


def test_read_so_far_flags_views_out_of_image_order():
    """Landmarks that go backwards in image order are a fault of the log, and a handover must not hide it."""
    rows = [('Bautismos 3', 10, '1790-01-01', '', '', '2026-12-26'),
            ('Bautismos 3', 11, '1788-01-01', '', '', '2026-12-26')]
    got = gb.read_so_far(gb.views(gb.read_log(book_log(rows)), 'Bautismos 3'))
    assert any('dates go backwards' in w for w in got['warnings'])


def test_a_short_end_date_means_the_end_of_its_period():
    """--to 1789 asks for the whole year: a range written by year or month does not stop on its first day."""
    assert gb.parse_end('1789') == datetime.date(1789, 12, 31)
    assert gb.parse_end('1789-02') == datetime.date(1789, 2, 28)
    assert gb.parse_end('1789-02-03') == datetime.date(1789, 2, 3)


def test_the_upper_warning_names_the_latest_date_not_the_last_image():
    """The last image of the log need not hold the latest date: the warning names the latest date there is."""
    rows = [('Bautismos 3', 10, '1790-01-01', '', '', '2026-12-26'),
            ('Bautismos 3', 11, '1788-01-01', '', '', '2026-12-26')]
    got = gb.read_so_far(gb.views(gb.read_log(book_log(rows)), 'Bautismos 3'), None, datetime.date(1799, 12, 31))
    assert any('the range ends after the latest view recorded (1790-01-01)' in w for w in got['warnings'])


def test_the_lower_warning_names_the_earliest_date_not_the_first_image():
    """The first image of the log need not hold the earliest date: the warning names the earliest date there is."""
    rows = [('Bautismos 3', 10, '1790-01-01', '', '', '2026-12-26'),
            ('Bautismos 3', 11, '1788-01-01', '', '', '2026-12-26')]
    got = gb.read_so_far(gb.views(gb.read_log(book_log(rows)), 'Bautismos 3'), datetime.date(1787, 1, 1), None)
    assert any('the range starts before the earliest view recorded (1788-01-01)' in w for w in got['warnings'])


FIRST = [('Bautismos 3', 40, '1789-01-10', 'baptisms', 'Vicente', '2026-12-20'),
         ('Bautismos 3', 41, '1789-02-02', 'baptisms', '', '2026-12-20')]
SECOND = [('Bautismos 3', 40, '1789-01-10', 'baptisms, burials', 'Vicente', '2026-12-18'),
          ('Bautismos 3', 42, '1789-03-02', 'baptisms', 'Quirell', '2026-12-27'),
          ('Bautismos 4', 1, '1800-01-01', 'baptisms', '', '2026-12-27')]


def test_merge_unites_two_logs_one_row_per_view_and_keeps_the_earliest_seen(tmp_path, capsys):
    """Two readers' logs become one: a view both read keeps the row read first, and the disagreement is named."""
    out = tmp_path / 'merged.tsv'
    assert gb.main(['merge', book_log(FIRST), book_log(SECOND), '--out', str(out)]) == 0
    text, err = capsys.readouterr()
    rows = gb.read_log(str(out))
    assert [(r['book'], r['image'], r['date'], r['acts'], r['seen']) for r in rows] == [
        ('Bautismos 3', '40', '1789-01-10', 'baptisms, burials', '2026-12-18'),
        ('Bautismos 3', '41', '1789-02-02', 'baptisms', '2026-12-20'),
        ('Bautismos 3', '42', '1789-03-02', 'baptisms', '2026-12-27'),
        ('Bautismos 4', '1', '1800-01-01', 'baptisms', '2026-12-27'),
    ]
    assert 'merged 2 logs: 5 rows read, 1 of them on a view another log already had, 4 rows in' in text
    assert 'Bautismos 3 image 40 (1789-01-10): the two logs disagree on acts' in err
    assert 'kept the row read earliest (2026-12-18)' in err


def test_merge_never_writes_over_a_log_it_is_merging(tmp_path):
    a = book_log(FIRST)
    with pytest.raises(SystemExit) as refused:
        gb.main(['merge', a, book_log(SECOND), '--out', a])
    assert 'refusing to write over' in str(refused.value)
    assert [r['image'] for r in gb.read_log(a)] == ['40', '41'], 'the log being merged is untouched'


def test_merge_refuses_a_file_that_is_not_a_log(tmp_path, capsys):
    other = tmp_path / 'notes.tsv'
    other.write_text('book\timage\nBautismos 3\t40\n', encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['merge', book_log(FIRST), str(other), '--out', str(tmp_path / 'm.tsv')])
    assert 'not a gwt-books log' in str(refused.value)


def test_merge_takes_an_older_log_that_stops_at_note(tmp_path, capsys):
    """The same rule as the other commands: a log that stops at note is read, so merge takes it."""
    old = tmp_path / 'old.tsv'
    old.write_text('book\timage\tdate\tnote\nBautismos 3\t42\t1789-03-03\tzorvalo\n', encoding='utf-8')
    out = tmp_path / 'm.tsv'
    assert gb.main(['merge', str(old), book_log(FIRST), '--out', str(out)]) == 0
    rows = gb.read_log(str(out))
    assert [r['image'] for r in rows] == ['40', '41', '42']
    assert rows[-1]['note'] == 'zorvalo', 'the view only the older log had is kept as it was'
    assert len(open(str(out), encoding='utf-8').readline().rstrip('\n').split('\t')) == len(gb.COLUMNS)


def test_the_book_size_is_recorded_once_and_next_uses_it(tmp_path, capsys):
    log = str(tmp_path / 'libros.tsv')
    gb.main(['--log', log, 'add', '--book', 'Bautismos 3', '--image', '214', '--date', '1789-04-11'])
    capsys.readouterr()
    assert gb.main(['--log', log, 'total', '--book', 'Bautismos 3', '--total', '640']) == 0
    assert 'recorded' in capsys.readouterr().out
    assert (tmp_path / 'totales.tsv').read_text(encoding='utf-8') == 'Bautismos 3\t640\n'
    gb.main(['--log', log, 'next', '--book', 'Bautismos 3', '--target', '1790'])
    out = capsys.readouterr().out
    assert 'to image 640' in out, 'the recorded size bounds the zone without --total'


def test_an_explicit_total_still_wins_over_the_recorded_one(tmp_path, capsys):
    log = str(tmp_path / 'libros.tsv')
    gb.main(['--log', log, 'add', '--book', 'Bautismos 3', '--image', '214', '--date', '1789-04-11'])
    gb.main(['--log', log, 'total', '--book', 'Bautismos 3', '--total', '640'])
    capsys.readouterr()
    gb.main(['--log', log, 'next', '--book', 'Bautismos 3', '--target', '1790', '--total', '300'])
    assert 'to image 300' in capsys.readouterr().out


def test_a_size_below_an_image_already_read_is_refused_when_it_is_recorded(tmp_path, capsys):
    log = str(tmp_path / 'libros.tsv')
    gb.main(['--log', log, 'add', '--book', 'Bautismos 3', '--image', '100', '--date', '1789-04-11'])
    capsys.readouterr()
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', log, 'total', '--book', 'Bautismos 3', '--total', '50'])
    assert '--total 50 is below image 100' in str(refused.value)
    assert not (tmp_path / 'totales.tsv').exists(), 'nothing is recorded when the size cannot be right'


def test_a_recorded_size_that_is_not_a_number_is_refused(tmp_path):
    log = str(tmp_path / 'libros.tsv')
    gb.main(['--log', log, 'add', '--book', 'Bautismos 3', '--image', '214', '--date', '1789-04-11'])
    (tmp_path / 'totales.tsv').write_text('Bautismos 3\tmuchas\n', encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', log, 'next', '--book', 'Bautismos 3', '--target', '1790'])
    assert 'totales.tsv' in str(refused.value) and 'line 1' in str(refused.value)


def test_merge_needs_two_logs(tmp_path, capsys):
    with pytest.raises(SystemExit) as refused:
        gb.main(['merge', book_log(FIRST), '--out', str(tmp_path / 'm.tsv')])
    assert 'at least two logs' in str(refused.value)


def test_a_merged_log_is_what_the_next_reader_resumes_from(tmp_path, capsys):
    out = tmp_path / 'merged.tsv'
    assert gb.main(['merge', book_log(FIRST), book_log(SECOND), '--out', str(out)]) == 0
    capsys.readouterr()
    assert gb.main(['--log', str(out), 'read-so-far', '--book', 'Bautismos 3']) == 0
    text = capsys.readouterr().out
    assert 'last view read: image 42 (1789-03-02' in text
    assert 'next view to open: image 43' in text


def test_merge_reads_a_short_date_as_the_same_day(tmp_path):
    """1789-04 and 1789-04-01 name one day, so the two logs' rows for it are one view, not two."""
    first = [('Bautismos 3', 40, '1789-04', 'baptisms', '', '2026-12-20')]
    second = [('Bautismos 3', 40, '1789-04-01', 'baptisms', '', '2026-12-21')]
    out = tmp_path / 'merged.tsv'
    assert gb.main(['merge', book_log(first), book_log(second), '--out', str(out)]) == 0
    rows = gb.read_log(str(out))
    assert len(rows) == 1 and rows[0]['seen'] == '2026-12-20'


def test_a_known_total_names_the_last_image_instead_of_the_end_of_the_book(tmp_path, capsys):
    log = str(tmp_path / 'b.tsv')
    gb.main(['--log', log, 'add', '--book', 'B', '--image', '400', '--date', '1900'])
    capsys.readouterr()
    gb.main(['--log', log, 'next', '--book', 'B', '--target', '1950', '--total', '400'])
    out = capsys.readouterr().out
    assert 'image 400 is the last one of the book (--total 400)' in out
FS_LEDGER = ('person_key\tperson_label\tsource\tquery\tdate\tresult\tevidence\tagent\tnext_date\t'
             'control\tark\timage_from\timage_to\treader\tref\tscope\n'
             '\t\t\t\t1789\t2\truns/x.json\tana\t\t\tark:/1\t40\t41\tana\t1\tparish\n')


def test_a_foreign_file_is_refused_by_name_not_with_a_traceback(tmp_path):
    """The FamilySearch search ledger has 16 columns and is not a log of views: say so, do not crash."""
    foreign = tmp_path / 'familysearch.tsv'
    foreign.write_text(FS_LEDGER, encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', str(foreign), 'books'])
    assert 'not a gwt-books log' in str(refused.value)
    assert str(foreign) in str(refused.value)
    assert '16 columns' in str(refused.value)


def test_a_row_whose_image_is_not_a_number_names_the_line(tmp_path):
    log = tmp_path / 'libros.tsv'
    log.write_text('\t'.join(gb.COLUMNS) + '\nBautismos 3\t40\t1789-01-10\t\t2026-12-20\t\t\n'
                   'Bautismos 3\t\t1789-02-02\t\t2026-12-20\t\t\n', encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', str(log), 'books'])
    assert 'line 3' in str(refused.value) and 'whole image number' in str(refused.value)


def test_a_superscript_or_a_foreign_digit_in_the_image_is_refused_not_crashed(tmp_path):
    """isdigit() says yes to a superscript two and int() then raises: the row is refused by name instead."""
    for image in ('²', '١٢'):
        log = tmp_path / 'libros.tsv'
        log.write_text('\t'.join(gb.COLUMNS) + f'\nBautismos 3\t{image}\t1789-01-10\t\t2026-12-20\t\t\n',
                       encoding='utf-8')
        with pytest.raises(SystemExit) as refused:
            gb.main(['--log', str(log), 'books'])
        assert 'line 2' in str(refused.value) and 'whole image number' in str(refused.value)


def test_an_old_log_still_reads_and_a_row_with_extra_columns_is_refused(tmp_path):
    old = tmp_path / 'old.tsv'
    old.write_text('book\timage\tdate\tnote\tseen\nBautismos 3\t40\t1789-01-10\t\t2026-12-20\n', encoding='utf-8')
    assert gb.main(['--log', str(old), 'books']) == 0
    wide = tmp_path / 'wide.tsv'  # a header with one column too many is not a log either
    wide.write_text('\t'.join(gb.COLUMNS) + '\textra\nBautismos 3\t40\t1789-01-10\t\t2026-12-20\t\t\tx\n',
                    encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', str(wide), 'books'])
    assert 'not a gwt-books log' in str(refused.value)
    long_row = tmp_path / 'long.tsv'  # a right header and a row with one cell too many
    cells = ['Bautismos 3', '40', '1789-01-10', '', '2026-12-20'] + [''] * (len(gb.COLUMNS) - 5) + ['extra']
    long_row.write_text('\t'.join(gb.COLUMNS) + '\n' + '\t'.join(cells) + '\n', encoding='utf-8')
    with pytest.raises(SystemExit) as refused:
        gb.main(['--log', str(long_row), 'books'])
    assert f'line 2 has {len(gb.COLUMNS) + 1} columns' in str(refused.value)


class TestDupActsParish:
    """Two books of different parishes on the same date are two acts, not one original seen twice."""

    def row(self, book, image, date, acts='', note=''):
        return dict(book=book, image=image, date=date, acts=acts, note=note, seen='')

    def test_one_date_in_two_parishes_is_not_a_duplicate(self):
        rows = [self.row('DEMO-5MI57', 10, '1750-03-04', 'DEMO-ACTA-1'),
                self.row('DEMO-4E259', 20, '1750-03-04', 'DEMO-ACTA-1')]
        assert gb.dup_acts(rows, {'DEMO-5MI57': 'Almarzo', 'DEMO-4E259': 'Villazul'}) == []

    def test_two_books_of_one_parish_are_still_a_candidate(self):
        rows = [self.row('DEMO-5MI57', 10, '1750-03-04', 'DEMO-ACTA-1'),
                self.row('DEMO-4E259', 20, '1750-03-04', 'DEMO-ACTA-1')]
        got = gb.dup_acts(rows, {'DEMO-5MI57': 'Almarzo', 'DEMO-4E259': 'almarzo'})
        assert len(got) == 1
        assert got[0]['verdict'] == 'one original, several copies'
        assert got[0]['place'] == 'Almarzo'

    def test_a_book_without_a_parish_is_offered_against_every_parish_of_the_day(self):
        rows = [self.row('DEMO-5MI57', 10, '1750-03-04'), self.row('DEMO-4E259', 20, '1750-03-04'),
                self.row('DEMO-LUMBRE', 30, '1750-03-04')]
        got = gb.dup_acts(rows, {'DEMO-5MI57': 'Almarzo', 'DEMO-4E259': 'Villazul'})
        assert [g['place'] for g in got] == ['Almarzo', 'Villazul']
        assert all('DEMO-LUMBRE' in g['books'] for g in got)

    def test_without_the_sheet_the_grouping_by_date_is_the_old_one(self):
        rows = [self.row('DEMO-5MI57', 10, '1750-03-04'), self.row('DEMO-4E259', 20, '1750-03-04')]
        got = gb.dup_acts(rows)
        assert len(got) == 1
        assert got[0]['place'] == '-'

    def test_the_sheet_is_read_by_its_column_names(self):
        import tempfile
        from pathlib import Path
        sheet = Path(tempfile.mkdtemp()) / 'books.tsv'
        sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\n'
                         'DEMO-5MI57\tAlmarzo\t1700\t1800\t640\n'
                         'DEMO-4E259\t\t1700\t1800\t300\n'
                         'DEMO-LUMBRE\n', encoding='utf-8')
        assert gb.book_places(str(sheet)) == {'DEMO-5MI57': 'Almarzo'}
        assert gb.book_places('/no/existe/books.tsv') == {}


def _add(tmp_path, *extra, note='viuda de Juan Perez', image='12'):
    log = str(tmp_path / 'b.tsv')
    return gb.main(['--log', log, 'add', '--book', 'DEMO-1', '--image', image, '--date', '1711-05',
                    '--note', note, *extra]), log


def test_a_reading_that_decides_a_civil_status_is_not_saved_without_its_crop(tmp_path, capsys):
    # "viuda" decide el estado civil: sin recorte no se guarda, y el aviso dice que falta y como darlo
    code, log = _add(tmp_path)
    out, err = capsys.readouterr()
    assert code == 2
    assert not os.path.exists(log), 'sin recorte no se escribe ninguna fila'
    assert 'decides estado civil (viuda)' in err
    assert '--recorte PATH' in err and '--sin-recorte' in err


def test_a_reading_that_decides_a_day_is_not_saved_without_its_crop(tmp_path, capsys):
    code, log = _add(tmp_path, note='entierro el 11 de enero', image='13')
    out, err = capsys.readouterr()
    assert code == 2
    assert 'a day and month' in err
    assert not os.path.exists(log)


def test_sin_recorte_saves_the_reading_and_says_so(tmp_path, capsys):
    code, log = _add(tmp_path, '--sin-recorte')
    out, err = capsys.readouterr()
    assert code == 0
    assert 'noted: DEMO-1 image 12' in out
    assert 'with no crop recorded' in err


def test_a_crop_that_is_there_is_recorded_beside_the_log(tmp_path, capsys):
    crop = tmp_path / 'crop-12.png'
    crop.write_bytes(b'not really a png, but a file with bytes')
    code, log = _add(tmp_path, '--recorte', str(crop))
    out, err = capsys.readouterr()
    assert code == 0
    assert 'noted: DEMO-1 image 12' in out
    rows = open(str(tmp_path / 'recortes.tsv'), encoding='utf-8').read().splitlines()
    assert rows[0] == 'book\timage\tpath\tdate'
    assert rows[1].startswith('DEMO-1\t12\t') and str(crop) in rows[1]


def test_a_crop_that_is_not_there_is_refused_and_nothing_is_written(tmp_path):
    with pytest.raises(SystemExit):
        _add(tmp_path, '--recorte', str(tmp_path / 'nope.png'))
    assert not os.path.exists(str(tmp_path / 'b.tsv'))


def test_a_note_that_decides_nothing_is_saved_as_before(tmp_path, capsys):
    code, log = _add(tmp_path, note='bautismo de un nino', image='14')
    out, err = capsys.readouterr()
    assert code == 0
    assert 'noted: DEMO-1 image 14' in out
    assert err == ''


def test_what_a_note_decides_reads_the_words_of_both_languages():
    assert gb.deciding_facts('femme veufve') == ['estado civil (veufve)']
    assert gb.deciding_facts('casada con Pedro') == ['estado civil (casada)']
    assert gb.deciding_facts('viuda de Juan Perez') == ['estado civil (viuda)']
    assert 'a day and month' in gb.deciding_facts('11 de enero de 1711')
    assert 'a day and month' in gb.deciding_facts('11/01/1711')
    assert 'a day and month' in gb.deciding_facts('6 avril 1676'), 'el acta frances da el dia y el mes sin "de"'
    assert 'a day and month' in gb.deciding_facts('le 12 janvier 1674')
    assert 'a day and month' in gb.deciding_facts('sepulture le 4 mars 1674')
    assert gb.deciding_facts('hijo de Juan y Maria') == [], 'dos nombres de pila no son un apellido'
    assert gb.deciding_facts('bautismo') == []


def test_filiation_is_not_a_civil_status():
    # "fille de Jean" y "femme de Pierre" son filiacion: si saltaran, saltarian en cada bautismo frances
    assert gb.deciding_facts('fille de Jean') == []
    assert gb.deciding_facts('femme de Pierre') == []
    assert gb.deciding_facts('garcon de la paroisse') == []


def test_a_french_month_written_with_its_accent_is_still_a_day():
    # el mismo libro escribe el mes con acento y sin el: la puerta tiene que conocer las dos formas
    for text in ('6 août 1676', '3 février 1801', '12 décembre 1701', '1er août 1801', '6 fevrier 1676',
                 '1.º janvier 1801', '1° janvier 1801'):
        assert gb.day_assertion(text) is True, text
        assert gb.deciding_facts(text) == ['a day and month'], text
    assert gb.day_assertion('vue 12-14') is False


def test_a_range_of_views_is_not_a_day():
    # un log esta lleno de rangos de vistas: vue 12-14, vues 33-44, imagen 12-14 no son una fecha
    assert gb.deciding_facts('vue 12-14') == []
    assert gb.deciding_facts('vues 33-44') == []
    assert gb.deciding_facts('imagen 12-14') == []
    assert gb.deciding_facts('vistas 5-9 y 12-14') == []
    assert gb.day_assertion('11 de enero') is True
    assert gb.day_assertion('11-01') is True, 'sin palabra de vista, un par de numeros puede ser un dia'
    assert gb.day_assertion('vue 12-14') is False
