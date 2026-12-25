"""A table the csv module refuses (one cell over its size limit) is bad input for every tool here: one line on
stderr and exit code 2, not a traceback. Every name is invented."""
import contextlib, io, json, os, tempfile, unittest
from test_gwt_noise import RULES
import gwt_contradict, gwt_coverage, gwt_deaths, gwt_dispensas, gwt_grandparents, gwt_noise, gwt_sponsors, gwt_vocab

HUGE = 'z' * 140000  # the csv module reads cells up to 131072 characters


def talk(main, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class UnreadableTable(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def table(self, header, name='rows.tsv'):
        path = os.path.join(self.dir, name)
        cells = len(header.split('\t'))
        with open(path, 'w', encoding='utf-8') as f:
            f.write(header + '\n' + '\t'.join([HUGE] + ['x'] * (cells - 1)) + '\n')
        return path

    def refused(self, main, argv, prefix):
        code, out, err = talk(main, argv)
        self.assertEqual(code, 2, err[:300])
        self.assertEqual(out, '')
        self.assertEqual(len(err.splitlines()), 1, err[:300])
        self.assertTrue(err.startswith(prefix), err[:300])
        self.assertIn('field larger than field limit', err)

    def test_the_tools_that_read_the_acts_table(self):
        rows = self.table('child\tfather\tmother\tgodfather\tgodmother\tdate')
        for main, argv, prefix in ((gwt_deaths.main, ['--rows', rows], 'gwt-deaths: '),
                                   (gwt_grandparents.main, ['--rows', rows], 'gwt-grandparents: '),
                                   (gwt_contradict.main, ['--rows', rows], 'gwt-contradict: '),
                                   (gwt_sponsors.main, ['sponsors', '--rows', rows], 'gwt-sponsors: '),
                                   (gwt_sponsors.main, ['siblings', '--rows', rows], 'gwt-sponsors: ')):
            with self.subTest(tool=prefix, command=argv[0]):
                self.refused(main, argv, prefix)

    def test_the_acts_reader_names_the_file(self):
        rows = self.table('child\tfather\tmother')
        with self.assertRaises(ValueError) as caught:
            gwt_sponsors.read_rows(rows)
        self.assertIn(rows, str(caught.exception))

    def test_dispensas(self):
        rows = self.table('date\ttext')
        self.refused(gwt_dispensas.main, ['--rows', rows], 'gwt-dispensas: ')
        with self.assertRaises(ValueError) as caught:
            gwt_dispensas.read_rows(rows)
        self.assertIn(rows, str(caught.exception))

    def test_vocab(self):
        rows = self.table('book\timage\ttext')
        self.refused(gwt_vocab.main, ['--rows', rows], 'gwt-vocab: ')
        self.refused(gwt_vocab.main, ['scribes', '--rows', rows], 'gwt-vocab: ')

    def test_noise(self):
        rules = os.path.join(self.dir, 'rules.json')
        with open(rules, 'w', encoding='utf-8') as f:
            json.dump(RULES, f)
        self.refused(gwt_noise.main, ['classify', '--rules', rules, '--in', self.table('surname\tcontext')], 'gwt-noise: ')

    def test_coverage_seen_and_convert(self):
        log = self.table('date\tagent\tbranch\tbook\tark\timages\tyears\tplace\tresult\tnote', 'log.tsv')
        self.refused(gwt_coverage.main, ['seen', '--file', log, '--book', 'Sample'], 'gwt-coverage: ')
        self.refused(gwt_coverage.main, ['convert', '--from-file', log, '--to-file', os.path.join(self.dir, 'new.tsv')],
                     'gwt-coverage: ')

    def test_coverage_add_to_a_log_that_cannot_be_read_adds_nothing(self):
        log = self.table('date\tagent\tbranch\tbook\tark\timages\tyears\tplace\tresult\tnote', 'log.tsv')
        folder = os.path.join(self.dir, 'folder')
        os.mkdir(folder)
        argv = ['add', '--book', 'Sample', '--result', 'finding', '--file']
        before = os.path.getsize(log)
        self.refused(gwt_coverage.main, argv + [log], 'gwt-coverage: ' + log)
        self.assertEqual(os.path.getsize(log), before)
        code, out, err = talk(gwt_coverage.main, argv + [folder])
        self.assertEqual((code, out), (2, ''))
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertTrue(err.startswith('gwt-coverage: ' + folder), err)
        self.assertEqual(os.listdir(folder), [])

    def test_coverage_add_still_adds_to_a_good_log_and_refuses_an_unknown_result(self):
        log = os.path.join(self.dir, 'good.tsv')
        argv = ['add', '--file', log, '--book', 'Sample', '--result', 'finding']
        self.assertEqual(talk(gwt_coverage.main, argv)[:2], (0, 'added\n'))
        self.assertEqual(talk(gwt_coverage.main, argv)[:2], (0, 'already logged\n'))
        code, out, err = talk(gwt_coverage.main, argv[:-1] + ['no-such-result'])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('result must be one of', err)

    def test_coverage_seen_on_a_log_that_cannot_be_read_is_bad_input_not_uncovered(self):
        folder = os.path.join(self.dir, 'folder')
        os.mkdir(folder)
        binary = os.path.join(self.dir, 'binary.tsv')
        with open(binary, 'wb') as f:
            f.write(b'\xff\xfe\x00bad\n')
        for path in (folder, binary):
            with self.subTest(path=os.path.basename(path)):
                code, out, err = talk(gwt_coverage.main, ['seen', '--file', path])
                self.assertEqual((code, out), (2, ''))
                self.assertEqual(len(err.splitlines()), 1)
                self.assertTrue(err.startswith('gwt-coverage: '))

    def test_coverage_seen_still_says_1_for_a_book_nobody_read(self):
        log = os.path.join(self.dir, 'log.tsv')
        self.assertEqual(talk(gwt_coverage.main, ['seen', '--file', log, '--book', 'Sample'])[0], 1)


if __name__ == '__main__':
    unittest.main()
