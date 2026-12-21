"""Structural controls for critical guide prose; no browser or real records."""
import importlib.util
from pathlib import Path
import tempfile
import unittest


spec = importlib.util.spec_from_file_location('site_check', Path(__file__).with_name('site-check.py'))
site_check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(site_check)

REQUIREMENTS = {'acceso-demo': (('ejemplo-a', 'ejemplo-b'), ('Desde casa:', 'En sala:'))}
HEAD = '<h2 id="acceso-demo">Acceso ficticio<a href="#acceso">¶</a></h2>'
ENTRY1 = '''<h3 id="ejemplo-a"><a href="https://example.invalid/">Ejemplo A</a></h3>
<p><strong>Desde casa:</strong> Ficha.</p><p><strong>En sala:</strong> Original.</p>'''
ENTRY2 = '''<h3 id="ejemplo-b">Ejemplo B</h3><p><strong>Desde casa:</strong> Catálogo.</p>
<p><strong>En sala:</strong> Pedir <a href="https://example.invalid/">consulta</a>.</p>'''


def page(content):
    return '<body><nav><h2>Acceso ficticio</h2></nav><article>' + content + '</article></body>'


class CriticalGuideFieldsTest(unittest.TestCase):
    def check(self, *parts):
        return site_check.check_guide_fields(page(''.join(parts)), REQUIREMENTS)

    def test_inline_links_and_heading_glyphs_dont_change_the_prose_test(self):
        self.assertEqual(self.check(HEAD, ENTRY1, ENTRY2), [])

    def test_word_in_a_table_does_not_count_for_an_entry(self):
        replaced = ENTRY2.replace('<p><strong>Desde casa:</strong> Catálogo.</p>',
                                  '<table><tr><td><p><strong>Desde casa:</strong> Catálogo.</p></td></tr></table>')
        problems = self.check(HEAD, ENTRY1, replaced)
        self.assertEqual(len(problems), 1)
        self.assertIn("entry 2 needs 'Desde casa:'", problems[0])

    def test_hidden_template_and_an_empty_label_are_not_a_value(self):
        for label in ('<template><p>Desde casa: Catálogo.</p></template>',
                      '<div hidden><p>Desde casa: Catálogo.</p></div>',
                      '<details><summary>Más</summary><p>Desde casa: Catálogo.</p></details>',
                      '<p><strong>Desde casa:</strong>&nbsp;</p>'):
            with self.subTest(label=label):
                replaced = ENTRY2.replace('<p><strong>Desde casa:</strong> Catálogo.</p>', label)
                self.assertEqual(len(self.check(HEAD, ENTRY1, replaced)), 1)

    def test_other_entry_or_next_section_does_not_supply_missing_prose(self):
        just_labels = '<h3 id="ejemplo-b">Ejemplo B</h3><p>En sala: Original.</p>'
        elsewhere = '<h2>Fuera</h2><p>Desde casa: Ficha</p>'
        self.assertEqual(len(self.check(HEAD, ENTRY1, just_labels, elsewhere)), 1)

    def test_losing_one_header_or_duplicating_section_fails(self):
        self.assertEqual(len(self.check(HEAD, ENTRY1)), 1)
        self.assertEqual(len(self.check(HEAD, ENTRY1, ENTRY2, HEAD, ENTRY1)), 1)

    def test_duplicate_or_unrelated_entry_cannot_hide_loss_of_a_configured_one(self):
        duplicate = ENTRY1.replace('ejemplo-a', 'ejemplo-a-1').replace('Ejemplo A', ' EJEMPLO   A ')
        problems = self.check(HEAD, ENTRY1, duplicate)
        self.assertTrue(any('distinct nonempty heading' in p for p in problems))
        self.assertTrue(any('missing the configured entry #ejemplo-b' in p for p in problems))
        substitute = ENTRY1.replace('ejemplo-a', 'otra-entrada').replace('Ejemplo A', 'Otra entrada')
        problems = self.check(HEAD, ENTRY1, substitute)
        self.assertEqual(len(problems), 1)
        self.assertIn('missing the configured entry #ejemplo-b', problems[0])
        self.assertEqual(self.check(HEAD, ENTRY1, ENTRY2, substitute), [])

    def test_empty_heading_or_repeated_anchor_fails_with_existing_entries(self):
        for extra in (ENTRY1.replace('ejemplo-a', 'extra').replace('Ejemplo A', ' '),
                      ENTRY1.replace('Ejemplo A', 'Título distinto con ancla repetida')):
            with self.subTest(entry=extra):
                self.assertEqual(len(self.check(HEAD, ENTRY1, ENTRY2, extra)), 1)

    def test_non_critical_table_is_allowed(self):
        statement = '<table><tr><td>Otro campo</td><td>Otra cosa.</td></tr></table>'
        self.assertEqual(self.check(HEAD, ENTRY1, statement, ENTRY2), [])

    def test_checks_only_guides_in_nav_and_reports_missing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            errors = set()
            site_check.check_configured_guides(root, True, [{'Other': 'read.md'}], errors)
            self.assertFalse(errors)
            nav = [{'Fuentes': [{'Chile': 'chile-institutional-access.md'}]}]
            site_check.check_configured_guides(root, True, nav, errors)
            line, = errors
            self.assertIn('chile-institutional-access/index.html:', line)
            self.assertIn('cannot read the guide', line)

if __name__ == "__main__":
    unittest.main()
