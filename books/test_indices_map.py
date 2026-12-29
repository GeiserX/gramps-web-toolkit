"""The index map kept outside the repository. Every parish here is invented."""
import pytest

import gwt_books

HEAD = '\t'.join(gwt_books.INDEX_COLUMNS) + '\n'
ROW = 'DEMO-Parish\tbodas\t1700\t1750\tindex\talfabetico\tDEMO-1\t2026-01-01\n'


def write(tmp_path, text):
    path = tmp_path / 'indices.tsv'
    path.write_text(text, encoding='utf-8')
    return str(path)


def test_the_path_comes_from_the_environment(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('GWT_INDICES', write(tmp_path, HEAD + ROW))
    assert gwt_books.main(['indices', '--parish', 'demo-parish', '--year', '1710']) == 0
    assert 'DEMO-1' in capsys.readouterr().out


@pytest.mark.parametrize('row', [ROW.replace('1700\t1750', '1750\t1700'), ROW.replace('DEMO-Parish', ' '),
                                 ROW.replace('\tindex\t', '\tmaybe\t')])
def test_a_bad_row_stops_with_its_line(tmp_path, row):
    with pytest.raises(SystemExit, match='line 2'):
        gwt_books.load_indices(write(tmp_path, HEAD + row))


def test_a_missing_file_is_said_without_a_traceback(tmp_path):
    with pytest.raises(SystemExit, match='absent.tsv'):
        gwt_books.load_indices(str(tmp_path / 'absent.tsv'))
