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
