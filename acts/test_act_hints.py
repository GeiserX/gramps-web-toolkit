"""gwt-acts hints: the leads a marriage card gives when it names a curator. Every name and date is invented."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_acts as A

HEADER = ('card\ttype\tgiven\tsurname\tdate\tdate_iso\tfather\tmother\tstate\tcote\tark\turl\tfiliation\tzoom\tplace\tnotes\n')


def card(notes, kind='boda', iso='1724-02-08'):
    return dict(card='DEMO-1', type=kind, given='Marie', surname='Moron', date='08/02/1724', date_iso=iso,
                state='verificado-zoom', cote='X', ark='Y', url='Z', filiation='-', zoom='img 71',
                place='Boisseau', notes=notes)


class HintsTest(unittest.TestCase):
    def run_hints(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = A.main(['hints', *argv])
        return code, out.getvalue()

    def write(self, text):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'cards.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(HEADER + text)
        return path

    def test_a_card_with_a_curator_gives_the_five_leads(self):
        got = A.hints(card('la novia asistida por un curateur, su tio'))
        self.assertEqual([row[3] for row in got],
                         ['menor-con-curador', 'ventana-bautismo', 'entierro-padre-madre',
                          'acta-tutela-curatela', 'contrato-matrimonial', 'parentesco-del-curador'])

    def test_the_word_is_found_in_any_case_or_language(self):
        for text in ('CURATEUR', 'Curatelle', 'curador', 'tutela', 'tuteur', 'TUTOR'):
            self.assertTrue(A.curator_words(card(text)), text)

    def test_a_card_without_a_curator_gives_no_leads(self):
        self.assertEqual(A.hints(card('casados en la parroquia, sin mas')), [])

    def test_the_baptism_window_uses_the_majority_of_the_country(self):
        fr = [row for row in A.hints(card('curateur'), 25, 'fr') if row[3] == 'ventana-bautismo'][0]
        self.assertIn('1699', fr[4])
        self.assertIn('1712', fr[4])
        es = [row for row in A.hints(card('curador'), 21, 'es') if row[3] == 'ventana-bautismo'][0]
        self.assertIn('1703', es[4])
        self.assertIn('(es)', es[4])

    def test_the_country_alone_sets_the_majority(self):
        path = self.write('DEMO-1\tboda\tMarie\tMoron\t08/02/1724\t1724-02-08\t-\t-\tverificado-zoom\tX\tY\tZ\t-\timg 71\tBoisseau\tun curateur\n')
        code, out = self.run_hints(path, '--country', 'es')
        self.assertEqual(code, 0)
        self.assertIn('entre 1699 y 1712', out)
        self.assertIn('(es)', out)

    def test_the_last_lead_says_what_to_look_for(self):
        got = [row for row in A.hints(card('un curateur')) if row[3] == 'parentesco-del-curador']
        self.assertEqual(len(got), 1)
        self.assertIn('tio o primo', got[0][4])
        self.assertIn('padre', got[0][4])

    def test_a_card_of_another_type_is_left_out(self):
        path = self.write('DEMO-2\tbautismo\tAldo\tZorvalo\t-\t1720-01-02\t-\t-\tverificado-zoom\tX\tY\tZ\t-\timg 1\t-\tcurateur\n')
        code, out = self.run_hints(path)
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), 'card\tpersona\tfecha\tpista\tpor_que')

    def test_the_command_prints_the_leads_of_a_marriage(self):
        path = self.write('DEMO-1\tboda\tMarie\tMoron\t08/02/1724\t1724-02-08\t-\t-\tverificado-zoom\tX\tY\tZ\t-\timg 71\tBoisseau\tun curateur\n')
        code, out = self.run_hints(path)
        self.assertEqual(code, 0)
        self.assertIn('menor-con-curador', out)
        self.assertIn('entre 1699 y 1712', out)

    def test_a_majority_below_the_marriage_age_is_refused(self):
        path = self.write('DEMO-1\tboda\tMarie\tMoron\t08/02/1724\t1724-02-08\t-\t-\tverificado-zoom\tX\tY\tZ\t-\timg 71\tBoisseau\tun curateur\n')
        err = io.StringIO()
        import contextlib
        with redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = A.main(['hints', path, '--majority', '10'])
        self.assertEqual(code, 2)
        self.assertIn('must be 12 or more', err.getvalue())

    def test_an_unknown_country_is_refused(self):
        path = self.write('DEMO-1\tboda\tMarie\tMoron\t08/02/1724\t1724-02-08\t-\t-\tverificado-zoom\tX\tY\tZ\t-\timg 71\tBoisseau\tun curateur\n')
        import contextlib
        with redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                A.main(['hints', path, '--country', 'pt'])


if __name__ == '__main__':
    unittest.main()
