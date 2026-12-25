"""The folder of one record stays inside the output folder, whatever ids a link carries. Invented ids."""
import argparse, contextlib, io, os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_mh as mh
from test_gwt_mh import CLI, FakePage, fetch_args, offline_session, record_env

OUTSIDE = ('../../../x', '/abs/x', '..', '.', 'a/b', 'a\\b', '', 'x\x00y', 'x/', '../x')


def quiet(fn, *args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = fn(*args)
    return code, out.getvalue(), err.getvalue()


class RecordDir(unittest.TestCase):
    def test_the_ids_the_site_uses_are_kept_as_they_are(self):
        for cid, item in (('40001', '9000002'), (40001, '800001-'), ('10182', 'ab-12_C.3'), ('40001', '-9')):
            with self.subTest(cid=cid, item=item):
                self.assertEqual(mh.record_dir('out', cid, item), os.path.join('out', str(cid), item))

    def test_an_id_that_is_not_one_folder_name_is_refused(self):
        for bad in OUTSIDE:
            with self.subTest(item=bad):
                with self.assertRaises(ValueError) as caught:
                    mh.record_dir('out', '40001', bad)
                self.assertIn('item id', str(caught.exception))
            with self.subTest(collection=bad):
                with self.assertRaises(ValueError) as caught:
                    mh.record_dir('out', bad, '9000002')
                self.assertIn('collection id', str(caught.exception))


class CommandsStayInside(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.session, _ = offline_session(self.dir, FakePage(), record_env())

    def tree(self):
        return sorted(os.path.relpath(os.path.join(root, name), self.dir)
                      for root, _, names in os.walk(self.dir) for name in names
                      if not os.path.relpath(root, self.dir).startswith(('c', 'g', 'locks')))

    def test_fetch_refuses_an_item_that_leaves_the_output_folder(self):
        for bad in ('../../../x', '/abs/x', '..'):
            with self.subTest(item=bad):
                a = fetch_args(self.dir)
                a.item = bad
                before = self.tree()
                code, out, err = quiet(CLI.cmd_fetch, self.session, a)
                self.assertEqual((code, out), (64, ''))
                self.assertIn('not a plain folder name', err)
                self.assertEqual(self.session.loaded, [])
                self.assertEqual(self.tree(), before)
                self.assertFalse(os.path.exists(os.path.join(self.dir, 'out')))

    def test_record_refuses_a_link_whose_ids_leave_the_output_folder(self):
        out = os.path.join(self.dir, 'out')
        for query in ('itemId=../../../x&colId=40001', 'itemId=9000002&colId=../..', 'itemId=%2Fabs%2Fx&colId=40001'):
            with self.subTest(query=query):
                a = argparse.Namespace(url=mh.HOST + '/research/record?' + query, collection=None, item=None,
                                       out=out, host=mh.HOST)
                code, shown, err = quiet(CLI.cmd_record, self.session, a)
                self.assertEqual((code, shown), (64, ''))
                self.assertIn('not a plain folder name', err)
                self.assertEqual(self.session.loaded, [])
                self.assertFalse(os.path.exists(out))

    def test_record_still_saves_a_plain_record_under_collection_and_item(self):
        out = os.path.join(self.dir, 'out')
        a = argparse.Namespace(url=mh.HOST + '/research/record?itemId=800001-&colId=40001', collection=None,
                               item=None, out=out, host=mh.HOST)
        code, shown, err = quiet(CLI.cmd_record, self.session, a)
        self.assertEqual(code, mh.EXIT_OK, err)
        self.assertTrue(os.path.isfile(os.path.join(out, '40001', '800001-', 'record.txt')))
        self.assertIn(os.path.join(out, '40001', '800001-', 'record.txt'), shown)


if __name__ == '__main__':
    unittest.main()
