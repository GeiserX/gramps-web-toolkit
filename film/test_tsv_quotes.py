"""A quote in a cell must not hide the following rows of a film sheet. Invented data."""
import gwt_film


def test_every_volume_row_is_read(tmp_path):
    path = tmp_path / 'volumes.tsv'
    path.write_text('film\tfirst\tlast\ttomo\twaypoint\n1\t1\t9\t"T\tW1\n1\t10\t20\tU\tW2\n', encoding='utf-8')
    assert gwt_film.volumes(str(path), '1', 15) == [('U', 'W2')]
