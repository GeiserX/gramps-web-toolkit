"""Strict IIIF batch refusal tests with no live requests."""
import json

import pytest
import requests

from gwt_fetch import cli
from test_fetch import V2


@pytest.mark.parametrize('status', [401, 403, 429])
@pytest.mark.parametrize('flags', [[], ['--stop-on-refusal']])
@pytest.mark.parametrize('native', [False, True])
def test_stops_batch_at_first_refusal(tmp_path, monkeypatch, capsys, status, native, flags):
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
    args = ['--delay', '0', *flags, 'iiif', manifest_url, '--out', str(tmp_path)]
    if native:
        args.append('--native')
    assert cli.main(args) == 2
    assert len(calls) == 2
    assert ('/info.json' in calls[1]) == native
    assert f'HTTP {status}' in capsys.readouterr().err
    assert not list(tmp_path.iterdir())


def test_stop_on_refusal_is_rejected_outside_iiif(monkeypatch, capsys):
    def unexpected(*args, **kwargs):
        pytest.fail('a non-IIIF command tried to create a client')

    monkeypatch.setattr('gwt_fetch.net.Client', unexpected)
    with pytest.raises(SystemExit) as exc:
        cli.main(['--stop-on-refusal', 'viewmap'])
    assert exc.value.code == 2
    assert '--stop-on-refusal is only supported for iiif' in capsys.readouterr().err


@pytest.mark.parametrize("status,headers,native", [
    (503, {"Retry-After": "120"}, False),
    (200, {"Content-Type": "text/html"}, False),
    (200, {"Content-Type": "text/html"}, True),
])
def test_unexpected_html_or_retry_after_stops_the_batch(tmp_path, monkeypatch, status, headers, native):
    calls = []

    def get(self, url, **kwargs):
        calls.append(url)
        response = requests.Response()
        response.status_code = 200 if len(calls) == 1 else status
        response._content = json.dumps(V2).encode() if len(calls) == 1 else b"<html>stop</html>"
        if len(calls) > 1:
            response.headers.update(headers)
        response._content_consumed = True
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr("gwt_fetch.net.time.sleep", lambda seconds: None)
    args = ["iiif", "https://archive.example/manifest", "--out", str(tmp_path)]
    assert cli.main(args + (["--native"] if native else [])) in (1, 2)
    assert len(calls) == 2
    assert not list(tmp_path.iterdir())


def test_delay_floor_and_invalid_values(monkeypatch):
    delays = []
    monkeypatch.setattr(cli.iiif, "run", lambda args, client: delays.append(client.delay) or 0)
    for value in ["0", "3"]:
        assert cli.main(["--delay", value, "iiif", "https://example.org"]) == 0
    for value in ["-1", "nan", "inf"]:
        with pytest.raises(SystemExit):
            cli.main(["--delay", value, "iiif", "https://example.org"])
    assert delays == [1.0, 3.0]
