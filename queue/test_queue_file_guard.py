"""A command that saves the queue never touches a file that is not a queue, and an unreadable queue is exit 2."""
import errno, io, json, os, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_queue as Q

HEADER = '\t'.join(Q.COLUMNS)
LEDGER = ('date\tperson\tsource\tquery\tresult\tevidence\tnote\tlane\tplace\tyears\n'
          '2026-01-02\tAna Velande\tfamilysearch\tana velande 1850\tnone\t\t\tl1\tVillazul\t1840-1860\n')


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = Q.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def row(task_id='q1', **cells):
    cells = {'id': task_id, 'person_key': 'ana', 'person_label': 'Ana', 'kind': 'search', 'status': 'open',
             'priority': '0', 'tries': '0', **cells}
    return '\t'.join(cells.get(c, '') for c in Q.COLUMNS)


class QueueFileGuardTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'cola.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def write(self, text, encoding='utf-8'):
        with open(self.path, 'w', encoding=encoding, newline='') as f:
            f.write(text)

    def data(self):
        with open(self.path, 'rb') as f:
            return f.read()

    def saving_commands(self):
        return (('stats',), ('report',), ('claim', '--lane', 'l1'),
                ('add', '--person', 'Jose Dorvay', '--query', 'jose dorvay 1880'),
                ('done', '--id', 'q1', '--token', 'x', '--result', 'none'))

    def test_a_command_that_saves_refuses_a_file_that_is_not_a_queue(self):
        for foreign in (LEDGER, 'id\tname\nq1\tAna\n', row() + '\n'):
            for argv in self.saving_commands():
                with self.subTest(argv=argv, first=foreign.split('\n')[0][:20]):
                    self.write(foreign)
                    before = self.data()
                    code, out, err = run('--queue', self.path, *argv)
                    self.assertEqual(code, 2)
                    self.assertEqual(out, '')
                    self.assertIn('not the queue header', err)
                    self.assertEqual(self.data(), before)

    def test_list_still_reads_a_file_it_never_saves(self):
        self.write(LEDGER)
        before = self.data()
        code, _, _ = run('--queue', self.path, 'list')
        self.assertEqual(code, 0)
        self.assertEqual(self.data(), before)

    def test_a_row_wider_than_the_queue_is_refused_instead_of_cut(self):
        self.write(HEADER + '\n' + row() + '\textra\tcells\n')
        before = self.data()
        for argv in self.saving_commands():
            with self.subTest(argv=argv):
                code, _, err = run('--queue', self.path, *argv)
                self.assertEqual(code, 2)
                self.assertIn('line 2 has 21 cells', err)
                self.assertEqual(self.data(), before)

    def test_empty_trailing_cells_are_not_extra_data(self):
        self.write(HEADER + '\t\t\n' + row() + '\t\t \n')
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('q1\t'))

    def test_an_empty_file_is_an_empty_queue(self):
        self.write('\n')
        code, out, _ = run('--queue', self.path, 'add', '--person', 'Ana Velande')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('q1\t'))

    def test_a_command_that_changes_nothing_does_not_replace_the_file(self):
        self.write(HEADER + '\n' + row(next_at='2999-01-01T00:00:00Z') + '\n')
        before = os.stat(self.path)
        for argv in (('stats',), ('report',), ('claim', '--lane', 'l1')):
            with self.subTest(argv=argv):
                code, _, _ = run('--queue', self.path, *argv)
                self.assertEqual(code, 1 if argv[0] == 'claim' else 0)
                after = os.stat(self.path)
                self.assertEqual((after.st_ino, after.st_mtime_ns), (before.st_ino, before.st_mtime_ns))

    def test_a_refused_command_saves_nothing_even_when_it_changed_its_rows(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(HEADER + '\n' + row() + '\n')
        before = open(self.path, 'rb').read()

        def refuse(rows):
            rows[0]['status'] = 'done'
            return rows, 2

        self.assertEqual(Q.with_queue(self.path, refuse), 2)
        self.assertEqual(open(self.path, 'rb').read(), before)
        missing = os.path.join(self.dir.name, 'none.tsv')
        self.assertEqual(Q.with_queue(missing, lambda rows: (rows + [dict.fromkeys(Q.COLUMNS, 'x')], 2)), 2)
        self.assertFalse(os.path.exists(missing))

    def test_a_claim_on_a_missing_queue_creates_no_file(self):
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.path))

    def test_report_still_saves_a_lease_that_ran_out(self):
        self.write(HEADER + '\n' + row(status='claimed', lane='l1', claimed_at='2000-01-01T00:00:00Z',
                                       lease_until='2000-01-01T02:00:00Z', token='abc', tries='1') + '\n')
        code, _, _ = run('--queue', self.path, 'report')
        self.assertEqual(code, 0)
        self.assertEqual(Q.read_file(self.path)[0]['status'], 'open')

    def test_a_byte_order_mark_is_not_part_of_the_header(self):
        self.write(HEADER + '\n' + row() + '\n', encoding='utf-8-sig')
        self.assertEqual([r['id'] for r in Q.read_file(self.path)], ['q1'])
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('q1\t'))
        self.assertEqual([r['id'] for r in Q.read_file(self.path)], ['q1'])

    def test_a_queue_that_cannot_be_read_is_exit_2_not_a_finished_lane(self):
        folder = os.path.join(self.dir.name, 'folder.tsv')
        os.mkdir(folder)
        with open(self.path, 'wb') as f:
            f.write(HEADER.encode() + b'\n' + row().encode() + b'\tcaf\xe9\n')
        before = self.data()
        for path in (folder, self.path):
            for argv in (('claim', '--lane', 'l1'), ('list',), ('stats',), ('report',),
                         ('add', '--person', 'Ana Velande')):
                with self.subTest(path=os.path.basename(path), argv=argv):
                    code, out, err = run('--queue', path, *argv)
                    self.assertEqual(code, 2)
                    self.assertEqual(out, '')
                    self.assertTrue(err.startswith('gwt-queue: cannot read the queue '), err)
                    self.assertEqual(len(err.splitlines()), 1)
        self.assertEqual(self.data(), before)

    def test_a_lock_that_cannot_be_taken_is_exit_2_not_a_finished_lane(self):
        self.write(HEADER + '\n' + row() + '\n')
        before = self.data()
        os.mkdir(self.path + '.lock')  # the lock path is a folder
        for argv in (('claim', '--lane', 'l1'), ('list',), ('stats',), ('add', '--person', 'Ana Velande')):
            with self.subTest(argv=argv):
                code, out, err = run('--queue', self.path, *argv)
                self.assertEqual((code, out), (2, ''))
                self.assertTrue(err.startswith('gwt-queue: cannot lock the queue ' + self.path), err)
                self.assertEqual(len(err.splitlines()), 1)
        self.assertEqual(self.data(), before)
        self.assertEqual(os.listdir(self.path + '.lock'), [])

    def test_a_file_system_that_gives_no_lock_is_exit_2_and_the_queue_is_neither_read_nor_saved(self):
        self.write(HEADER + '\n' + row() + '\n')
        before = self.data()
        no_lock = OSError(errno.ENOLCK, 'No locks available')
        for argv in (('claim', '--lane', 'l1'), ('list',), ('stats',), ('add', '--person', 'Ana Velande')):
            with self.subTest(argv=argv), mock.patch.object(Q.fcntl, 'flock', side_effect=no_lock) as flock, \
                    mock.patch.object(Q, 'read_text', side_effect=AssertionError('read with no lock')):
                code, out, err = run('--queue', self.path, *argv)
                self.assertEqual((code, out), (2, ''))
                self.assertTrue(err.startswith('gwt-queue: cannot lock the queue ' + self.path), err)
                self.assertIn('No locks available', err)
                self.assertEqual(len(err.splitlines()), 1)
                self.assertEqual(flock.call_count, 1)  # no lock was taken, so none is given back
        self.assertEqual(self.data(), before)

    def test_a_queue_under_a_file_cannot_be_locked(self):
        self.write('not a folder')
        code, out, err = run('--queue', os.path.join(self.path, 'cola.tsv'), 'claim', '--lane', 'l1')
        self.assertEqual((code, out), (2, ''))
        self.assertTrue(err.startswith('gwt-queue: cannot lock the queue '), err)

    def test_jsonl_person_must_be_text(self):
        batch = os.path.join(self.dir.name, 'batch.jsonl')
        for person in (42, ['I1'], {'id': 'I1'}, True):
            with open(batch, 'w', encoding='utf-8') as f:
                f.write(json.dumps({'person': 'I1'}) + '\n' + json.dumps({'person': person}) + '\n')
            with self.subTest(person=person):
                code, _, err = run('--queue', self.path, 'add', '--jsonl', batch)
                self.assertEqual(code, 2)
                self.assertIn('line 2: "person" must be text', err)
                self.assertFalse(os.path.exists(self.path))

    def test_a_jsonl_file_that_is_not_utf8_is_a_usage_error(self):
        batch = os.path.join(self.dir.name, 'batch.jsonl')
        with open(batch, 'wb') as f:
            f.write(b'{"person": "caf\xe9"}\n')
        err = io.StringIO()
        with self.assertRaises(SystemExit) as stop, redirect_stderr(err):
            Q.main(['--queue', self.path, 'add', '--jsonl', batch])
        self.assertEqual(stop.exception.code, 2)
        self.assertIn('cannot read', err.getvalue())
        self.assertFalse(os.path.exists(self.path))

    def test_only_one_path_component_can_name_a_file(self):
        for good in ('q1', 'q12', 'tomo-3', 'a.b', 'ñandú 7'):
            self.assertTrue(Q.id_is_file_name(good), good)
        for bad in ('', '.', '..', '../escaped', '/abs', 'a/b', 'a\\b', 'a\0b'):
            self.assertFalse(Q.id_is_file_name(bad), bad)


if __name__ == '__main__':
    unittest.main()
