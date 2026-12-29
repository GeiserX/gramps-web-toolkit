import datetime, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_sweep as sw

T0 = datetime.datetime(2026, 1, 1, 12, 0, 0)


def run(tmp_path, *argv, at=T0):
    """Run the command. A sweep no longer starts on a catalogue label, so a start records the title page first;
    the tests that care about the rule itself call `raw`."""
    if argv and argv[0] == 'start':
        book = argv[argv.index('--book') + 1]
        raw(tmp_path, 'portada', '--book', book, '--place', 'Villa Brumazul', '--from', '1700', '--to', '1800', at=at)
    sw.main(['--state', str(tmp_path / 's.json'), *argv], at=at)


def raw(tmp_path, *argv, at=T0):
    sw.main(['--state', str(tmp_path / 's.json'), *argv], at=at)


def out(capsys):
    return capsys.readouterr().out


def test_parse_images():
    assert sw.parse_images('1-3,7') == [1, 2, 3, 7]
    for bad in ('', 'a', '3-1', '0', '1-'):
        with pytest.raises(SystemExit):
            sw.parse_images(bad)


def test_batches_resume_after_done(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '25')
    run(tmp_path, 'next', '--book', 'B', '--size', '4')
    assert '1,2,3,4 (25 left)' in out(capsys)
    run(tmp_path, 'done', '--book', 'B', '--images', '1-4,9')
    run(tmp_path, 'next', '--book', 'B', '--size', '3')
    assert '5,6,7 (20 left)' in out(capsys)


def test_first_image_and_finished(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '5', '--first', '4')
    run(tmp_path, 'done', '--book', 'B', '--images', '4-5')
    run(tmp_path, 'next', '--book', 'B')
    assert 'sweep finished' in out(capsys)


def test_done_outside_book_refused(tmp_path):
    run(tmp_path, 'start', '--book', 'B', '--total', '5')
    with pytest.raises(SystemExit):
        run(tmp_path, 'done', '--book', 'B', '--images', '4-6')


def test_pause_blocks_then_expires(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '5')
    run(tmp_path, 'pause', '--hours', '2', '--reason', 'aviso')
    with pytest.raises(SystemExit) as e:
        run(tmp_path, 'next', '--book', 'B', at=T0 + datetime.timedelta(hours=1))
    assert 'PAUSED' in str(e.value) and 'aviso' in str(e.value)
    capsys.readouterr()
    run(tmp_path, 'next', '--book', 'B', at=T0 + datetime.timedelta(hours=2, seconds=1))
    assert 'next batch 1,2,3,4,5' in out(capsys)


def test_resume_lifts_pause(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '3')
    run(tmp_path, 'pause', '--hours', '5', '--reason', 'x')
    run(tmp_path, 'resume')
    run(tmp_path, 'next', '--book', 'B')
    assert 'next batch' in out(capsys)


def test_restart_keeps_done(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '5')
    run(tmp_path, 'done', '--book', 'B', '--images', '1-2')
    run(tmp_path, 'start', '--book', 'B', '--total', '8')
    assert '2 already done' in out(capsys).splitlines()[-1]


def test_unknown_book_and_bad_numbers(tmp_path):
    with pytest.raises(SystemExit):
        run(tmp_path, 'next', '--book', 'Z')
    with pytest.raises(SystemExit):
        run(tmp_path, 'start', '--book', 'B', '--total', '2', '--first', '3')
    run(tmp_path, 'start', '--book', 'B', '--total', '3')
    with pytest.raises(SystemExit):
        run(tmp_path, 'next', '--book', 'B', '--size', '0')
    with pytest.raises(SystemExit):
        run(tmp_path, 'pause', '--hours', '0', '--reason', 'x')


def test_status_lines(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '10')
    run(tmp_path, 'done', '--book', 'B', '--images', '1-3')
    run(tmp_path, 'status')
    o = out(capsys)
    assert 'B: 3 of 10 done' in o and 'not paused' in o
    run(tmp_path, 'pause', '--hours', '1', '--reason', 'r')
    run(tmp_path, 'status', '--book', 'B')
    assert 'PAUSED until' in out(capsys)


def test_pause_end_instant_is_over(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '3')
    run(tmp_path, 'pause', '--hours', '1', '--reason', 'x')
    run(tmp_path, 'next', '--book', 'B', at=T0 + datetime.timedelta(hours=1))
    assert 'next batch' in out(capsys)


def test_second_done_adds_to_first(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '9')
    run(tmp_path, 'done', '--book', 'B', '--images', '1-2')
    run(tmp_path, 'done', '--book', 'B', '--images', '3')
    assert '3 done, 6 left' in out(capsys).splitlines()[-1]


def test_a_shorter_pause_does_not_shorten_a_longer_one(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '3')
    run(tmp_path, 'pause', '--hours', '10', '--reason', 'long')
    run(tmp_path, 'pause', '--hours', '1', '--reason', 'short')
    assert 'pause kept' in out(capsys).splitlines()[-1]
    with pytest.raises(SystemExit) as e:
        run(tmp_path, 'next', '--book', 'B', at=T0 + datetime.timedelta(hours=5))
    assert 'long' in str(e.value)
    run(tmp_path, 'pause', '--hours', '20', '--reason', 'longer')
    with pytest.raises(SystemExit) as e:
        run(tmp_path, 'next', '--book', 'B', at=T0 + datetime.timedelta(hours=15))
    assert 'longer' in str(e.value)


