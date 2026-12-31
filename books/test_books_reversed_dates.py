"""A book with dates out of order gives no reliable search window."""
import pytest

import gwt_book_queue as queue
import gwt_books as books


@pytest.mark.parametrize('command,code', [('next', 1), ('status', 0), ('show', 0)])
def test_first_reversal_in_image_order_replaces_the_search_window(command, code, tmp_path, capsys):
    log = tmp_path / 'marks.tsv'
    log.write_text('book\timage\tdate\tnote\nB\t100\t1800\nB\t5\t1790\nB\t110\t1795\nB\t10\t1850\n')
    assert books.main(['--log', str(log), command, '--book', 'B', '--target', '1825']) == code
    out = capsys.readouterr().out
    assert 'dates go backwards from image 10 (1850-01-01) to image 100 (1800-01-01)' in out
    assert 'next to each other' not in out and 'remaining zone' not in out
    assert 'open image' not in out and 'target 1825: from image' not in out


def test_reversal_blocks_queue_and_zone_even_for_a_target_outside_the_pair():
    log = [dict(book='B', image='10', date='1850', note=''), dict(book='B', image='100', date='1800', note='')]
    image, why = queue.next_image(log, dict(book='B', total=200), 1860)
    assert image is None and 'dates go backwards' in why
    assert books.zone(books.landmarks(log, 'B'), books.parse_date('1860'), 200) is None


def test_correcting_a_landmark_to_the_same_date_restores_the_search():
    log = [dict(book='B', image=i, date=d, note='') for i, d in [(10, '1850'), (100, '1800'), (100, '1850')]]
    image, _ = queue.next_image(log, dict(book='B', total=200), 1860)
    assert image == 150
