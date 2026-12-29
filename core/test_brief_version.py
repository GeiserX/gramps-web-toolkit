"""gwt-brief says whether there is a newer version in every case."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gwt_core import brief


def patch(monkeypatch, state, said='', fetched=''):
    monkeypatch.setattr(brief.stalecopy, 'checkout', lambda start: 'repo')
    monkeypatch.setattr(brief.stalecopy, 'state', lambda repo: {'state': state})
    monkeypatch.setattr(brief.stalecopy, '_git', lambda repo, *args: fetched)
    monkeypatch.setattr(brief, 'stale_line', lambda start=None: said)


def test_current_behind_and_unknown(monkeypatch):
    patch(monkeypatch, 'current')
    assert 'as last fetched' in brief.version_line()
    assert 'up to date' in brief.version_line(fetch=True)
    patch(monkeypatch, 'behind', said='gwt: behind')
    assert brief.version_line() == 'gwt: behind'
    patch(monkeypatch, 'unknown')
    assert 'cannot tell' in brief.version_line()


def test_a_failed_fetch_is_not_up_to_date(monkeypatch):
    patch(monkeypatch, 'current', fetched=None)
    assert 'fetch failed' in brief.version_line(fetch=True)


def test_an_installed_package_says_how_to_update(monkeypatch):
    monkeypatch.setattr(brief.stalecopy, 'checkout', lambda start: None)
    assert 'pipx upgrade' in brief.version_line()
