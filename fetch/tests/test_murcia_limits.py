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
    def round_(args, client, store, book, pending, prev):
        calls.append(('round', list(pending)))
        return [1] if len(calls) == 1 else []

    monkeypatch.setattr(murcia, '_fetch_round', round_)
    monkeypatch.setattr(murcia.time, 'sleep', lambda seconds: calls.append(('sleep', seconds)))
    args = cli.parser().parse_args([
        'murcia', 'pages', '9999001', '--pages', '1', '--retry-wait=0.25', '--out', str(tmp_path)])
    assert murcia.run_pages(args, NoRequests()) == 0
    assert calls == [('round', [1]), ('sleep', 0.25), ('round', [1])]
