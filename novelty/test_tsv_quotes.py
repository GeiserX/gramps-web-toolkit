"""A quote or a byte order mark in a cell must not make rows disappear. Invented data."""
import pytest

import gwt_clues
import gwt_coverage
import gwt_sponsors


def cover(path, **kw):
    return gwt_coverage.add(path, dict({'book': 'DEMO-1', 'ark': 'A', 'result': 'vacio'}, **kw))


def test_a_quote_in_the_coverage_log_keeps_the_later_rows(tmp_path):
    path = str(tmp_path / 'cov.tsv')
    cover(path, images='1', place='"Demo')
    assert cover(path, images='2') and cover(path, images='3')
    assert [r['images'] for r in gwt_coverage.seen(path, images='3')] == ['3']


def test_a_quote_in_a_clue_keeps_the_later_clues(tmp_path):
    path = str(tmp_path / 'clues.tsv')
    for n, note in enumerate(['"nota', '', ''], 1):
        gwt_clues.add(path, {'person': f'Demo {n}', 'book': 'B', 'image': str(n), 'state': 'clue', 'note': note})
    assert len(gwt_clues.read(path)) == 3


def test_a_book_is_matched_by_whole_words(tmp_path):
    path = str(tmp_path / 'cov.tsv')
    cover(path, book='DEMO-10 bautismos', images='1')
    assert not gwt_coverage.seen(path, book='DEMO-1')
    assert gwt_coverage.seen(path, book='demo-10')


def write(tmp_path, text):
    path = tmp_path / 'rows.tsv'
    path.write_text(text, encoding='utf-8')
    return str(path)


def test_an_unclosed_quote_in_the_sponsor_rows_stops(tmp_path, capsys):
    path = write(tmp_path, 'child\tfather\tgodfather\nAna\t"J\tLuis\nEva\tJ\tLuis\n')
    assert gwt_sponsors.main(['sponsors', '--rows', path]) == 2
    assert 'gwt-sponsors' in capsys.readouterr().err


def test_an_unrecognised_sponsor_column_is_said(tmp_path, capsys):
    gwt_sponsors.read_rows(write(tmp_path, '\ufeffchild\tgodmothr\nAna\tMaria\n'))
    assert "'godmothr'" in capsys.readouterr().err
