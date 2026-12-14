import os, tempfile, threading, unittest, gwt_coverage as c

ROW = dict(agent='a1', branch='Fota', book='Sample baptisms 1790-1800', ark='3:1:AAAA-BBBB', images='69',
           years='1794', place='Sample', result='hallazgo', note='')


class Coverage(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.mktemp(suffix='.tsv')

    def tearDown(self):
        if os.path.exists(self.f):
            os.remove(self.f)

    def test_convert_from_a_missing_file_is_one_line_and_exit_code_2(self):
        import contextlib, io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = c.main(['convert', '--from-file', self.f + '.nope', '--to-file', self.f])
        self.assertEqual(code, 2)
        self.assertTrue(err.getvalue().startswith('gwt-coverage: '))

    def test_span_and_overlap(self):
        self.assertEqual(c.span('60-80'), (60, 80))
        self.assertEqual(c.span('69'), (69, 69))
        self.assertIsNone(c.span('x'))
        self.assertTrue(c.overlap((60, 80), (80, 90)))
        self.assertTrue(c.overlap((80, 90), (60, 80)))
        self.assertFalse(c.overlap((60, 79), (80, 90)))

    def test_add_then_seen_and_header_once(self):
        self.assertTrue(c.add(self.f, ROW))
        with open(self.f) as fh:
            head = fh.readline().rstrip('\n').split('\t')
        self.assertEqual(head, c.HEAD)
        self.assertEqual(len(c.seen(self.f, book='sample', images='65-70')), 1)
        self.assertEqual(c.seen(self.f, book='sample', images='100-110'), [])

    def test_exact_repeat_is_not_written_twice(self):
        c.add(self.f, ROW)
        self.assertFalse(c.add(self.f, ROW))
        self.assertEqual(len(c.read(self.f)), 1)
        self.assertTrue(c.add(self.f, dict(ROW, result='vacio')))

    def test_bad_result_refused(self):
        with self.assertRaises(ValueError):
            c.add(self.f, dict(ROW, result='maybe'))

    def test_parallel_writers_lose_no_row(self):
        ts = [threading.Thread(target=c.add, args=(self.f, dict(ROW, images=str(i)))) for i in range(1, 31)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(len(c.read(self.f)), 30)

    def test_tabs_and_newlines_in_a_field_cannot_split_a_row(self):
        c.add(self.f, dict(ROW, book='a\tb\nc'))
        self.assertEqual(len(c.read(self.f)), 1)
        with open(self.f) as fh:
            self.assertEqual([len(l.split('\t')) for l in fh], [9, 9])

    def test_cli_exit_codes(self):
        self.assertEqual(c.main(['add', '--file', self.f, '--book', 'B', '--images', '5', '--result', 'empty']), 0)
        self.assertEqual(c.main(['seen', '--file', self.f, '--book', 'B']), 0)
        self.assertEqual(c.main(['seen', '--file', self.f, '--book', 'Nope']), 1)

    def test_english_result_names_are_written_in_the_log_names(self):
        c.add(self.f, dict(ROW, result='empty', images='7'))
        self.assertEqual(c.read(self.f)[0]['result'], 'vacio')

    def test_convert_from_the_first_column_order(self):
        old = self.f + '.old'
        with open(old, 'w') as fh:
            fh.write('\t'.join(['date', 'agent', 'branch', 'book', 'ark', 'images', 'years', 'place', 'result', 'note']) + '\n')
            fh.write('2026-11-30\ta1\tFota\tBook A\t3:1:XXXX-YYYY\t5\t1800\tSample\tfinding\t\n')
        try:
            self.assertEqual(c.main(['convert', '--from-file', old, '--to-file', self.f]), 0)
        finally:
            os.remove(old)
        r = c.read(self.f)
        self.assertEqual((r[0]['branch'], r[0]['book'], r[0]['result'], r[0]['agent']), ('Fota', 'Book A', 'hallazgo', 'a1'))


if __name__ == '__main__':
    unittest.main()


def test_readings_only_reports_only_declared_reading_overlaps(tmp_path, capsys):
    path = tmp_path / 'shared.tsv'
    good = dict(ROW, book='Villazul register', ark='DEMO-UNIT-1')
    for changes in (dict(images='10-12'), dict(images='20', result='empty'),
                    dict(images='15', result='blocked'), dict(images='16', result='partial'),
                    dict(images=''), dict(images='10-0'), dict(images='30-11'),
                    dict(images='unknown'), dict(images='20', ark='DEMO-UNIT-2'),
                    dict(images='21-22')):
        c.add(path, dict(good, **changes))
    args = ['seen', '--file', str(path), '--book', 'Villazul', '--ark', 'DEMO-UNIT-1', '--images', '12-20']
    assert c.main(args + ['--readings-only']) == 0
    assert [line.split('\t')[3] for line in capsys.readouterr().out.splitlines()] == ['10-12', '20']
    assert c.main(args) == 0
    assert [line.split('\t')[3] for line in capsys.readouterr().out.splitlines()] == [
        '10-12', '20', '15', '16', '', '30-11', 'unknown']
    assert c.main(args[:-1] + ['15-16', '--readings-only']) == 1
    assert capsys.readouterr().out == ''


def test_readings_only_requires_exact_locator_and_ordered_positive_range(tmp_path, capsys):
    args = ['seen', '--file', str(tmp_path / 'shared.tsv'), '--readings-only']
    for query in (['--images', '5'], ['--ark', 'DEMO-1'], ['--ark', '  ', '--images', '5'],
                  ['--ark', 'DEMO-1', '--images', '20-12'], ['--ark', 'DEMO-1', '--images', '0'],
                  ['--ark', 'DEMO-1', '--images', 'unknown']):
        assert c.main(args + query) == 2
        out, err = capsys.readouterr()
        assert not out and 'positive image range' in err
