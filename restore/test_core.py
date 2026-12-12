import unittest, tempfile, pathlib, hashlib
from unittest.mock import Mock
from core import (Hold, Journal, Once, Runner, Unknown, compare_graph, digest, media_verify,
                  require_clone_identity)

A = '11111111-1111-4111-8111-111111111111'
B = '22222222-2222-4222-8222-222222222222'


class Tests(unittest.TestCase):

    def test_canonical_ignores_insertion_order(self):
        self.assertEqual(digest({'b': 1, 'a': 2}), digest({'a': 2, 'b': 1}))

    def test_lost_ack_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            o = Once(Journal(d), 'create-tree')
            invoke = Mock(return_value=B)
            with self.assertRaises(Unknown):
                o.call('create-tree', invoke, lambda x: {'ok': True})
            with self.assertRaises(Hold):
                Once(Journal(d)).call('create-tree', invoke, lambda x: {'ok': True})
            self.assertEqual(invoke.call_count, 1)
            self.assertEqual(len(list(pathlib.Path(d).resolve().glob('*'))), 1)

    def test_no_secret_in_error_or_journal(self):
        with tempfile.TemporaryDirectory() as d:

            def fail():
                raise ValueError('PRIVATE_SENTINEL_NOT_A_CREDENTIAL')
            with self.assertRaises(Unknown) as e:
                Once(Journal(d)).call('owner-login', fail, lambda x: x)
            self.assertNotIn('PRIVATE_SENTINEL', str(e.exception))
            self.assertNotIn('PRIVATE_SENTINEL', list(pathlib.Path(d).resolve().iterdir())[0].read_text())

    def test_same_uuid_rejected(self):
        with self.assertRaises(Hold):
            require_clone_identity(A, A, A)

    def test_other_uuid_rejected(self):
        with self.assertRaises(Hold):
            require_clone_identity(A, B, A)

    def test_graph_exact(self):
        a = {'people': {'p1': {'family': 'f1'}}, 'families': {'f1': {'people': ['p1']}}}
        b = {'people': {'p1': {'family': 'f2'}}, 'families': a['families']}
        self.assertTrue(compare_graph(a, a)['match'])
        self.assertEqual(compare_graph(a, b)['changedNamespaces'], ['people'])

    def test_namespace_missing_rejected(self):
        with self.assertRaises(Hold):
            compare_graph({'people': {}}, {'families': {}})

    def test_media_bytes(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d).resolve()
            (p / 'a').write_bytes(b'dummy')
            m = [{'relative': 'a', 'bytes': 5, 'sha256': hashlib.sha256(b'dummy').hexdigest()}]
            self.assertTrue(media_verify(p, m)['allVerified'])
            (p / 'a').write_bytes(b'drift')
            with self.assertRaises(Hold):
                media_verify(p, m)

    def test_media_path_escape(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(Hold):
            media_verify(pathlib.Path(d).resolve(), [{'relative': '../x', 'bytes': 1, 'sha256': 'x'}])

    def test_media_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d).resolve()
            (p / 'a').symlink_to(p / 'dummy')
            with self.assertRaises(Hold):
                media_verify(p, [{'relative': 'a', 'bytes': 1, 'sha256': 'x'}])

    def test_no_bootstrap_without_attestation(self):
        with tempfile.TemporaryDirectory() as d:
            a = Mock()
            a.attest_isolation_and_authority.return_value = False
            with self.assertRaises(Hold):
                Runner(a, Once(Journal(d)), A).bootstrap()
            a.native_add_clone_admin.assert_not_called()

    def test_bootstrap_order_and_readback(self):
        with tempfile.TemporaryDirectory() as d:
            a = Mock()
            a.attest_isolation_and_authority.return_value = True
            a.native_add_clone_admin.return_value = True
            a.native_create_tree.return_value = B
            a.native_add_clone_owner.return_value = True
            a.native_owner_login.return_value = True
            a.native_owner_tree_readback.return_value = B
            self.assertEqual(Runner(a, Once(Journal(d)), A).bootstrap(), B)
            self.assertEqual([c[0] for c in a.method_calls], ['attest_isolation_and_authority', 'native_add_clone_admin', 'native_create_tree', 'native_add_clone_owner', 'native_owner_login', 'native_owner_tree_readback'])

    def test_restore_requires_identity(self):
        with tempfile.TemporaryDirectory() as d:
            a = Mock()
            with self.assertRaises(Hold):
                Runner(a, Once(Journal(d)), A).restore()
            a.native_restore.assert_not_called()

    def test_validator_payload_never_stored(self):
        with tempfile.TemporaryDirectory() as d:
            Once(Journal(d)).call('owner-login', lambda: True, lambda x: {'private': 'PRIVATE_SENTINEL_NOT_A_CREDENTIAL'})
            for p in pathlib.Path(d).resolve().iterdir():
                self.assertNotIn('PRIVATE_SENTINEL', p.read_text())


class Privacy(unittest.TestCase):

    def test_a_name_with_undecodable_bytes_holds_instead_of_crashing(self):
        import core
        name = 'private-\udcff'  # what os.fsdecode gives for the bytes b'private-\xff'
        real = core._verify_file
        core._verify_file = lambda directory, rel, row: 1  # the file matched: only the name is left to check
        try:
            with tempfile.TemporaryDirectory() as d:
                with self.assertRaises(Hold) as err:
                    media_verify(pathlib.Path(d).resolve(), [{'relative': name, 'bytes': 1, 'sha256': 'x'}])
        finally:
            core._verify_file = real
        self.assertEqual(str(err.exception), 'MEDIA_PATH')

    def test_missing_media_holds_without_disclosing_path(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Hold) as err:
                media_verify(pathlib.Path(d).resolve(), [{'relative': 'private-file', 'bytes': 0, 'sha256': 'x'}])
            self.assertNotIn('private-file', str(err.exception))

    def test_journal_refuses_extra_fields(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(Hold):
                Journal(d).write('owner-login', {'state': 'INTENT', 'at': 1, 'detail': 'private'})
            self.assertEqual(list(pathlib.Path(d).iterdir()), [])

    def test_negative_validator_cannot_write_verified_receipt(self):
        with tempfile.TemporaryDirectory() as d:
            journal = Journal(d)
            with self.assertRaises(Unknown):
                Once(journal).call('owner-login', lambda: True, lambda value: False)
            self.assertTrue(journal.exists('owner-login'))
            self.assertFalse(journal.exists('owner-login-result'))


if __name__ == '__main__':
    unittest.main()
