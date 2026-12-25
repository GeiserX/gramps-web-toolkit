"""Synthetic transports and concurrent file writers for the shared reader."""
import http.client
import io
import os
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from test_gwt_read import Base, FakeGate, Resp
import gwt_read
import gwt_reader


class Transport(Base):
    def test_redirects_drop_credentials_only_when_leaving_the_origin(self):
        for scheme, url, same in [('https', 'https://source.example/next', True),
                                  ('https', 'https://source.example:443/next', True),
                                  ('http', 'http://source.example:80/next', True),
                                  ('https', 'https://other.example/', False),
                                  ('https', 'http://source.example/', False),
                                  ('https', 'https://source.example:444/', False)]:
            def redirect(opener, req, timeout):
                handler = next(h for h in opener.handlers if isinstance(h, urllib.request.HTTPRedirectHandler))
                target = handler.redirect_request(req, None, 302, '', {}, url)
                self.assertEqual(target.get_header('Authorization'), 'Bearer test' if same else None)
                self.assertEqual(target.get_header('X-api-key'), 'example' if same else None)
                self.assertEqual(target.get_header('Accept'), 'text/plain')
                return Resp(200, b'body', url=url)

            with patch.object(urllib.request.OpenerDirector, 'open', redirect):
                fetch = gwt_read.urllib_fetcher('test', 'example')
                _, headers, _ = fetch('GET', scheme + '://source.example/', {'X-API-KEY': 'example', 'accept': 'text/plain'}, None)
            self.assertEqual(headers[gwt_read.FINAL_URL_HEADER], url)

    def test_protocol_failures_are_transient_including_a_cut_error_body(self):
        class Broken(io.BytesIO):
            def read(self):
                raise http.client.IncompleteRead(b'')

        for failure in (http.client.BadStatusLine('broken'), http.client.IncompleteRead(b''),
                        urllib.error.HTTPError('https://source.example', 503, 'busy', {}, Broken())):
            def fail(req, timeout):
                raise failure
            code, _, text = self.search(fail, FakeGate())
            self.assertEqual((code, self.out_files()), (8, []), text)

    def test_json_with_a_page_predicate_checks_wall_markers_first(self):
        data = b'{"message":"captcha"}'
        self.assertEqual(gwt_reader.classify_answer(200, {}, data, page=lambda text: True), 'wall')
        self.assertEqual(gwt_reader.classify_answer(200, {}, data, expect=lambda doc: True), 'ok')


def test_two_writers_use_distinct_files_beside_the_destination(tmp_path):
    target = tmp_path / 'same.json'
    barrier = threading.Barrier(2)
    replace = os.replace

    def together(src, dst):
        assert Path(src).parent.resolve() == tmp_path.resolve()
        barrier.wait(timeout=10)
        replace(src, dst)

    with patch.object(os, 'replace', together), ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda data: gwt_reader.write_atomic(str(target), data), ['first', 'second']))
    assert target.read_text() in ('first', 'second')
    assert list(tmp_path.iterdir()) == [target]


def test_manifest_lock_covers_the_read_and_the_replacement(tmp_path):
    import fcntl
    manifest = tmp_path / 'manifest.tsv'
    read, write = gwt_reader.read_manifest, gwt_reader.write_atomic

    def check_lock(fn):
        def wrapped(*args):
            fd = os.open(tmp_path, os.O_RDONLY)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return fn(*args)
                raise AssertionError('manifest merge is unlocked')
            finally:
                os.close(fd)
        return wrapped

    with patch.object(gwt_reader, 'read_manifest', check_lock(read)), patch.object(gwt_reader, 'write_atomic', check_lock(write)):
        for name in ['one', 'two']:
            gwt_reader.write_manifest(manifest, [{'file': name}])
    assert [r['file'] for r in read(manifest)] == ['one', 'two']


def test_reader_output_permissions_follow_umask(tmp_path):
    path = tmp_path / 'archive.json'
    for mask in (0o022, 0o027, 0o077):
        old = os.umask(mask)
        try:
            gwt_reader.write_atomic(str(path), 'example')
            assert (path.stat().st_mode & 0o777) == (0o666 & ~mask)
        finally:
            os.umask(old)


def test_undo_forgets_the_cache_when_a_staged_file_is_already_gone(tmp_path):
    cache = Mock()
    other = tmp_path / 'other.part'
    other.write_text('example')
    key = ('GET', 'https://source.example/', {}, None)
    gwt_read._undo([(tmp_path / 'gone.part', 'one'), (other, 'two')], cache, [key])
    assert not other.exists()
    cache.forget.assert_called_once_with(*key)
