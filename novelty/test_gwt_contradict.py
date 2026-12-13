import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_contradict as c

HEADER = ('child\tfather\tmother\tdate\tbook\timage\tark\tpaternal_grandfather\tpaternal_grandmother'
          '\tmaternal_grandfather\tmaternal_grandmother\n')

def row(child, father, mother, book, image, pgf='', pgm='', mgf='', mgm='', ark=''):
    return (child, father, mother, '1800', book, image, ark, pgf, pgm, mgf, mgm)

def write(rows):
    path = os.path.join(tempfile.mkdtemp(), 'rows.tsv')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(HEADER + ''.join('\t'.join(r) + '\n' for r in rows))
    return path

def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = c.main(list(argv))
    return code, out.getvalue(), err.getvalue()

class Contradict(unittest.TestCase):
    def test_one_word_difference_is_listed_with_the_images_to_read_again(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgm='Juana Maria Soler'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgm='Juana Francisca Soler')])
        code, out, _ = run('--rows', path)
        self.assertEqual(code, 1)
        parts = out.strip().split('\t')
        self.assertEqual(parts[:4], ['one word', 'paternal', 'luis roda', 'grandmother'])
        self.assertEqual(parts[5], 'maria/francisca')
        self.assertEqual(parts[6], 'B1 #10; B2 #33')

    def test_agreeing_readings_are_silent_even_with_case_accents_and_doubt_marks(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', 'LUIS RODA', 'Eva Gil', 'B2', '33', pgf='juán  roda?')])
        self.assertEqual(run('--rows', path), (0, '', ''))

    def test_different_number_of_words_is_several_words_and_listed_after_one_word(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda', mgm='Rosa Cano'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgf='Juan Rada', mgm='Rosa de la Cano')])
        _, out, _ = run('--rows', path)
        kinds = [ln.split('\t')[0] for ln in out.strip().splitlines()]
        self.assertEqual(kinds, ['one word', 'several words'])
        self.assertEqual(out.splitlines()[1].split('\t')[5], '')
        self.assertEqual(out.splitlines()[1].split('\t')[1], 'maternal')

    def test_acts_that_name_no_parent_are_not_compared(self):
        path = write([row('Ana', '', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', '', 'Ines Pons', 'B2', '33', pgf='Pedro Mir')])
        self.assertEqual(run('--rows', path)[0], 0)

    def test_two_words_that_differ_is_several_words(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgf='Pedro Rosa')])
        _, out, _ = run('--rows', path)
        self.assertEqual(out.split('\t')[0], 'several words')

    def test_other_parents_are_not_compared(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Cleo', 'Hugo Roda', 'Ines Pons', 'B1', '11', pgf='Pedro Roda')])
        self.assertEqual(run('--rows', path)[0], 0)

    def test_the_two_sides_are_not_compared_with_each_other(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda', mgf='Pedro Gil')])
        self.assertEqual(run('--rows', path)[0], 0)

    def test_a_missing_grandparent_is_not_a_disagreement(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33')])
        self.assertEqual(run('--rows', path)[0], 0)

    def test_doubtful_reading_is_marked_and_a_sure_one_wins_the_flag(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgf='Juan Rado?'),
                      row('Cleo', 'Luis Roda', 'Eva Gil', 'B3', '5', pgf='Juan Roda?')])
        _, out, _ = run('--rows', path)
        self.assertIn('Juan Rado (doubtful)', out)
        self.assertNotIn('Juan Roda (doubtful)', out)

    def test_an_image_shared_by_two_acts_is_listed_once(self):
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Ana gemela', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgf='Juan Rado')])
        _, out, _ = run('--rows', path)
        self.assertEqual(out.strip().split('\t')[6], 'B1 #10; B2 #33')

    def test_json_carries_readings_acts_and_images(self):
        import json
        path = write([row('Ana', 'Luis Roda', 'Eva Gil', 'B1', '10', pgf='Juan Roda', ark='ark:/1'),
                      row('Beto', 'Luis Roda', 'Eva Gil', 'B2', '33', pgf='Juan Rado')])
        code, out, _ = run('--rows', path, '--json')
        item = json.loads(out)[0]
        self.assertEqual((code, item['kind'], item['words']), (1, 'one word', [['roda', 'rado']]))
        self.assertEqual(item['reread'][0], {'book': 'B1', 'image': '10', 'ark': 'ark:/1'})
        self.assertEqual(item['readings'][0]['acts'][0]['child'], 'Ana')

    def test_bad_input_is_exit_2(self):
        self.assertEqual(run('--rows', '/nonexistent.tsv')[0], 2)

if __name__ == '__main__':
    unittest.main()
