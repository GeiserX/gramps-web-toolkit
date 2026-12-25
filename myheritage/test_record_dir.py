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

    def record_args(self, out):
        return argparse.Namespace(url=mh.HOST + '/research/record?itemId=800001-&colId=40001', collection=None,
                                  item=None, out=out, host=mh.HOST)

    def outside(self):
        """A folder that is not under the output folder, with one file in it."""
        folder = os.path.join(self.dir, 'elsewhere')
        os.makedirs(folder)
        with open(os.path.join(folder, 'mine.txt'), 'w') as f:
            f.write('mine')
        return folder

    def assert_refused(self, code, shown, err, outside, said):
        self.assertEqual((code, shown), (64, ''))
        self.assertIn(said, err)
        self.assertEqual(self.session.loaded, [])
        self.assertEqual(os.listdir(outside), ['mine.txt'])
        with open(os.path.join(outside, 'mine.txt')) as f:
            self.assertEqual(f.read(), 'mine')

    def test_record_refuses_a_folder_link_that_leaves_the_output_folder(self):
        out, outside = os.path.join(self.dir, 'out'), self.outside()
        for link in (os.path.join(out, '40001'), os.path.join(out, '40001', '800001-')):
            with self.subTest(link=os.path.relpath(link, out)):
                os.makedirs(os.path.dirname(link), exist_ok=True)
                os.symlink(outside, link)
                code, shown, err = quiet(CLI.cmd_record, self.session, self.record_args(out))
                self.assert_refused(code, shown, err, outside, 'is a link that leaves')
                os.remove(link)

    def test_record_refuses_a_record_folder_that_holds_a_link(self):
        out, outside = os.path.join(self.dir, 'out'), self.outside()
        folder = os.path.join(out, '40001', '800001-')
        os.makedirs(folder)
        for name in ('record.txt.part', 'record.txt', 'screenshot-fallback.png'):
            with self.subTest(link=name):
                os.symlink(os.path.join(outside, 'mine.txt'), os.path.join(folder, name))
                code, shown, err = quiet(CLI.cmd_record, self.session, self.record_args(out))
                self.assert_refused(code, shown, err, outside, 'holds a link (%s)' % name)
                os.remove(os.path.join(folder, name))

    def test_fetch_refuses_a_folder_link_that_leaves_the_output_folder(self):
        a, outside = fetch_args(self.dir), self.outside()
        os.makedirs(a.out)
        os.symlink(outside, os.path.join(a.out, '40001'))
        code, shown, err = quiet(CLI.cmd_fetch, self.session, a)
        self.assert_refused(code, shown, err, outside, 'is a link that leaves')

    @unittest.skipIf(os.geteuid() == 0, 'root lists any folder')
    def test_a_record_folder_that_cannot_be_listed_is_refused_in_one_line(self):
        a = fetch_args(self.dir)
        for command, args, cid, item in ((CLI.cmd_record, self.record_args(a.out), '40001', '800001-'),
                                         (CLI.cmd_fetch, a, str(a.collection), a.item)):
            with self.subTest(command=command.__name__):
                folder = os.path.join(a.out, cid, item)
                os.makedirs(folder, exist_ok=True)
                os.chmod(folder, 0o300)
                try:
                    code, shown, err = quiet(command, self.session, args)
                finally:
                    os.chmod(folder, 0o700)
                self.assertEqual((code, shown), (64, ''))
                self.assertIn('cannot be checked for links', err)
                self.assertEqual(self.session.loaded, [])
                self.assertEqual(os.listdir(folder), [])

    def test_the_output_folder_may_be_a_link_and_a_link_may_stay_inside_it(self):
        real, out = os.path.join(self.dir, 'disk'), os.path.join(self.dir, 'out')
        os.makedirs(os.path.join(real, 'kept'))
        os.symlink(real, out)
        os.symlink(os.path.join(real, 'kept'), os.path.join(real, '40001'))
        code, shown, err = quiet(CLI.cmd_record, self.session, self.record_args(out))
        self.assertEqual(code, mh.EXIT_OK, err)
        self.assertTrue(os.path.isfile(os.path.join(real, 'kept', '800001-', 'record.txt')))
        self.assertEqual(mh.record_dir(out, '40001', '800001-'), os.path.join(out, '40001', '800001-'))


if __name__ == '__main__':
    unittest.main()
