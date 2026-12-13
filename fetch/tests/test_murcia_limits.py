"""Local page selection, independent of Pillow."""
import argparse

import pytest

from gwt_fetch import murcia


class NoRequests:
    def get(self, *args, **kwargs):
        pytest.fail("page requested for an invalid selection")


def test_pages_refuses_huge_span_before_enumeration(monkeypatch, tmp_path, capsys):
    def forbidden_range(*args):
        pytest.fail('oversized selection was expanded')

    monkeypatch.setattr(murcia, 'range', forbidden_range, raising=False)
    for task, mode in ((murcia.run_pages, 'pages'), (murcia.run_sheet, 'sheet')):
        out = tmp_path / mode
        client = NoRequests()
        args = argparse.Namespace(id='9999001', pages='1-1000000000000', out=str(out), list=False)
        with pytest.raises(SystemExit, match='most one run takes is 200 pages'):
            task(args, client)
        assert not out.exists()
    assert not capsys.readouterr().out


def test_pages_cap_counts_unique_pages_in_first_requested_order():
    assert murcia.pages_of('101-200,1-105,200') == [*range(101, 201), *range(1, 101)]
    with pytest.raises(SystemExit, match='most one run takes is 200 pages'):
        murcia.pages_of('101-200,1-105,201')


@pytest.mark.parametrize('invalid', ['nan', 'inf', '+inf', '-inf'])
def test_nonfinite_retry_wait_is_rejected_before_download(invalid, tmp_path, capsys):
    from gwt_fetch import cli

    out = tmp_path / 'downloads'
    args = cli.parser().parse_args([
        'murcia', 'pages', '9999001', '--pages', '1', f'--retry-wait={invalid}', '--out', str(out)])
    assert murcia.run_pages(args, NoRequests()) == 2
    result = capsys.readouterr()
    assert not result.out and '--retry-wait' in result.err and not out.exists()


def test_fractional_retry_wait_reaches_only_the_second_round(monkeypatch, tmp_path):
    from gwt_fetch import cli

    calls = []
    def round_(client, store, book, pending, selected=(), gaps=None):
        calls.append(('round', list(pending)))
        return [1] if len(calls) == 1 else []

    monkeypatch.setattr(murcia, '_fetch_round', round_)
    monkeypatch.setattr(murcia.time, 'sleep', lambda seconds: calls.append(('sleep', seconds)))
    args = cli.parser().parse_args([
        'murcia', 'pages', '9999001', '--pages', '1', '--retry-wait=0.25', '--out', str(tmp_path)])
    assert murcia.run_pages(args, NoRequests()) == 0
    assert calls == [('round', [1]), ('sleep', 0.25), ('round', [1])]


@pytest.mark.parametrize('invalid', ['٩٩٩٩٠٠١', '９９９９００１', '999٩001'])
def test_murcia_book_rejects_non_ascii_digits_before_any_output(invalid, tmp_path, capsys):
    for task in (murcia.run_pages, murcia.run_sheet):
        dest = tmp_path / task.__name__
        args = argparse.Namespace(id=invalid, pages='1', out=str(dest), list=True, threads=1)
        with pytest.raises(SystemExit, match='not a book id'):
            task(args, NoRequests())
        assert not dest.exists()
    assert not capsys.readouterr().out


@pytest.mark.parametrize(('raw', 'padded'), [(' 9876 ', '0000009876'), ('9876543210', '9876543210')])
def test_murcia_book_preserves_ascii_bounds_and_list_url(raw, padded, tmp_path, capsys):
    args = argparse.Namespace(id=raw, pages='1', out=str(tmp_path / 'unused'), list=True)
    assert murcia.run_pages(args, NoRequests()) == 0
    assert capsys.readouterr().out == f'1\t{murcia.BASE}?query=id:%22{padded}%22&page=1&jpeg=true\n'
    assert not (tmp_path / 'unused').exists()
