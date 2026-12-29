"""gwt-acts check: the curator leads come out on their own, next to the verdict. Every name and cote is invented."""
import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_acts as A

HEADER = ('card\ttype\tgiven\tsurname\tdate\tdate_iso\tfather\tmother\tstate\tcote\tark\turl\tfiliation\tzoom\tportales\tplace\tnotes\n')
ROW = ('DEMO-1\t{kind}\tMarie\tMoron\t08/02/1724\t1724-02-08\t-\t-\tverificado-zoom\tDEMO-4E\tDEMO-ARK\tDEMO-URL\t-\t'
       'img 71\tfamilysearch\tBoisseau\t{notes}\n')


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = A.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CheckHintsTest(unittest.TestCase):
    def cards(self, notes, kind='boda'):
        path = os.path.join(tempfile.mkdtemp(), 'cards.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(HEADER + ROW.format(kind=kind, notes=notes))
        return path

    def test_the_leads_come_out_without_asking_for_them(self):
        code, out, err = run('check', self.cards('la novia asistida por un curateur, su tio'))
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[0], 'card\tverdict\tdetail')
        self.assertIn('pista menor-con-curador', err)
        self.assertIn('pista ventana-bautismo: entre 1699 y 1712', err)
        self.assertIn('pista parentesco-del-curador', err)

    def test_the_stdout_keeps_one_line_per_card(self):
        code, out, err = run('check', self.cards('un curateur'))
        self.assertEqual(len(out.strip().splitlines()), 2)
        self.assertNotIn('pista', out)

    def test_no_hints_silences_them(self):
        code, out, err = run('check', self.cards('un curateur'), '--no-hints')
        self.assertEqual(code, 0)
        self.assertEqual(err, '')
        self.assertEqual(len(out.strip().splitlines()), 2)

    def test_two_curators_are_counted_and_both_named(self):
        # the shape of a marriage that names a curator for each of the two people being married
        code, out, err = run('check', self.cards('asistida de su curateur Julien Brineda y el novio de su tutrice Almarzo'))
        self.assertIn('pista menor-con-curador: el acta nombra 2 curadores o tutores (curateur, tutrice)', err)

    def test_the_act_says_whose_curator_it_is(self):
        code, out, err = run('check', self.cards('en presence de Brineda cousin et curateur de la future et de Almarzo curateur'))
        self.assertIn('2 curadores o tutores (curateur), uno de ellos de la futura', err)
        self.assertIn('pista parentesco-del-curador: el acta ya lo dice: cousin', err)

    def test_a_word_that_only_holds_a_kinship_is_not_a_kinship(self):
        # 'compere' holds 'pere' and 'portion' holds 'tio': a whole word is what the act says
        code, out, err = run('check', self.cards('son compere et curateur, la portion de la future'))
        self.assertIn('pista parentesco-del-curador: nombra el parentesco', err)
        self.assertNotIn('el acta ya lo dice', err)

    def test_one_curator_is_not_counted_as_two(self):
        code, out, err = run('check', self.cards('un curateur: Brineda'))
        self.assertIn('el acta nombra curateur: la persona', err)
        self.assertNotIn('2 curadores', err)

    def test_without_a_kinship_word_the_lead_still_says_what_to_look_for(self):
        code, out, err = run('check', self.cards('un curateur: Brineda'))
        self.assertIn('pista parentesco-del-curador: nombra el parentesco del curador', err)

    def test_a_marriage_under_any_of_its_names_is_a_marriage(self):
        for kind in ('boda', 'matrimonio', 'mariage', 'marriage', 'casamiento'):
            code, out, err = run('check', self.cards('un curateur', kind=kind))
            self.assertEqual(code, 0, kind)
            self.assertNotIn('rejected', out, kind)
            self.assertIn('pista menor-con-curador', err, kind)

    def test_a_card_of_another_act_is_silent(self):
        code, out, err = run('check', self.cards('curador: Brineda mayor', kind='bautismo'))
        self.assertEqual(err, '')

    def test_a_majority_below_the_marriage_age_is_refused_only_when_the_leads_are_wanted(self):
        code, out, err = run('check', self.cards('un curateur'), '--majority', '10')
        self.assertEqual(code, 2)
        self.assertIn('must be 12 or more', err)
        code, out, err = run('check', self.cards('un curateur'), '--majority', '10', '--no-hints')
        self.assertEqual(code, 0)

    def test_the_country_reaches_the_window(self):
        code, out, err = run('check', self.cards('un curador'), '--country', 'es')
        self.assertIn('mayoria de edad 25 anos (es)', err)


if __name__ == '__main__':
    unittest.main()
