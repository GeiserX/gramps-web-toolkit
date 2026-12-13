import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_noise as n

RULES = {'families': [{'name': 'Sample', 'noise': ['Samble', 'Sampel'], 'anchors': ['Anchorton', 'Old Mill']}],
         'distinct': [['Foxe', 'Fox'], ['Gale', 'Gail', 'Gayle']]}


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = n.main(argv)
    return code, out.getvalue(), err.getvalue()


class Noise(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        self.rules = os.path.join(d, 'r.json')
        with open(self.rules, 'w', encoding='utf-8') as f:
            json.dump(RULES, f)
        self.d = d

    def test_noise_without_anchor_and_deep_read_with_one(self):
        self.assertEqual(n.classify(RULES, 'Samble', 'godmother Mary, of Elsewhere')[0], 'noise')
        v, why = n.classify(RULES, 'SAMBLE', 'godmother Mary, of ANCHORTON')
        self.assertEqual(v, 'deep-read')
        self.assertIn('Anchorton', why)

    def test_the_family_name_is_kept_and_other_names_are_unknown(self):
        self.assertEqual(n.classify(RULES, 'Sample', 'anything')[0], 'keep')
        self.assertEqual(n.classify(RULES, 'Nobody', 'Anchorton')[0], 'unknown')

    def test_anchors_are_whole_words_and_phrases_without_accents(self):
        self.assertEqual(n.classify(RULES, 'Samble', 'Anchortonville')[0], 'noise')
        self.assertEqual(n.classify(RULES, 'Samble', 'at the old  mill')[0], 'deep-read')
        self.assertEqual(n.classify(RULES, 'Sámble', 'Ánchorton')[0], 'deep-read')

    def test_a_doubtful_reading_is_never_noise(self):
        self.assertEqual(n.classify(RULES, 'S_mple', 'near Anchorton')[0], 'deep-read')
        self.assertEqual(n.classify(RULES, 'S_mple', 'far away')[0], 'doubtful')
        self.assertEqual(n.classify(RULES, 'Sample?', 'far away')[0], 'doubtful')
        self.assertEqual(n.classify(RULES, 'Sam*', 'Old Mill')[0], 'deep-read')
        self.assertEqual(n.classify(RULES, 'Q_zzz', 'Anchorton')[0], 'unknown')
        self.assertEqual(n.classify(RULES, 'Zample?', 'x')[0], 'unknown')

    def test_mixed_finds_names_declared_different(self):
        self.assertEqual(n.mixed(RULES, 'Foxe and Fox, one finding'), [['Foxe', 'Fox']])
        self.assertEqual(n.mixed(RULES, 'only Foxe here'), [])
        self.assertEqual(n.mixed(RULES, 'Gale, Gail and Gayle'), [['Gale', 'Gail', 'Gayle']])

    def test_rules_are_validated(self):
        for bad in ('[]', '{"families": [{"noise": []}]}', '{"distinct": [["one"]]}', '{"families": 3}', 'nope'):
            p = os.path.join(self.d, 'bad.json')
            with open(p, 'w') as f:
                f.write(bad)
            with self.assertRaises(ValueError):
                n.load_rules(p)

    def test_command_line(self):
        code, out, _ = run(['classify', '--rules', self.rules, '--surname', 'Samble', '--context', 'Anchorton'])
        self.assertEqual((code, out.split('\t')[1]), (0, 'deep-read'))
        tsv = os.path.join(self.d, 'h.tsv')
        with open(tsv, 'w', encoding='utf-8') as f:
            f.write('surname\tcontext\nSampel\tnothing\nSample\tx\n')
        code, out, _ = run(['classify', '--rules', self.rules, '--in', tsv])
        self.assertEqual([l.split('\t')[1] for l in out.splitlines()], ['noise', 'keep'])
        self.assertEqual(run(['mixed', '--rules', self.rules, 'Foxe Fox'])[0], 1)
        self.assertEqual(run(['mixed', '--rules', self.rules, 'Foxe'])[0], 0)
        self.assertEqual(run(['classify', '--rules', self.rules])[0], 2)
        self.assertEqual(run(['classify', '--rules', os.path.join(self.d, 'none.json'), '--surname', 'x'])[0], 2)
        with open(tsv, 'w', encoding='utf-8') as f:
            f.write('name\nx\n')
        self.assertEqual(run(['classify', '--rules', self.rules, '--in', tsv])[0], 2)

    def test_an_anchor_or_a_name_with_punctuation_or_other_letters_matches(self):
        rules = {'families': [{'name': 'Sample', 'noise': ['Samble'], 'anchors': ['Saint-Exemple', 'Łódzia']}],
                 'distinct': [['Saint-Exemple', 'Saint-Example']]}
        self.assertEqual(n.classify(rules, 'Samble', 'godmother of Saint-Exemple')[0], 'deep-read')
        self.assertEqual(n.classify(rules, 'Samble', 'vecina de Łódzia')[0], 'deep-read')
        self.assertEqual(n.classify(rules, 'Samble', 'vecina de Łódziaville')[0], 'noise')
        self.assertEqual(n.classify(rules, 'Samble', 'vecina de Łódziała')[0], 'noise')
        self.assertEqual(n.mixed(rules, 'Saint-Exemple and Saint-Example'), [['Saint-Exemple', 'Saint-Example']])

    def test_the_order_of_the_families_never_changes_a_verdict(self):
        one = {'name': 'Simple', 'noise': ['Sample', 'Samble'], 'anchors': ['Farhill']}
        two = {'name': 'Sample', 'noise': ['Samble'], 'anchors': ['Anchorton']}
        for fams in ([one, two], [two, one]):
            rules = {'families': fams, 'distinct': []}
            self.assertEqual(n.classify(rules, 'Sample', 'nothing')[0], 'keep')
            self.assertEqual(n.classify(rules, 'S_mple', 'near Anchorton')[0], 'deep-read')
            self.assertEqual(n.classify(rules, 'S_mple', 'near Farhill')[0], 'deep-read')
            self.assertEqual(n.classify(rules, 'S_mple', 'far away')[0], 'doubtful')
            self.assertEqual(n.classify(rules, 'Samble', 'near Anchorton')[0], 'deep-read')
            self.assertEqual(n.classify(rules, 'Samble', 'far away')[0], 'noise')

    def test_a_row_without_its_surname_cell_is_refused_before_any_output(self):
        tsv = os.path.join(self.d, 'h.tsv')
        with open(tsv, 'w', encoding='utf-8') as f:
            f.write('context\tsurname\nnothing\tSampel\nx\n')
        code, out, err = run(['classify', '--rules', self.rules, '--in', tsv])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('row 3', err)


    def test_a_reading_with_many_stars_is_matched_fast_and_right(self):
        import time
        pat, unsure = n.doubtful('*' * 12 + 'z')
        self.assertTrue(unsure)
        t = time.monotonic()
        self.assertFalse(pat.fullmatch('a' * 24))
        self.assertLess(time.monotonic() - t, 0.5)
        self.assertTrue(pat.fullmatch('a' * 24 + 'z'))
        pat, _ = n.doubtful('S_m*le')
        self.assertTrue(pat.fullmatch('sample'))
        self.assertTrue(pat.fullmatch('samle'))
        self.assertFalse(pat.fullmatch('smle'))
        self.assertFalse(pat.fullmatch('samplex'))
        self.assertTrue(n.doubtful('S*a*e')[0].fullmatch('sample'))
        self.assertFalse(n.doubtful('S*a*x')[0].fullmatch('sample'))

if __name__ == '__main__':
    unittest.main()
