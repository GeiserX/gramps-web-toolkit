"""gwt-geocode puts the change list in place only when the run ends well, and two runs never share a temp file in
the cache. Invented places from the fixtures."""
import contextlib, io, json, os, stat, struct, sys, tempfile, unittest, urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_geocode as G
from test_gwt_geocode import DUMP, FakeHttp, TREE, quiet_http, scripted

OLD = '{"op": "update_place", "place": "P9999"}\n'


class StagedOut(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.out = os.path.join(self.dir, 'changes.jsonl')

    def run_(self, *extra, snapshot=TREE, http=None):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = G.main(['--snapshot', snapshot, '--out', self.out, '--no-cache', *extra], http=http or FakeHttp())
        return code, err.getvalue()

    def old_list(self, mode=0o644):
        with open(self.out, 'w', encoding='utf-8') as f:
            f.write(OLD)
        os.chmod(self.out, mode)

    def files(self):
        return sorted(os.listdir(self.dir))

    def test_a_bad_geonames_file_leaves_the_earlier_change_list_as_it_was(self):
        self.old_list()
        http = FakeHttp()
        code, err = self.run_('--geonames', os.path.join(self.dir, 'no-such-dump.txt'), http=http)
        self.assertEqual(code, 2, err)
        self.assertEqual(http.calls, [])
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_run_that_crashes_leaves_the_earlier_change_list_and_no_temp_file(self):
        self.old_list()
        with mock.patch.object(G.Geocoder, 'run', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.run_('--geonames', DUMP)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_good_run_replaces_the_change_list_and_keeps_its_mode(self):
        for mode in (0o664, 0o600):
            with self.subTest(mode=oct(mode)):
                self.old_list(mode)
                code, err = self.run_('--geonames', DUMP, '--ruling', 'R-7')
                self.assertEqual(code, 0, err)
                with open(self.out, encoding='utf-8') as f:
                    ops = [json.loads(line) for line in f]
                self.assertTrue(ops)
                self.assertEqual({op['ruling'] for op in ops}, {'R-7'})
                self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), mode)
                self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_good_run_with_nothing_to_change_writes_an_empty_change_list(self):
        self.old_list()
        snapshot = os.path.join(self.dir, 'empty.json')
        with open(snapshot, 'w', encoding='utf-8') as f:
            json.dump({'objects': {'places': [], 'events': []}}, f)
        code, err = self.run_('--geonames', DUMP, snapshot=snapshot)
        self.assertEqual(code, 0, err)
        self.assertEqual(os.path.getsize(self.out), 0)
        self.assertEqual(self.files(), ['changes.jsonl', 'empty.json'])

    def test_a_new_change_list_is_written_with_no_file_left_beside_it(self):
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.getsize(self.out))
        self.assertEqual(self.files(), ['changes.jsonl'])

    @unittest.skipIf(os.geteuid() == 0, 'root writes a read-only file')
    def test_a_read_only_change_list_is_refused_before_any_request_and_not_replaced(self):
        self.old_list(0o444)
        http = FakeHttp()
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []))
        self.assertIn('--out', err)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_folder_as_the_change_list_is_refused_before_any_request(self):
        os.mkdir(self.out)
        http = FakeHttp()
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []))
        self.assertEqual(self.files(), ['changes.jsonl'])


    def unanswered(self):
        opener, _calls = scripted(urllib.error.URLError('no route'))
        return quiet_http(opener)

    def test_an_out_that_ends_in_a_separator_is_refused_and_the_list_of_that_name_is_kept(self):
        self.old_list()
        for name in ('changes.jsonl', 'new.jsonl'):  # a list that is there, and one that is not
            with self.subTest(name=name):
                self.out = os.path.join(self.dir, name) + os.sep
                http = FakeHttp()
                code, err = self.run_('--geonames', DUMP, http=http)
                self.assertEqual(code, 2, err)
                self.assertIn('--out: %s ends in a path separator' % self.out, err)
                self.assertEqual(len(err.splitlines()), 1, err)
                self.assertEqual(http.calls, [])
                with open(os.path.join(self.dir, 'changes.jsonl'), encoding='utf-8') as f:
                    self.assertEqual(f.read(), OLD)
                self.assertEqual(self.files(), ['changes.jsonl'])

    def test_no_provider_answering_leaves_the_earlier_change_list_as_it_was(self):
        self.old_list()
        code, err = self.run_(http=self.unanswered())
        self.assertEqual(code, 3, err)
        self.assertIn('nothing written to ' + self.out, err)
        self.assertNotIn('ops to', err)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_no_provider_answering_writes_no_new_change_list(self):
        code, err = self.run_(http=self.unanswered())
        self.assertEqual(code, 3, err)
        self.assertEqual(self.files(), [])

    def linked(self, mode=0o644):
        """--out is a link to the change list in another folder."""
        self.old_list(mode)
        real = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), 'real.jsonl')
        os.replace(self.out, real)
        os.symlink(real, self.out)
        return real

    def test_a_link_to_the_change_list_is_not_emptied_by_a_run_that_stops(self):
        real = self.linked()
        for extra, http, want in ((('--geonames', os.path.join(self.dir, 'no-such-dump.txt')), FakeHttp(), 2),
                                  ((), self.unanswered(), 3)):
            with self.subTest(exit=want):
                code, err = self.run_(*extra, http=http)
                self.assertEqual(code, want, err)
                with open(real, encoding='utf-8') as f:
                    self.assertEqual(f.read(), OLD)
                self.assertTrue(os.path.islink(self.out))
                self.assertEqual(os.listdir(os.path.dirname(real)), ['real.jsonl'])
                self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_good_run_replaces_the_file_the_link_names_and_keeps_the_link(self):
        real = self.linked(0o640)
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.islink(self.out))
        with open(real, encoding='utf-8') as f:
            self.assertTrue([json.loads(line) for line in f])
        self.assertEqual(stat.S_IMODE(os.stat(real).st_mode), 0o640)
        self.assertEqual(os.listdir(os.path.dirname(real)), ['real.jsonl'])
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_link_to_a_folder_is_refused_before_any_request(self):
        os.symlink(self.enterContext(tempfile.TemporaryDirectory()), self.out)
        http = FakeHttp()
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []))

    def test_a_dot_under_an_existing_file_is_refused_and_keeps_the_file(self):
        self.old_list()
        http = FakeHttp()
        self.out = self.out + '/.'
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []), err)
        with open(os.path.join(self.dir, 'changes.jsonl'), encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)

    def test_a_path_through_a_folder_that_is_not_there_is_refused_and_keeps_the_file(self):
        self.old_list()
        for name in ('changes.jsonl', 'new.jsonl'):
            with self.subTest(name=name):
                self.out = os.path.join(self.dir, 'missing', '..', name)
                http = FakeHttp()
                code, err = self.run_('--geonames', DUMP, http=http)
                self.assertEqual((code, http.calls), (2, []), err)
                self.assertIn('--out', err)
                with open(os.path.join(self.dir, 'changes.jsonl'), encoding='utf-8') as f:
                    self.assertEqual(f.read(), OLD)
                self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_path_back_through_a_folder_that_is_there_names_the_file(self):
        self.old_list()
        os.mkdir(os.path.join(self.dir, 'present'))
        self.out = os.path.join(self.dir, 'present', '..', 'changes.jsonl')
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        with open(os.path.join(self.dir, 'changes.jsonl'), encoding='utf-8') as f:
            self.assertNotEqual(f.read(), OLD)

    def test_a_new_list_may_be_named_without_a_folder(self):
        before = os.getcwd()
        os.chdir(self.dir)
        try:
            self.out = 'new.jsonl'
            code, err = self.run_('--geonames', DUMP, snapshot=os.path.join(before, TREE))
        finally:
            os.chdir(before)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.files(), ['new.jsonl'])

    def test_a_pipe_is_written_by_the_path_given(self):
        # Linux names the target of /dev/fd/N 'pipe:[123]', a path that is not there
        read, write = os.pipe()
        real = os.path.realpath
        self.out = '/dev/fd/%d' % write
        try:
            with mock.patch.object(G.os.path, 'realpath',
                                   lambda p, **kw: '/dev/fd/pipe:[123]' if p == self.out else real(p, **kw)):
                code, err = self.run_('--geonames', DUMP)
        finally:
            os.close(write)
        with os.fdopen(read, encoding='utf-8') as f:
            ops = [json.loads(line) for line in f]
        self.assertEqual(code, 0, err)
        self.assertTrue(ops)

    def test_a_list_with_the_longest_name_the_disk_takes_can_be_written(self):
        name = 'a' * 249 + '.jsonl'  # 255 bytes
        self.out = os.path.join(self.dir, name)
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.files(), [name])

    def test_the_staged_file_is_private_while_the_run_lasts(self):
        seen = []

        def look(_geocoder):
            for name in os.listdir(self.dir):
                if name != 'changes.jsonl':
                    seen.append((name.endswith('.part'), stat.S_IMODE(os.stat(os.path.join(self.dir, name)).st_mode)))
            return [], []

        for old in (0o600, None):  # a private change list, and none yet
            with self.subTest(old=old):
                del seen[:]
                if old:
                    self.old_list(old)
                elif os.path.exists(self.out):
                    os.remove(self.out)
                with mock.patch.object(G.Geocoder, 'run', look):
                    code, err = self.run_('--geonames', DUMP)
                self.assertEqual(code, 0, err)
                self.assertEqual(seen, [(True, 0o600)])

    def test_a_new_change_list_gets_the_mode_the_umask_gives(self):
        for mask, want in ((0o027, 0o640), (0o077, 0o600), (0o002, 0o664)):
            with self.subTest(umask=oct(mask)):
                if os.path.exists(self.out):
                    os.remove(self.out)
                before = os.umask(mask)
                try:
                    code, err = self.run_('--geonames', DUMP)
                    self.assertEqual(os.umask(mask), mask)  # the run leaves the umask as it found it
                finally:
                    os.umask(before)
                self.assertEqual(code, 0, err)
                self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), want)

    def test_a_new_change_list_gets_no_more_access_than_the_folder_gives_a_new_file(self):
        real = os.open

        def default_acl(path, flags, mode=0o777, **kw):  # a default ACL of the folder that shuts everyone else out
            fd = real(path, flags, mode, **kw)
            if flags & os.O_CREAT and os.path.dirname(path) == self.dir:
                os.fchmod(fd, mode & 0o600)
            return fd

        with mock.patch.object(G.os, 'open', default_acl):
            code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)
        self.assertEqual(self.files(), ['changes.jsonl'])

    @unittest.skipUnless(hasattr(os, 'setxattr'), 'POSIX default ACLs are set this way on Linux only')
    def test_a_real_default_acl_of_the_folder_is_kept(self):
        entries = ((0x01, 6), (0x04, 0), (0x20, 0))  # user::rw- group::--- other::---
        acl = struct.pack('<I', 2) + b''.join(struct.pack('<HHI', tag, perm, 0xffffffff) for tag, perm in entries)
        try:
            os.setxattr(self.dir, 'system.posix_acl_default', acl)
        except OSError as exc:
            self.skipTest('no POSIX ACLs here: %s' % exc)
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), 0o600)

    def test_a_change_list_that_cannot_be_put_in_place_is_exit_2_and_the_earlier_one_stays(self):
        self.old_list()
        with mock.patch.object(G.os, 'replace', side_effect=PermissionError(1, 'Operation not permitted')):
            code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 2, err)
        self.assertEqual(err, 'gwt-geocode: --out: the change list was not put in place: [Errno 1] Operation not permitted\n')
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_place_the_dump_finds_is_written_although_no_online_provider_answers(self):
        self.old_list()
        code, err = self.run_('--providers', 'geonames-dump,nominatim', '--geonames', DUMP, http=self.unanswered())
        self.assertEqual(code, 0, err)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual([json.loads(line)['place'] for line in f], ['P9030', 'P9032', 'P9033'])
        self.assertIn('3 ops to ' + self.out, err)

    def test_a_dump_that_finds_nothing_is_no_answer(self):
        self.old_list()
        dump = os.path.join(self.dir, 'elsewhere.txt')
        with open(dump, 'w', encoding='utf-8') as f:
            f.write('9000099\tOtro Lugar\tOtro Lugar\t\t41.0\t12.0\tP\tPPL\tIT\n')
        code, err = self.run_('--providers', 'geonames-dump,nominatim', '--geonames', dump, http=self.unanswered())
        self.assertEqual(code, 3, err)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)


