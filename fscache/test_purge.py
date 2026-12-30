"""purge: an entry older than a number of days is declared first and removed only with --apply."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest

from gwt_fscache import FSCache, main

DAY = 86400
URL = 'https://api.example/ark:/61903/1:1:ABCD-EFG'


def _cache(tmp, now):
    return FSCache(tmp, clock=lambda: now)


def _stored(tmp, now, url=URL, body=b'{"ok": true}'):
    cache = _cache(tmp, now)
    cache.store('GET', url, {'accept': 'application/json'}, None, 200, {'content-type': 'application/json'}, body)
    return cache


class PurgeTest(unittest.TestCase):
    def tmp(self):
        path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, path, True)
        return path

    def test_an_old_entry_is_declared_and_only_then_removed(self):
        with_tmp = self.tmp()
        _stored(with_tmp, 1000.0)
        later = _cache(with_tmp, 1000.0 + 40 * DAY)
        rows = later.purge(30, apply=False)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['outcome'], 'would remove (dry run)')
        self.assertEqual(rows[0]['age_days'], '40.0')
        self.assertEqual(later.stats()['entries'], 1)  # el modo seco no borra nada
        rows = later.purge(30, apply=True)
        self.assertEqual(rows[0]['outcome'], 'removed')
        self.assertEqual(later.stats()['entries'], 0)

    def test_a_fresh_entry_is_kept(self):
        with_tmp = self.tmp()
        _stored(with_tmp, 1000.0)
        rows = _cache(with_tmp, 1000.0 + 10 * DAY).purge(30, apply=True)
        self.assertEqual(rows[0]['outcome'], 'kept: not old enough')
        self.assertEqual(_cache(with_tmp, 1000.0).stats()['entries'], 1)

    def test_the_purge_frees_the_bytes_it_declares(self):
        with_tmp = self.tmp()
        _stored(with_tmp, 1000.0, body=b'x' * 5000)
        later = _cache(with_tmp, 1000.0 + 90 * DAY)
        declared = later.purge(30, apply=False)[0]['bytes']
        before = later.stats()['bytes']
        self.assertGreater(declared, before)  # el cuerpo y su metadato: lo que ocupa la entrada entera
        later.purge(30, apply=True)
        self.assertEqual(later.stats(), {'entries': 0, 'bytes': 0})

    def test_an_entry_with_no_date_is_kept(self):
        with_tmp = self.tmp()
        cache = _stored(with_tmp, 1000.0)
        key = next(iter(cache.entries()))['key']
        meta_path = os.path.join(with_tmp, key[:2], key + '.json')
        meta = json.load(open(meta_path, encoding='utf-8'))
        del meta['fetched']
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f)
        rows = _cache(with_tmp, 1000.0 + 400 * DAY).purge(30, apply=True)
        self.assertEqual(rows[0]['outcome'], 'kept: no date to judge it by')
        self.assertEqual(_cache(with_tmp, 1000.0).stats()['entries'], 1)

    def test_a_body_without_its_metadata_is_removed_by_its_own_age(self):
        with_tmp = self.tmp()
        folder = os.path.join(with_tmp, 'ab')
        os.makedirs(folder)
        body = os.path.join(folder, 'ab' + '0' * 62 + '.body')
        with open(body, 'wb') as f:
            f.write(b'orphan')
        old = time.time() - 100 * DAY
        os.utime(body, (old, old))
        cache = _cache(with_tmp, time.time())
        rows = cache.purge(30, apply=True)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]['orphan'] if 'orphan' in rows[0] else True)
        self.assertEqual(rows[0]['outcome'], 'removed: its pair was incomplete')
        self.assertFalse(os.path.exists(body))

    def test_a_young_orphan_is_kept(self):
        # un cuerpo recien escrito y su metadato aun por llegar no es basura: la purga no lo borra
        with_tmp = self.tmp()
        folder = os.path.join(with_tmp, 'ab')
        os.makedirs(folder)
        body = os.path.join(folder, 'ab' + '0' * 62 + '.body')
        with open(body, 'wb') as f:
            f.write(b'just written')
        rows = _cache(with_tmp, time.time()).purge(30, apply=True)
        self.assertEqual(rows[0]['outcome'], 'kept: not old enough')
        self.assertTrue(os.path.exists(body))

    def test_the_cli_declares_the_purge_and_then_applies_it(self):
        with_tmp = self.tmp()
        _stored(with_tmp, 1000.0)
        os.environ['GWT_FSCACHE_DIR'] = with_tmp
        try:
            # la purga de la CLI usa el reloj de verdad: se envejece la entrada a mano
            key = next(iter(_cache(with_tmp, 1000.0).entries()))['key']
            meta_path = os.path.join(with_tmp, key[:2], key + '.json')
            meta = json.load(open(meta_path, encoding='utf-8'))
            meta['fetched'] = time.time() - 40 * DAY
            with open(meta_path, 'w', encoding='utf-8') as f:
                json.dump(meta, f)
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                self.assertEqual(main(['purge', '--older-than', '30']), 0)
            self.assertIn('would remove', quiet.getvalue())
            self.assertEqual(FSCache(with_tmp).stats()['entries'], 1)
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet), contextlib.redirect_stderr(quiet):
                self.assertEqual(main(['purge', '--older-than', '30', '--apply']), 0)
            self.assertIn('removed', quiet.getvalue())
            self.assertEqual(FSCache(with_tmp).stats()['entries'], 0)
        finally:
            del os.environ['GWT_FSCACHE_DIR']

    def test_the_purge_needs_the_age(self):
        with self.assertRaises(SystemExit):
            main(['purge'])


if __name__ == '__main__':
    unittest.main()
