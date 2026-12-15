"""Differential parity and regression tests for novelty locale tables (#307).

Compares every word list, mapping and regex moved out of novelty/ against main's
original literal values (same members and order; same regex matches/spans/groups
on a generated corpus), plus regression tests for findings 3, 4 and 6.
"""
import copy
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gwt_clues
import gwt_coverage
import gwt_deaths
import gwt_dispensas
import gwt_doubts
import gwt_novelty
import gwt_sponsors
import gwt_vocab
from gwt_novelty_common import fold
from gwt_core.rules import load_locale

# --- Main's original literal values (commit a4ca2d8) -------------------------

MAIN_VOCAB_COLUMNS = {
    'book': ('book', 'libro', 'parroquia', 'parish', 'registro'),
    'text': ('text', 'texto', 'acta', 'transcription', 'transcripcion'),
}
MAIN_VOCAB_IMAGES = ('image', 'imagen', 'vue', 'vista')
MAIN_VOCAB_STOP = frozenset(
    'a al con de del e el en es la las lo los o por que se su sus u un una y '
    'au aux ce dans des du est et le les ne par pas pour qui son sa ses sur une '
    'and in of the to'.split()
)

MAIN_DEAD = re.compile(
    r'\b(difunt[oa]s?|finad[oa]s?|feue?s?|d[eé]funte?s?|d[eé]c[eé]d[eé]e?s?)\b|\(\+\)|\u2020',
    re.IGNORECASE,
)

MAIN_DISP_KINDS = (
    ('consanguinity', re.compile(r'consanguinidad|consanguineo|consanguinite|parentesco(?! espiritual)|\bparente\b')),
    ('affinity', re.compile(r'afinidad|affinite|parentesco espiritual')),
    ('dispensation', re.compile(r'dispensa|dispense')),
    ('impediment', re.compile(r'impedimento|empechement')),
)
MAIN_DISP_BANNS = re.compile(r'amonestacion|proclama|\bbanns?\b|\bbans\b|publications?')
MAIN_DISP_ORDINALS = {
    'primer': 1, 'primero': 1, 'segundo': 2, 'tercer': 3, 'tercero': 3, 'cuarto': 4, 'quinto': 5,
    'premier': 1, 'premiere': 1, 'second': 2, 'seconde': 2, 'deuxieme': 2, 'troisieme': 3,
    'quatrieme': 4, 'cinquieme': 5,
}
MAIN_DISP_ORD = (
    r'\b(primer[o]?|segundo|tercer[o]?|cuarto|quinto|premier|premiere|seconde?|deuxieme|troisieme|quatrieme|cinquieme'
    r'|(?<!\d)[1-5](?:\.?o\b|\u00ba|\.?e\b|\.?eme\b|er\b))(?!\w)'
)
MAIN_DISP_LINK = r'(?:\s+(?:con|y|et|avec)\s+' + MAIN_DISP_ORD + r')?'
MAIN_DISP_MONTH_WORDS = sorted(
    {fold(w) for code in ('es', 'fr') for words in load_locale(code)['months'].values() for w in words}
)
MAIN_DISP_MONTH = '(?:' + '|'.join(re.escape(w) for w in MAIN_DISP_MONTH_WORDS) + ')'
MAIN_DISP_DATE_PAIR = r'(?:\s+(?:con|y|et|avec)\s+(?:' + MAIN_DISP_ORD.replace('(', '(?:', 1) + r'|[0-9]{1,2}\b))?'
MAIN_DISP_DATE_SUFFIX = r'\s+(?:dia|jour|mes|mois|(?:(?:de|del|du)\s+|d[’\x27])?' + MAIN_DISP_MONTH + r')\b'
MAIN_DISP_NOT_DAY = '(?!' + MAIN_DISP_DATE_PAIR + MAIN_DISP_DATE_SUFFIX + ')'
MAIN_DISP_AFTER = re.compile(MAIN_DISP_ORD + MAIN_DISP_LINK + r'\s+(?:grados?|degres?)\b')
MAIN_DISP_LEAD = re.compile(
    r'(?:dispensa|dispense|consanguinidad|consanguinite|afinidad|affinite|parentesco|parente|impedimento|empechement)'
    r'\s+(?:(?:de|en|del|au|du|de la)\s+)*' + MAIN_DISP_ORD + MAIN_DISP_NOT_DAY + MAIN_DISP_LINK
)
MAIN_DISP_CONTEXT = re.compile(
    '|'.join([r'grado|degre'] + [rx.pattern for _, rx in MAIN_DISP_KINDS] + [MAIN_DISP_BANNS.pattern])
)
MAIN_DISP_ALIASES = {
    'groom': ('groom', 'novio'),
    'bride': ('bride', 'novia'),
    'child': ('child', 'hijo', 'hija', 'nombre'),
    'date': ('date', 'fecha'),
    'book': ('book', 'libro'),
    'image': ('image', 'imagen', 'vue'),
    'ark': ('ark',),
}