class CacheTempFile(unittest.TestCase):
    def setUp(self):
        self.cache = self.enterContext(tempfile.TemporaryDirectory())

    def ask(self):
        opener, _ = scripted(b'[{"x": 1}]')
        http = quiet_http(opener, cache=self.cache)
        return http, http.get_json(G.Nominatim.URL, {'q': 'a'})

    def test_the_answer_is_cached_and_nothing_else_is_left(self):
        http, data = self.ask()
        self.assertEqual(data, [{'x': 1}])
        self.assertEqual(len(os.listdir(self.cache)), 1)
        self.assertTrue(os.listdir(self.cache)[0].endswith('.json'))

    def test_the_temp_file_of_another_run_is_neither_used_nor_removed(self):
        http, _ = self.ask()
        cached = os.path.join(self.cache, os.listdir(self.cache)[0])
        os.remove(cached)
        with open(cached + '.tmp', 'w', encoding='utf-8') as f:
            f.write('half an answ')
        self.assertEqual(self.ask()[1], [{'x': 1}])
        with open(cached + '.tmp', encoding='utf-8') as f:
            self.assertEqual(f.read(), 'half an answ')
        with open(cached, encoding='utf-8') as f:
            self.assertEqual(json.load(f), [{'x': 1}])

    def test_a_failed_cache_write_leaves_no_temp_file(self):
        with mock.patch.object(G.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.ask()
        self.assertEqual(os.listdir(self.cache), [])


if __name__ == '__main__':
    unittest.main()
