import unittest, tempfile
from core import Runner, Once, Journal, Hold, Unknown

A = '11111111-1111-4111-8111-111111111111'
B = '22222222-2222-4222-8222-222222222222'


class Adapter:

    def __init__(self):
        self.valid = True
        self.identity = B
        self.calls = []
        self.flip = None

    def attest_isolation_and_authority(self):
        self.calls.append('attest')
        return self.valid

    def native_owner_tree_readback(self):
        self.calls.append('identity')
        return self.identity

    def native_restore(self, dry):
        self.calls.append('dryrun' if dry else 'APPLY')
        if dry and self.flip == 'isolation':
            self.valid = False
        if dry and self.flip == 'identity':
            self.identity = A
        return True

    def validate_restore_summary(self, r):
        return {'valid': r is True}


def runner(a, d, once=None):
    r = Runner(a, once or Once(Journal(d)), A)
    r.tree = B
    r.owner_verified = True
    return r


class Gates(unittest.TestCase):

    def test_flip_isolation_after_dryrun_no_apply(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            a.flip = 'isolation'
            with self.assertRaises(Hold):
                runner(a, d).restore()
            self.assertEqual(a.calls, ['attest', 'identity', 'dryrun', 'attest'])

    def test_flip_identity_after_dryrun_no_apply(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            a.flip = 'identity'
            with self.assertRaises(Hold):
                runner(a, d).restore()
            self.assertEqual(a.calls, ['attest', 'identity', 'dryrun', 'attest', 'identity'])

    def test_recovery_isolation_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            a.valid = False
            with self.assertRaises(Hold):
                runner(a, d).restore(recovery=True)
            self.assertEqual(a.calls, ['attest'])

    def test_recovery_identity_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            a.identity = A
            with self.assertRaises(Hold):
                runner(a, d).restore(recovery=True)
            self.assertEqual(a.calls, ['attest', 'identity'])

    def test_recovery_gate_after_intent(self):
        for flip in ['isolation', 'identity']:
            with self.subTest(flip=flip), tempfile.TemporaryDirectory() as d:
                a = Adapter()

                class J(Journal):

                    def write(self, phase, data):
                        super().write(phase, data)
                        if phase == 'restore-recovery':
                            if flip == 'isolation':
                                a.valid = False
                            else:
                                a.identity = A
                r = runner(a, d, Once(J(d)))
                r.restore()  # a verified apply first, so only the flip can stop the recovery
                self.assertEqual(a.calls.count('APPLY'), 1)
                with self.assertRaises(Hold):
                    r.restore(recovery=True)
                self.assertEqual(a.calls.count('APPLY'), 1)

    def test_positive_each_invocation(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            r = runner(a, d)
            r.restore()
            r.restore(recovery=True)
            self.assertEqual(a.calls, ['attest', 'identity', 'dryrun', 'attest', 'identity', 'APPLY', 'attest', 'identity', 'APPLY'])

    def test_apply_lost_ack_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            r = runner(a, d, Once(Journal(d), 'restore-apply'))
            with self.assertRaises(Unknown):
                r.restore()
            with self.assertRaises(Hold):
                r.restore()
            self.assertEqual(a.calls.count('APPLY'), 1)


class Verification(unittest.TestCase):

    def test_rejected_dry_run_never_applies(self):
        for verdict in (None, False, {}, {'valid': False}, {'valid': 'false'}):
            with self.subTest(verdict=verdict), tempfile.TemporaryDirectory() as d:
                a = Adapter()
                a.validate_restore_summary = lambda result: verdict
                r = runner(a, d)
                with self.assertRaises(Unknown):
                    r.restore()
                self.assertNotIn('APPLY', a.calls)
                self.assertFalse(r.once.j.exists('restore-dryrun-result'))

    def test_lost_apply_ack_cannot_be_replayed_as_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()
            r = runner(a, d, Once(Journal(d), 'restore-apply'))
            with self.assertRaises(Unknown):
                r.restore()
            with self.assertRaises(Hold):
                r.restore(recovery=True)
            self.assertEqual(a.calls.count('APPLY'), 1)

    def test_an_unwritten_result_receipt_is_unknown_and_never_replayed(self):
        with tempfile.TemporaryDirectory() as d:
            a = Adapter()

            class J(Journal):

                def write(self, phase, data):
                    if phase == 'restore-dryrun-result':
                        raise OSError('disk full')
                    super().write(phase, data)
            r = runner(a, d, Once(J(d)))
            with self.assertRaises(Unknown):
                r.restore()
            with self.assertRaises(Hold):
                r.restore()
            self.assertEqual(a.calls.count('dryrun'), 1)


if __name__ == '__main__':
    unittest.main()
