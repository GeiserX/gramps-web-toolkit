"""A candidates file that would be read as nobody stops instead. Invented data."""
import pytest

import gwt_siblings


def write(tmp_path, text):
    path = tmp_path / 'candidates.tsv'
    path.write_text(text, encoding='utf-8')
    return str(path)


def test_a_misspelled_header_stops(tmp_path):
    with pytest.raises(ValueError, match='person'):
        gwt_siblings.read_candidates(write(tmp_path, 'persona\tnote\nI1\t\n'))


def test_a_quote_in_a_note_keeps_the_later_people(tmp_path):
    assert gwt_siblings.read_candidates(write(tmp_path, 'person\tnote\nI1\t"x\nI2\t\n')) == ['I1', 'I2']
