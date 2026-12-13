import datetime, os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_sweep as sw

T0 = datetime.datetime(2026, 1, 1, 12, 0, 0)


def run(tmp_path, *argv, at=T0):
    sw.main(['--state', str(tmp_path / 's.json'), *argv], at=at)


def out(capsys):
    return capsys.readouterr().out


def test_parse_images():
    assert sw.parse_images('1-3,7,2-4', 1, 10) == [1, 2, 3, 4, 7]
    for bad in ('', 'a', '3-1', '0', '1-'):
        with pytest.raises(SystemExit):
            sw.parse_images(bad, 1, 10)


def test_a_huge_range_is_refused_before_it_is_expanded(monkeypatch):
    def no_range(*_):
        raise AssertionError('the range was expanded')
    monkeypatch.setattr(sw, 'range', no_range, raising=False)
    for bad in ('1-1000000000', '2-5', '3-5'):
        with pytest.raises(SystemExit, match='outside the book'):
            sw.parse_images(bad, 4, 100)


def test_a_command_waits_for_the_one_already_holding_the_state(tmp_path, capsys):
    import threading
    run(tmp_path, 'start', '--book', 'B', '--total', '5')
    with open(str(tmp_path / 's.json') + '.lock', 'a', encoding='utf-8') as held:
        sw.lock(held)
        worker = threading.Thread(target=run, args=(tmp_path, 'pause', '--hours', '2', '--reason', 'aviso'))
        worker.start()
        worker.join(0.3)
        assert worker.is_alive()  # the pause waits for the lock instead of reading a state about to change
    worker.join(5)
    assert not worker.is_alive()
    run(tmp_path, 'status')
    assert 'PAUSED until' in out(capsys)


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