MAIN_CLUES_ALIAS = {'indicio': 'clue', 'hecho': 'fact'}
MAIN_CLUES_MARRIAGE = ('marriage', 'boda', 'matrimonio')
MAIN_CLUES_CHILD = ('child', 'hijo', 'baptism-of-child')

MAIN_NOVELTY_FOLD = (('ll', 'l'), ('v', 'b'), ('z', 's'), ('y', 'i'), ('h', ''), ('w', 'b'))
MAIN_NOVELTY_PARTICLES = re.compile(r'\b(de|del|la|las|los|y)\b')
MAIN_NOVELTY_JOIN_PARTICLES = ('la',)

MAIN_COVERAGE_HEAD = ['rama', 'libro', 'ark_o_item', 'vue_imagen', 'años', 'comuna', 'hallazgo_o_vacio', 'fecha', 'agente']
MAIN_COVERAGE_RESULTS = ('hallazgo', 'vacio', 'bloqueado', 'parcial')
MAIN_COVERAGE_ALIAS = {'finding': 'hallazgo', 'empty': 'vacio', 'blocked': 'bloqueado', 'partial': 'parcial', 'vacío': 'vacio'}

MAIN_SPONSORS_COLUMNS = {
    'child': ('child', 'hijo', 'hija', 'nombre'),
    'father': ('father', 'padre'),
    'mother': ('mother', 'madre'),
    'godfather': ('godfather', 'padrino'),
    'godmother': ('godmother', 'madrina'),
    'date': ('date', 'fecha'),
    'book': ('book', 'libro'),
    'image': ('image', 'imagen', 'vue'),
    'ark': ('ark',),
    'pgf': ('paternal_grandfather', 'abuelo paterno', 'abuelo_paterno'),
    'pgm': ('paternal_grandmother', 'abuela paterna', 'abuela_paterna'),
    'mgf': ('maternal_grandfather', 'abuelo materno', 'abuelo_materno'),
    'mgm': ('maternal_grandmother', 'abuela materna', 'abuela_materna'),
    'pgf_origin': ('paternal_grandfather_origin', 'origen abuelo paterno', 'origen_abuelo_paterno'),
    'pgm_origin': ('paternal_grandmother_origin', 'origen abuela paterna', 'origen_abuela_paterna'),
    'mgf_origin': ('maternal_grandfather_origin', 'origen abuelo materno', 'origen_abuelo_materno'),
    'mgm_origin': ('maternal_grandmother_origin', 'origen abuela materna', 'origen_abuela_materna'),
    'groom': ('groom', 'novio'),
    'bride': ('bride', 'novia'),
    'groom_father': ('groom_father', 'padre del novio', 'padre_novio'),
    'groom_mother': ('groom_mother', 'madre del novio', 'madre_novio'),
    'bride_father': ('bride_father', 'padre de la novia', 'padre_novia'),
    'bride_mother': ('bride_mother', 'madre de la novia', 'madre_novia'),
}

MAIN_DOUBTS_COLUMNS = {
    'image': ('image', 'imagen', 'vue', 'vista'),
    'text': ('text', 'texto', 'acta', 'transcription', 'transcripcion'),
    'date': ('date', 'fecha'),
    'book': ('book', 'libro'),
}
MAIN_DOUBTS_FIX_COLUMNS = {
    'image': MAIN_DOUBTS_COLUMNS['image'],
    'word': ('word', 'palabra', 'forma'),
    'correction': ('correction', 'correccion', 'lectura'),
}
MAIN_DOUBTS_NOTE = re.compile(r'\s*\(antes: [^)]*(?:\)[^\s)]+)*\)')
MAIN_DOUBTS_SHEET_LABELS = {
    'view': 'vista',
    'book': 'libro',
    'act': 'acta',
    'doubts': 'dudas',
    'word': 'palabra',
    'read_as': 'leida_como',
    'date': 'fecha',
    'context': 'contexto',
}

WHITESPACE_VARIANTS = (' ', '  ', '\t', '\n', '-')


