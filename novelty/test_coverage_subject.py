"""A coverage row says what was read. Invented data."""
import gwt_coverage


def test_a_row_with_no_book_and_no_ark_is_refused(tmp_path, capsys):
    path = str(tmp_path / 'cov.tsv')
    assert gwt_coverage.main(['add', '--file', path, '--result', 'vacio']) == 2
    assert '--book or --ark' in capsys.readouterr().err
    assert gwt_coverage.main(['add', '--file', path, '--ark', 'A', '--result', 'vacio']) == 0
