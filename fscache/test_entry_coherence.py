import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

import gwt_fscache as C

URL = 'https://example.org/ark:/61903/1:1:DEMO'


def stored(tmp_path, headers=None):
    cache = C.FSCache(str(tmp_path), clock=lambda: 132.0)
    assert cache.store('GET', URL, headers, None, 200, {}, b'abc')
    _, meta, body = cache._paths(cache.key('GET', URL, headers, None))
    return cache, Path(meta), Path(body)


@pytest.mark.parametrize('index,payload', [(0, None), (1, None), (0, b'[]'), (0, b'{'), (0, b'\xff'),
                                          (1, b'def'), (1, b'ab')])
def test_cache_rejects_dangling_or_changed_content(tmp_path, index, payload):
    cache, meta, body = stored(tmp_path)
    p = (meta, body)[index]
    if payload is None:
        p.unlink()
    else:
        p.write_bytes(payload)
    assert cache.lookup('GET', URL) is None


@pytest.mark.parametrize('change', [dict(entry_key='wrong'), dict(method='POST'), dict(url=URL + 'wrong'),
                                    dict(status=403), dict(status=200.0), dict(headers=[]),
                                    dict(headers={'X-Demo': 24}), dict(headers={'Set-Cookie': 'not-for-disk'}),
                                    dict(fetched=float('nan')), dict(fetched=True), dict(fetched='100'),
                                    dict(fetched=10**1000), dict(body_size=True), dict(body_size=4),
                                    dict(body_sha256=None)])
def test_cache_rejects_incoherent_metadata(tmp_path, change):
    cache, meta, _ = stored(tmp_path)
    meta.write_text(json.dumps(dict(json.loads(meta.read_text()), **change)))
    assert cache.lookup('GET', URL) is None


def test_legacy_metadata_is_cold_without_an_offline_network_call(tmp_path, capsys):
    headers = {'accept': 'application/json'}
    cache, meta, _ = stored(tmp_path, headers)
    data = json.loads(meta.read_text())
    for field in ('entry_key', 'body_size', 'body_sha256'):
        data.pop(field, None)
    meta.write_text(json.dumps(data))
    network = Mock(return_value=(200, {}, b'def'))
    assert C.main(['--dir', str(tmp_path), 'get', '--offline', URL], fetcher=network) == 4
    assert not capsys.readouterr().out
    network.assert_not_called()
    assert cache.fetch('GET', URL, headers, None, network)[2] == b'def'
    assert cache.fetch('GET', URL, headers, None, network)[2] == b'def'
    network.assert_called_once()


def test_metadatas_for_distinct_request_headers_are_not_interchangeable(tmp_path):
    a, b = {'Accept': 'application/json'}, {'Accept': 'image/png'}
    cache, meta_a, _ = stored(tmp_path, a)
    _, meta_b, _ = stored(tmp_path, b)
    meta_b.write_bytes(meta_a.read_bytes())
    assert cache.lookup('GET', URL, b) is None
    assert cache.lookup('GET', URL, a) == (200, {}, b'abc')


def test_a_future_timestamp_cannot_revive_a_stale_entry(tmp_path, capsys):
    instant = [132]
    headers = {'accept': 'application/json'}
    cache = C.FSCache(str(tmp_path), rules=(), default_ttl=30, clock=lambda: instant[0])
    assert cache.store('GET', URL, headers, None, 200, {}, b'old')
    assert cache.lookup('GET', URL, headers) == (200, {}, b'old')
    instant[0] = 162
    assert cache.lookup('GET', URL, headers) == (200, {}, b'old')  # the existing TTL boundary remains inclusive
    instant[0] = 163
    assert cache.lookup('GET', URL, headers) is None
    _, path, _ = cache._paths(cache.key('GET', URL, headers))
    meta = Path(path)
    data = json.loads(meta.read_text())
    data['fetched'] = 10**12  # only this field changes; the body/digest still agree
    meta.write_text(json.dumps(data))
    network = Mock(return_value=(200, {}, b'fresh'))
    with patch.object(C, 'FSCache', return_value=cache):
        assert C.main(['--dir', str(tmp_path), 'get', '--offline', URL], fetcher=network) == 4
    network.assert_not_called()
    assert not capsys.readouterr().out
    assert cache.fetch('GET', URL, headers, None, network) == (200, {}, b'fresh')
    network.assert_called_once_with('GET', URL, headers, None)
    assert cache.lookup('GET', URL, headers) == (200, {}, b'fresh') and json.loads(meta.read_text())['fetched'] == 163
