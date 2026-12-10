"""Strict IIIF batch refusal tests with no live requests."""
import json

import pytest
import requests

from gwt_fetch import cli
from test_fetch import V2


@pytest.mark.parametrize('status', [403, 429])
@pytest.mark.parametrize('native', [False, True])
def test_stops_batch_at_first_refusal(tmp_path, monkeypatch, capsys, status, native):
    manifest_url = 'https://archive.example/manifest'
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response.url = url
        response.status_code = 200 if url == manifest_url else status
        response._content = json.dumps(V2).encode() if url == manifest_url else b''
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, 'get', get)
    monkeypatch.setattr('gwt_fetch.net.time.sleep', lambda _seconds: None)
    args = ['--delay', '0', '--stop-on-refusal', 'iiif', manifest_url, '--out', str(tmp_path)]
    if native:
        args.append('--native')
    assert cli.main(args) == 2
    assert len(calls) == 2
    assert ('/info.json' in calls[1]) == native
    assert f'HTTP {status}' in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def _resp(url, status, body=b'', ctype='image/jpeg', retry_after=None):
    response = requests.Response()
    response.url = url
    response.status_code = status
    response.headers['Content-Type'] = ctype
    if retry_after is not None:
        response.headers['Retry-After'] = retry_after
    response._content = body
    response._content_consumed = True
    return response


def test_without_the_flag_a_403_fails_only_its_page(tmp_path, monkeypatch, capsys):
    """Default stays: a 403 fails that page, the batch goes on to the next canvas."""
    manifest_url = 'https://archive.example/manifest'
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        if url == manifest_url:
            return _resp(url, 200, json.dumps(V2).encode(), 'application/json')
        if '/A/' in url:
            return _resp(url, 403)
        return _resp(url, 200, b'\xff\xd8\xff\xe0fake-jpeg')

    monkeypatch.setattr(requests.Session, 'get', get)
    monkeypatch.setattr('gwt_fetch.net.time.sleep', lambda _seconds: None)
    rc = cli.main(['--delay', '0', 'iiif', manifest_url, '--out', str(tmp_path)])
    assert rc == 1
    assert any('/A/' in u for u in calls)          # the refused page was tried
    assert any('/B/' in u for u in calls)          # ...and the batch still reached the next canvas
    assert any(u.endswith('C.jpg') for u in calls)
    saved = [f for f in tmp_path.iterdir() if f.name != 'manifest.tsv']
    assert len(saved) == 2                       # the two pages that answered are saved
    assert '403' in capsys.readouterr().err


def test_without_the_flag_a_429_is_retried(tmp_path, monkeypatch):
    """Default stays: a 429 waits and tries again instead of stopping the batch."""
    manifest_url = 'https://archive.example/manifest'
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        if url == manifest_url:
            return _resp(url, 200, json.dumps(V2).encode(), 'application/json')
        if '/A/' in url and calls.count(url) == 1:
            return _resp(url, 429, retry_after='0')
        return _resp(url, 200, b'\xff\xd8\xff\xe0fake-jpeg')

    monkeypatch.setattr(requests.Session, 'get', get)
    monkeypatch.setattr('gwt_fetch.net.time.sleep', lambda _seconds: None)
    rc = cli.main(['--delay', '0', 'iiif', manifest_url, '--out', str(tmp_path)])
    assert rc == 0
    first_a = next(u for u in calls if '/A/' in u)
    assert calls.count(first_a) == 2               # the refused URL was retried once
    assert len([f for f in tmp_path.iterdir() if f.name != 'manifest.tsv']) == 3


def test_stop_on_refusal_is_rejected_outside_iiif(monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail('a non-IIIF command tried to create a client')

    monkeypatch.setattr('gwt_fetch.net.Client', unexpected)
    with pytest.raises(SystemExit) as exc:
        cli.main(['--stop-on-refusal', 'viewmap'])
    assert exc.value.code == 2
    assert '--stop-on-refusal is only supported for iiif' in capsys.readouterr().err