def test_a_pause_that_already_ended_is_replaced(tmp_path, capsys):
    run(tmp_path, 'pause', '--hours', '1', '--reason', 'old')
    run(tmp_path, 'pause', '--hours', '1', '--reason', 'new', at=T0 + datetime.timedelta(hours=3))
    assert 'paused until' in out(capsys).splitlines()[-1]


def test_corrupt_state_gives_a_clear_message(tmp_path):
    (tmp_path / 's.json').write_text('{not json')
    with pytest.raises(SystemExit) as e:
        run(tmp_path, 'status')
    assert 'not a sweep state file' in str(e.value)
    (tmp_path / 's.json').write_text('[1]')
    with pytest.raises(SystemExit):
        run(tmp_path, 'status')


def test_lowering_the_total_drops_done_images_outside(tmp_path, capsys):
    run(tmp_path, 'start', '--book', 'B', '--total', '10')
    run(tmp_path, 'done', '--book', 'B', '--images', '1-10')
    run(tmp_path, 'start', '--book', 'B', '--total', '6')
    assert '6 already done' in out(capsys).splitlines()[-1]
    run(tmp_path, 'status')
    assert 'B: 6 of 6 done' in out(capsys)


def test_an_equal_pause_keeps_the_first_reason(tmp_path, capsys):
    run(tmp_path, 'pause', '--hours', '2', '--reason', 'first')
    run(tmp_path, 'pause', '--hours', '2', '--reason', 'second')
    assert 'pause kept' in out(capsys).splitlines()[-1]
    run(tmp_path, 'status')
    assert 'first' in out(capsys)


def test_json_without_a_books_map_is_refused(tmp_path):
    (tmp_path / 's.json').write_text('{"pause": null}')
    with pytest.raises(SystemExit):
        run(tmp_path, 'status')


def test_a_sweep_does_not_start_on_a_catalogue_label(tmp_path):
    with pytest.raises(SystemExit) as exc:
        raw(tmp_path, 'start', '--book', 'B', '--total', '25')
    assert 'no title page recorded' in str(exc.value)
    assert 'gwt-sweep portada --book B' in str(exc.value), 'the refusal says what to do'


def test_the_title_page_is_recorded_and_then_the_sweep_starts(tmp_path, capsys):
    raw(tmp_path, 'portada', '--book', 'B', '--place', 'Villa Brumazul', '--from', '1695', '--to', '1731',
        '--read-by', 'reader-demo')
    assert 'title page read, Villa Brumazul 1695-1731' in out(capsys)
    raw(tmp_path, 'start', '--book', 'B', '--total', '25')
    assert 'images 1-25' in out(capsys)


def test_a_title_page_needs_a_parish_on_one_line(tmp_path):
    for bad in ('', '   ', 'dos\nlineas'):
        with pytest.raises(SystemExit):
            raw(tmp_path, 'portada', '--book', 'B', '--place', bad, '--from', '1695', '--to', '1731')


def test_a_title_page_needs_years_in_order(tmp_path):
    with pytest.raises(SystemExit):
        raw(tmp_path, 'portada', '--book', 'B', '--place', 'Villa Brumazul', '--from', '1731', '--to', '1695')


def test_a_second_start_keeps_the_title_page(tmp_path, capsys):
    raw(tmp_path, 'portada', '--book', 'B', '--place', 'Villa Brumazul', '--from', '1695', '--to', '1731')
    raw(tmp_path, 'start', '--book', 'B', '--total', '25')
    raw(tmp_path, 'start', '--book', 'B', '--total', '40')  # un segundo start no puede borrar la ficha
    assert 'images 1-40' in out(capsys)
    state = __import__('json').loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert state['books']['B']['portada']['place'] == 'Villa Brumazul'
    assert (state['books']['B']['first'], state['books']['B']['total']) == (1, 40)


def test_a_start_keeps_what_the_book_already_had(tmp_path):
    raw(tmp_path, 'portada', '--book', 'B', '--place', 'Villa Brumazul', '--from', '1695', '--to', '1731')
    raw(tmp_path, 'start', '--book', 'B', '--total', '10')
    raw(tmp_path, 'done', '--book', 'B', '--images', '1-5')
    raw(tmp_path, 'start', '--book', 'B', '--total', '20')
    state = __import__('json').loads((tmp_path / 's.json').read_text(encoding='utf-8'))
    assert state['books']['B']['done'] == [1, 2, 3, 4, 5]
    assert state['books']['B']['portada']['from'] == 1695


def test_a_book_with_a_title_page_but_no_span_is_not_started(tmp_path, capsys):
    raw(tmp_path, 'portada', '--book', 'B', '--place', 'Villa Brumazul', '--from', '1695', '--to', '1731')
    raw(tmp_path, 'next', '--book', 'B')
    printed = out(capsys)
    assert 'not started' in printed, 'a title page alone is not a finished sweep'
    assert 'gwt-sweep start --book B' in printed