def _matches(rx, text):
    return [(m.span(), m.group(), m.groups()) for m in rx.finditer(text)]


def _dispensas_corpus():
    lines = []
    words = [
        'consanguinidad', 'consanguineo', 'consanguinite', 'parentesco', 'parentesco espiritual',
        'parente', 'parentela', 'afinidad', 'affinite', 'dispensa', 'dispense', 'impedimento',
        'empechement', 'amonestacion', 'proclama', 'bann', 'banns', 'bans', 'banner',
        'publication', 'publications', 'grado', 'grados', 'degre', 'degres',
    ]
    ords = list(MAIN_DISP_ORDINALS) + ['1o', '2o', '2.o', '2\u00ba', '3e', '3.eme', '1er', '6o', '12o']
    preps = ['de', 'en', 'del', 'au', 'du', 'de la']
    links = ['con', 'y', 'et', 'avec']
    units = ['dia', 'jour', 'mes', 'mois', 'enero', 'janvier', 'sept.']
    for w in words:
        lines.extend([w, f'con {w} aqui', f'x{w}y', f'{w}  doble', f'{w}\ttab', f'{w}\nnl'])
    for lead in ('dispensa', 'dispense', 'consanguinidad', 'consanguineo', 'consanguinite',
                 'afinidad', 'affinite', 'parentesco', 'parente', 'impedimento', 'empechement'):
        for prep in ('', 'de', 'en', 'del', 'au', 'du', 'de la'):
            for o1 in ('primer', 'primero', 'segundo', 'tercer', 'tercero', 'cuarto', 'quinto',
                       'premier', 'premiere', 'second', 'seconde', 'deuxieme', '2o', '3\u00ba'):
                mid = f' {prep} ' if prep else ' '
                lines.append(f'{lead}{mid}{o1}')
                lines.append(f'{lead}{mid}{o1} grado')
                lines.append(f'{lead}{mid}{o1} grados')
                lines.append(f'{lead}{mid}{o1} degre')
                lines.append(f'{lead}{mid}{o1} degres')
        for o1, lk, o2 in (('segundo', 'con', 'tercero'), ('tercero', 'y', 'cuarto'),
                           ('deuxieme', 'et', 'troisieme'), ('premier', 'avec', 'second')):
            for ws in WHITESPACE_VARIANTS:
                lines.append(f'{lead}{ws}en{ws}{o1}{ws}{lk}{ws}{o2}')
                lines.append(f'{o1}{ws}{lk}{ws}{o2}{ws}grados')
    for o in ords:
        for u in units:
            lines.append(f'dispensa de {o} {u}')
            lines.append(f'dispensa de {o} de {u}')
            lines.append(f'dispensa de {o} con 15 de {u}')
            lines.append(f'dispensa de {o} d\x27{u}')
            lines.append(f'dispensa de {o} d\u2019{u}')
    return lines


def _deaths_corpus():
    words = [
        'difunto', 'difunta', 'difuntos', 'difuntas', 'finado', 'finada', 'finados', 'finadas',
        'feu', 'feue', 'feus', 'feues', 'defunt', 'défunt', 'defunte', 'défunte', 'defunts',
        'défunts', 'defuntes', 'défuntes', 'decede', 'décédé', 'decedee', 'décédée', 'decedes',
        'décédés', 'decedees', 'décédées', '(+)', '\u2020', 'feux', 'difuntox', 'vivo',
    ]
    lines = []
    for w in words:
        for form in (w, w.upper(), w.title()):
            lines.extend([form, f'Juan {form} Perez', f'Juan\t{form}\nPerez', f'Juan  {form}-Perez'])
    return lines


def _mock_empty_locale(target_code, target_key):
    real = load_locale
    def fake(code):
        tab = copy.deepcopy(real(code))
        if code == target_code:
            tab['novelty'][target_key] = []
        return tab
    return fake


