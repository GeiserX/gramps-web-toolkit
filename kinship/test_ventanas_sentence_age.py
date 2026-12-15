"""Sentence punctuation is evidence; a transcription line wrap is not."""
import unittest

import gwt_ventanas as V
from test_gwt_ventanas import dump


def death_evidence(description):
    data = dump()['objects']
    person = next(p for p in data['people'] if p['gramps_id'] == 'I10')
    next(ref for ref in person['event_ref_list'] if ref['ref'] == 'd10')['role'] = 'Primary'
    next(e for e in data['events'] if e['handle'] == 'd10')['description'] = description
    tree = V.Tree(data)
    row = next((row for row in V.rows_for(tree, 'ROOT', 30) if row['person'] == 'I10'), None)
    return row, V.windows_for(tree, 'I10')


class SentenceAgeTest(unittest.TestCase):
    def assert_age_66(self, evidence):
        row, ages = evidence
        self.assertIsNotNone(row)
        self.assertEqual([age['edad'] for age in ages], [66])
        self.assertEqual(row['implicado'], '1834-1835')
        self.assertEqual(row['fuentes'], 1)
        self.assertIn('66 (Death 1901)', row['ejemplo'])
        self.assertNotIn('Varnel', row['ejemplo'])

    def assert_no_age(self, evidence):
        row, ages = evidence
        self.assertIsNone(row)
        self.assertEqual(ages, [])

    def test_primary_death_keeps_explicit_age_after_a_real_period(self):
        cases = [('Falleció Delmor Quarvan, testigo Niles Varnel', 'edad de 66 años'),
                 ('Décédé Delmor Quarvan, témoin Niles Varnel', 'âge de 66 ans')]
        for prefix, label in cases:
            for boundary in ('. ', '.\n', '.\r\n'):
                with self.subTest(label=label, boundary=boundary):
                    self.assert_age_66(death_evidence(prefix + boundary + label))

    def test_plain_line_wrap_does_not_turn_witness_age_into_deceased_age(self):
        cases = [('Falleció Delmor Quarvan, testigo D. Niles Varnel', 'edad de 40 años'),
                 ('Décédé Delmor Quarvan, témoin M. Niles Varnel', 'âge de 40 ans')]
        for prefix, label in cases:
            for boundary in (' ', '\n', '\r\n'):
                with self.subTest(label=label, boundary=boundary):
                    self.assert_no_age(death_evidence(prefix + boundary + label))

    def test_complete_death_verb_ends_sentence_even_after_witness(self):
        examples = [
            'Delmor Quarvan, según el testigo Niles Varnel, murió. Edad 66 años',
            'Delmor Quarvan, según el testigo Niles Varnel, falleció. Edad 66 años',
            'Delmor Quarvan, según el testigo Niles Varnel, expiró. Edad 66 años',
            'Delmor Quarvan, selon le témoin Niles Varnel, décéda. Âge de 66 ans',
            'Ante el testigo Niles Varnel, falleció Delmor Quarvan. Edad 66 años',
        ]
        for text in examples:
            with self.subTest(text=text):
                self.assert_age_66(death_evidence(text))

    def test_dot_after_witness_occupation_is_not_an_anonymous_age(self):
        cases = [('Falleció Delmor Quarvan, testigo Niles Varnel', 'edad de 40 años', ('labr.', 'vec.')),
                 ('Décédé Delmor Quarvan, témoin Niles Varnel', 'âge de 40 ans', ('cultiv.', 'domic.'))]
        for prefix, label, occupations in cases:
            for occupation in occupations:
                for sep in (', ', ' '):
                    with self.subTest(occupation=occupation, sep=sep):
                        self.assert_no_age(death_evidence(f'{prefix}{sep}{occupation} {label}'))
                        self.assert_no_age(death_evidence(f'{prefix.replace("Niles Varnel", "Niles Quarvan")}{sep}{occupation} {label}'))

    def test_known_short_occupation_in_a_witness_clause_stays_ambiguous(self):
        text = 'Falleció Delmor Quarvan, testigo Niles Varnel, empl. edad de 40 años'
        self.assert_no_age(death_evidence(text))

    def test_abbreviated_title_does_not_end_witness_clause_for_homonym(self):
        self.assert_no_age(death_evidence('Falleció Delmor Quarvan, testigo D. Delmor Quarvan edad de 40 años'))

    def test_abbreviated_title_in_second_sentence_keeps_own_full_name(self):
        cases = [('Falleció Delmor Quarvan', 'D.', 'edad de 66 años'),
                 ('Décédé Delmor Quarvan', 'M.', 'âge de 66 ans')]
        for prefix, title, label in cases:
            with self.subTest(title=title):
                self.assert_age_66(death_evidence(f'{prefix}. {title} Delmor Quarvan {label}'))
                self.assert_no_age(death_evidence(f'{prefix}. {title} Rudel Quarvan {label}'))

    def test_all_previous_title_abbreviations_preserve_attribution(self):
        titles = ('D.', 'M.', 'Sr.', 'Sra.', 'Dña.', 'Dr.', 'Dra.', 'Pbro.', 'Mme.', 'Mlle.', 'Rev.')
        for title in titles:
            with self.subTest(title=title):
                self.assert_no_age(death_evidence(
                    f'Falleció Delmor Quarvan, testigo {title} Delmor Quarvan edad de 40 años'))
                self.assert_no_age(death_evidence(
                    f'Falleció Delmor Quarvan, testigo {title} Rudel Quarvan edad de 40 años'))
                self.assert_age_66(death_evidence(
                    f'Falleció Delmor Quarvan. {title} Delmor Quarvan edad de 66 años'))

    def test_initial_inside_the_deceaseds_name_does_not_end_the_sentence(self):
        self.assert_age_66(death_evidence('Falleció Delmor Quarvan. Delmor J. Quarvan edad de 66 años'))
