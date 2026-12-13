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

    def test_a_comment_line_in_the_log_does_not_break_the_next_add(self):
        c.add(self.f, ROW)
        with open(self.f, 'a', encoding='utf-8') as fh:
            fh.write('# second session\n')
        self.assertTrue(c.add(self.f, dict(ROW, images='70')))
        self.assertEqual([r['images'] for r in c.read(self.f)], ['69', '70'])

    def test_quotes_and_carriage_returns_survive_the_round_trip(self):
        c.add(self.f, dict(ROW, place='"Sample" parish\r'))
        self.assertEqual(c.read(self.f)[0]['place'], '"Sample" parish ')

    def test_a_log_without_a_final_newline_keeps_its_last_row(self):
        c.add(self.f, ROW)
        with open(self.f, 'rb+') as fh:
            fh.seek(-1, 2)
            fh.truncate()
        self.assertTrue(c.add(self.f, dict(ROW, images='70')))
        self.assertEqual([r['images'] for r in c.read(self.f)], ['69', '70'])

    def test_a_row_with_no_image_range_is_listed_for_any_range(self):
        c.add(self.f, dict(ROW, images=''))
        self.assertEqual(len(c.seen(self.f, book='sample', images='100-110')), 1)


    def test_an_append_reads_a_log_with_carriage_return_records(self):
        with open(self.f, 'w', encoding='utf-8', newline='') as fh:
            fh.write('\t'.join(c.HEAD) + '\r' + '\t'.join(ROW.get(k, '') or '2026-01-01' for k in c.COLS) + '\r')
        self.assertEqual(len(c.read(self.f)), 1)
        self.assertFalse(c.add(self.f, ROW))
        self.assertTrue(c.add(self.f, dict(ROW, images='70')))

    def test_convert_refuses_the_same_file_and_its_links(self):
        import contextlib, io
        legacy = 'date\tagent\tbranch\tbook\tark\timages\tyears\tplace\tresult\tnote\n' \
                 '2026-01-01\ta1\tFota\tB\t3:1:AAAA\t69\t1794\tSample\thallazgo\t\n'
        with open(self.f, 'w', encoding='utf-8') as fh:
            fh.write(legacy)
        d = tempfile.mkdtemp()
        sym, hard = os.path.join(d, 'sym.tsv'), os.path.join(d, 'hard.tsv')
        os.symlink(self.f, sym)
        os.link(self.f, hard)
        for dest in (self.f, sym, hard):
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = c.main(['convert', '--from-file', self.f, '--to-file', dest])
            self.assertEqual(code, 2, dest)
            self.assertIn('same file', err.getvalue())
            with open(self.f, encoding='utf-8') as fh:
                self.assertEqual(fh.read(), legacy)
        out = os.path.join(d, 'new.tsv')
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(c.main(['convert', '--from-file', self.f, '--to-file', out]), 0)
        self.assertEqual(len(c.read(out)), 1)

if __name__ == '__main__':
    unittest.main()