class NoveltyLocaleParityTest(unittest.TestCase):
    def test_exact_tables_and_order_match_main(self):
        # gwt_vocab
        self.assertEqual(gwt_vocab.COLUMNS, MAIN_VOCAB_COLUMNS)
        self.assertEqual(gwt_vocab.IMAGES, MAIN_VOCAB_IMAGES)
        self.assertEqual(gwt_vocab.STOP, MAIN_VOCAB_STOP)
        # gwt_dispensas
        self.assertEqual(gwt_dispensas.ORDINALS, MAIN_DISP_ORDINALS)
        self.assertEqual(list(gwt_dispensas.ALIASES.items()), list(MAIN_DISP_ALIASES.items()))
        # gwt_clues
        self.assertEqual(list(gwt_clues._ALIAS.items()), list(MAIN_CLUES_ALIAS.items()))
        self.assertEqual(gwt_clues.MARRIAGE, MAIN_CLUES_MARRIAGE)
        self.assertEqual(gwt_clues.CHILD, MAIN_CLUES_CHILD)
        # gwt_novelty
        self.assertEqual(gwt_novelty._FOLD, MAIN_NOVELTY_FOLD)
        self.assertEqual(gwt_novelty._JOIN_PARTICLES, MAIN_NOVELTY_JOIN_PARTICLES)
        # gwt_coverage
        self.assertEqual(gwt_coverage.HEAD, MAIN_COVERAGE_HEAD)
        self.assertEqual(gwt_coverage.RESULTS, MAIN_COVERAGE_RESULTS)
        self.assertEqual(list(gwt_coverage._ALIAS.items()), list(MAIN_COVERAGE_ALIAS.items()))
        # gwt_sponsors
        self.assertEqual(list(gwt_sponsors.COLUMNS.items()), list(MAIN_SPONSORS_COLUMNS.items()))
        # gwt_doubts
        self.assertEqual(list(gwt_doubts.COLUMNS.items()), list(MAIN_DOUBTS_COLUMNS.items()))
        self.assertEqual(list(gwt_doubts.FIX_COLUMNS.items()), list(MAIN_DOUBTS_FIX_COLUMNS.items()))
        self.assertEqual(gwt_doubts.SHEET_LABELS, MAIN_DOUBTS_SHEET_LABELS)

    def test_deaths_regex_matches_main_including_capture_group(self):
        corpus = _deaths_corpus()
        self.assertEqual(gwt_deaths.DEAD.search('difunto').groups(), ('difunto',))
        for line in corpus:
            self.assertEqual(_matches(gwt_deaths.DEAD, line), _matches(MAIN_DEAD, line), line)

    def test_dispensas_regexes_match_main_on_generated_corpus(self):
        corpus = _dispensas_corpus()
        self.assertGreater(len(corpus), 1500)
        for (m_name, m_rx), (p_name, p_rx) in zip(MAIN_DISP_KINDS, gwt_dispensas.KINDS):
            self.assertEqual(p_name, m_name)
            for line in corpus:
                self.assertEqual(_matches(p_rx, line), _matches(m_rx, line), (m_name, line))
        for name, m_rx, p_rx in (
            ('BANNS', MAIN_DISP_BANNS, gwt_dispensas.BANNS),
            ('AFTER', MAIN_DISP_AFTER, gwt_dispensas.AFTER),
            ('LEAD', MAIN_DISP_LEAD, gwt_dispensas.LEAD),
        ):
            for line in corpus:
                self.assertEqual(_matches(p_rx, line), _matches(m_rx, line), (name, line))
        # CONTEXT must match main's exact match spans (e.g. 'grado' inside 'grados', 'degre' inside 'degres').
        for line in corpus:
            self.assertEqual(_matches(gwt_dispensas.CONTEXT, line), _matches(MAIN_DISP_CONTEXT, line), ('CONTEXT', line))

    def test_novelty_particles_and_doubts_note_match_main(self):
        for line in (
            'de del la las los y',
            'Juan de la Cruz y del Monte',
            'de  del\tla\nlas',
            'delgado laguna yerno',
        ):
            self.assertEqual(
                _matches(gwt_novelty._PARTICLES_RX, line),
                _matches(MAIN_NOVELTY_PARTICLES, line),
                line,
            )
        for line in (
            'alhaja (antes: alh_ja) y texto',
            'alhaja  (antes: foo)bar) fin',
            'alhaja (despues: alh_ja)',
            'sin nota',
            '\t(antes: a?)',
        ):
            self.assertEqual(_matches(gwt_doubts.NOTE, line), _matches(MAIN_DOUBTS_NOTE, line), line)

    def test_finding_3_consanguineo_does_not_lead_degrees(self):
        self.assertEqual(gwt_dispensas.degrees_in('consanguineo en segundo con tercero'), [])
        self.assertEqual(gwt_dispensas.degrees_in(fold('Consanguíneo premier')), [])
        self.assertEqual(gwt_dispensas.degrees_in('consanguinidad en segundo con tercero'), [(2, 3)])
        self.assertEqual(gwt_dispensas.degrees_in('dispense premier'), [(1, None)])

    def test_finding_4_empty_lists_raise_in_every_novelty_builder(self):
        with self.assertRaises(ValueError):
            gwt_dispensas._alt([])
        with mock.patch.object(gwt_dispensas, 'load_locale', _mock_empty_locale('es', 'dispensation')):
            with self.assertRaises(ValueError):
                gwt_dispensas._words('dispensation')
        with mock.patch.object(gwt_dispensas, 'load_locale', _mock_empty_locale('fr', 'banns_exact')):
            with mock.patch.object(gwt_dispensas, 'load_locale', lambda c: {'novelty': {'banns_exact': []}}):
                with self.assertRaises(ValueError):
                    gwt_dispensas._words('banns_exact', ('es', 'fr', 'en'), require_all=False)
        with mock.patch.object(gwt_deaths, 'load_locale', _mock_empty_locale('fr', 'deceased')):
            with self.assertRaises(ValueError):
                gwt_deaths._build_dead()
        for mod, code, key in (
            (gwt_clues, 'es', 'clue_states'),
            (gwt_novelty, 'es', 'name_particles'),
            (gwt_novelty, 'es', 'name_join_particles'),
            (gwt_vocab, 'en', 'stop'),
            (gwt_coverage, 'es', 'coverage_results'),
            (gwt_sponsors, 'es', 'columns'),
            (gwt_doubts, 'es', 'doubt_note_prefix'),
            (gwt_doubts, 'es', 'doubt_sheet_labels'),
        ):
            with mock.patch.object(mod, 'load_locale', _mock_empty_locale(code, key)):
                with self.assertRaises(ValueError, msg=(mod.__name__, code, key)):
                    mod._req(code, key)

    def test_empty_list_is_lazy_for_unrelated_tool_and_raises_on_use(self):
        repo = Path(__file__).resolve().parents[1]
        patch = (
            "import copy, sys\n"
            f"sys.path.insert(0, {str(repo / 'core')!r})\n"
            f"sys.path.insert(0, {str(repo / 'novelty')!r})\n"
            "import gwt_core.rules as r\n"
            "orig = r.load_locale\n"
            "def fake(code):\n"
            "    tab = copy.deepcopy(orig(code))\n"
            "    if code == 'es':\n"
            "        tab['novelty']['clue_child'] = []\n"
            "    return tab\n"
            "r.load_locale = fake\n"
        )
        # Unrelated tool (gwt-vocab --help) succeeds even when es novelty.clue_child is empty.
        res_vocab = subprocess.run(
            [sys.executable, '-c', patch + "import gwt_vocab; gwt_vocab.main(['--help'])"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_vocab.returncode, 0, res_vocab.stderr)
        # Even the owning tool's --help succeeds until it actually uses the list.
        res_help = subprocess.run(
            [sys.executable, '-c', patch + "import gwt_clues; gwt_clues.main(['--help'])"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(res_help.returncode, 0, res_help.stderr)
        # The owning tool still raises loudly when it uses clue_child.
        res_use = subprocess.run(
            [sys.executable, '-c', patch + "import gwt_clues; gwt_clues.tally([])"],
            capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(res_use.returncode, 0)
        self.assertIn('empty novelty.clue_child', res_use.stderr)

    def test_finding_6_moved_coverage_and_doubts_behaviour(self):
        self.assertEqual(gwt_doubts.correct_token('alh_ja', {'alh_ja': 'alhaja'}), ('alh_ja', 'alhaja (antes: alh_ja)'))
        self.assertIn('vacío', gwt_coverage._ALIAS)
        self.assertEqual(gwt_coverage._ALIAS['vacío'], 'vacio')
        self.assertEqual(gwt_novelty._tokens('Juan La Fota'), gwt_novelty._tokens('Juan Lafota'))
        with tempfile.TemporaryDirectory() as tmp:
            sheet = Path(tmp) / 'sheet.txt'
            gwt_doubts.write_sheet(
                sheet, 'img1', {'book': 'B1', 'acts': [('1800', 'Juan P?rez')]},
                [('P?rez', 'Perez', 'Juan P?rez', '1800')],
            )
            text = sheet.read_text(encoding='utf-8')
            self.assertIn('vista: img1\nlibro: B1\n\nacta (1800):\nJuan P?rez\n\ndudas:\npalabra\tleida_como\tfecha\tcontexto\n', text)


if __name__ == '__main__':
    unittest.main()
