"""Tests for `gwt-read genae`. Invented rows in fixtures/, a fake transport, a fake gate: no request ever leaves
this machine. Run: cd read && python3 -m unittest -v test_gwt_genae"""
import contextlib, io, json, os, unittest

from test_gwt_read import Base, FakeGate, FakeNet, CAPTCHA
import gwt_genae  # noqa: E402
import gwt_read  # noqa: E402
import gwt_rank  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
PAGE = {b: open(os.path.join(FIX, 'genae-%s.html' % b), 'rb').read() for b in gwt_genae.BLOCKS}
ANSWERS = [(200, PAGE[b]) for b in gwt_genae.BLOCKS]
EMPTY_FRAME = b'<html><body><div id="resultados"></div></body></html>'
NO_BOOKS = (b'<aside id="resultados-cobertura"><strong>Sin registros indexados disponibles</strong></aside>'
            b'<section id="bloque-casadas" class="bloque-categoria" data-aviso-cobertura="No hay registros indexados '
            b'de Casadas para los a\xc3\xb1os pedidos en esta localidad."></section>')
SEARCH_FORM = b'<html><body><form id="form-busqueda" action="buscar"><section id="bloque-otro"><table></table></section></form></body></html>'


class Genae(Base):
    def run_genae(self, args, net, gate):
        o, e = io.StringIO(), io.StringIO()
        argv = ['genae', '--cache-dir', self.cache, '--lane', 't', 'search'] + args + ['--out', self.out]
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = gwt_read.main(argv, urlopen=net, gate=gate)
        lines = dict(l.split('\t', 1) for l in o.getvalue().splitlines() if '\t' in l)
        return code, lines, o.getvalue() + e.getvalue()

    def search(self, net, gate, extra=()):
        return self.run_genae(['--given', 'Ana', '--surname', 'Zorvalo'] + list(extra), net, gate)


LOCALITIES = (b'<html><body><form id="form-busqueda" action="buscar">'
              b'<select name="l">'
              b'<option value="" selected>Todas</option>'
              b'<option value="701" data-provincia="mu" data-desde="1700" data-hasta="1900">Villazul</option>'
              b'<option value="702" data-provincia="mu">Pe\xc3\xb1afria (Norte)</option>'
              b'<option value="703" data-provincia="mu">Pe\xc3\xb1afria (Sur)</option>'
              b'<option value="801" data-provincia="ab">Villarreal de Arriba</option>'
              b'</select></form></body></html>')


class Localities(unittest.TestCase):
    MAP = gwt_genae.locality_map(LOCALITIES.decode())

    def test_map_parses_listed_options_by_province(self):
        self.assertEqual(self.MAP['mu'], [('701', 'Villazul'), ('702', 'Peñafria (Norte)'), ('703', 'Peñafria (Sur)')])
        self.assertEqual(self.MAP['ab'], [('801', 'Villarreal de Arriba')])
        self.assertTrue(gwt_genae.is_locality_list(LOCALITIES.decode()))
        self.assertFalse(gwt_genae.is_locality_list(PAGE['bautismos'].decode()))

    def test_a_listed_numeric_id_resolves_to_itself_and_its_name(self):
        self.assertEqual(gwt_genae.resolve_locality('701', 'mu', self.MAP), ('701', 'Villazul'))
        self.assertEqual(gwt_genae.resolve_locality(' 701 ', 'mu', self.MAP), ('701', 'Villazul'))

    def test_an_unknown_id_or_an_id_of_another_province_stops(self):
        # the site ignores an l it does not know: an unchecked id is the same silent regional search as a name
        for lid in ('999', '801'):
            with self.assertRaises(gwt_genae.LocalityError):
                gwt_genae.resolve_locality(lid, 'mu', self.MAP)

    def test_a_name_resolves_ignoring_case_accents_and_spaces(self):
        self.assertEqual(gwt_genae.resolve_locality('villazul', 'mu', self.MAP), ('701', 'Villazul'))
        self.assertEqual(gwt_genae.resolve_locality('  Peñafría  (norte) ', 'mu', self.MAP)[0], '702')

    def test_a_hyphen_folds_like_a_space(self):
        self.assertEqual(gwt_genae.fold('Torre-Mayor'), gwt_genae.fold('torre mayor'))

    def test_a_unique_prefix_is_never_taken_only_suggested(self):
        # a place the site does not list must not silently become a longer listed name
        with self.assertRaises(gwt_genae.LocalityError) as ctx:
            gwt_genae.resolve_locality('Villa', 'mu', self.MAP)
        self.assertIn('did you mean: 701 Villazul', str(ctx.exception))

    def test_two_options_with_one_name_stop_and_list_their_ids(self):
        page = ('<select name="l"><option value="711" data-provincia="mu">Villazul</option>'
                '<option value="712" data-provincia="mu">Villazul</option></select>')
        with self.assertRaises(gwt_genae.LocalityError) as ctx:
            gwt_genae.resolve_locality('Villazul', 'mu', gwt_genae.locality_map(page))
        self.assertIn('711 Villazul', str(ctx.exception))
        self.assertIn('712 Villazul', str(ctx.exception))

    def test_options_parse_whatever_their_attribute_order(self):
        page = '<select name="l"><option data-provincia="mu" class="x" value="701">Villazul</option></select>'
        self.assertTrue(gwt_genae.is_locality_list(page))
        self.assertEqual(gwt_genae.locality_map(page), {'mu': [('701', 'Villazul')]})

    def test_an_option_without_a_numeric_id_is_not_a_locality(self):
        page = '<select name="l"><option value="todas" data-provincia="mu">Todas</option></select>'
        self.assertFalse(gwt_genae.is_locality_list(page))
        self.assertEqual(gwt_genae.locality_map(page), {})

    def test_a_province_the_form_does_not_list_is_a_changed_form_not_a_typo(self):
        with self.assertRaises(gwt_genae.LocalityFormError):
            gwt_genae.resolve_locality('Villazul', 'gr', self.MAP)

    def test_a_name_of_another_province_is_unknown(self):
        with self.assertRaises(gwt_genae.LocalityError):
            gwt_genae.resolve_locality('Villarreal de Arriba', 'mu', self.MAP)

    def test_an_ambiguous_name_stops_and_lists_the_options(self):
        with self.assertRaises(gwt_genae.LocalityError) as ctx:
            gwt_genae.resolve_locality('Peñafria', 'mu', self.MAP)
        self.assertIn('Peñafria (Norte)', str(ctx.exception))
        self.assertIn('Peñafria (Sur)', str(ctx.exception))

    def test_an_unknown_name_stops(self):
        with self.assertRaises(gwt_genae.LocalityError):
            gwt_genae.resolve_locality('Noloconozco', 'mu', self.MAP)


class Parse(unittest.TestCase):
    def test_params_use_the_sites_own_names_and_skip_empty_ones(self):
        self.assertEqual(gwt_genae.params('Ana', 'Zorvalo', '', 'mu', '', 1850, 1900),
                         'n=Ana&a1=Zorvalo&r=mu&d=1850&h=1900')
        self.assertIn('a2=Quirell&r=mu&l=Villazul', gwt_genae.params('', '', 'Quirell', 'mu', 'Villazul'))

    def test_block_urls(self):
        self.assertEqual(gwt_genae.block_url('bautismos', 'n=Ana'), 'https://genae.org/buscar/resultados?n=Ana')
        self.assertEqual(gwt_genae.block_url('defunciones', 'n=Ana'),
                         'https://genae.org/buscar/bloque?categoria=defunciones&n=Ana')

    def test_highlight_marks_inside_a_name_add_no_spaces(self):
        c = gwt_genae.candidates(PAGE['casados'].decode(), 'casados')
        self.assertEqual(c[0]['name'], 'Pedro Zorvalo Brin')

    def test_baptism_row_is_a_principal_with_parents_by_first_name(self):
        c = gwt_genae.candidates(PAGE['bautismos'].decode(), 'bautismos')
        self.assertEqual(c[0]['id'], 'bautismos-9000101')
        self.assertEqual((c[0]['given'], c[0]['surnames']), ('Ana', ['Zorvalo', 'Quirell']))
        self.assertEqual(c[0]['events'], {'baptism': {'year': 1851, 'year_to': 1851, 'place': 'Villazul'}})
        self.assertEqual(c[0]['relatives'], [{'role': 'father', 'name': 'Luis'}, {'role': 'mother', 'name': 'Rosa'}])
        self.assertTrue(c[0]['principal'])

    def test_phonetic_suggestion_is_kept_and_marked(self):
        c = gwt_genae.candidates(PAGE['bautismos'].decode(), 'bautismos')
        self.assertEqual([x['phonetic'] for x in c], [False, True])

    def test_a_marriage_gives_one_candidate_per_spouse_and_never_splits_the_name(self):
        c = gwt_genae.candidates(PAGE['casados'].decode(), 'casados')
        self.assertEqual([x['id'] for x in c], ['matrimonios-9000201-esposo', 'matrimonios-9000201-esposa'])
        self.assertIsNone(c[1]['given'])
        self.assertIsNone(c[1]['surnames'])
        self.assertEqual(c[0]['relatives'][0], {'role': 'spouse', 'name': 'Maria Antonia Lucero Vega'})
        self.assertEqual(c[0]['events']['marriage']['year'], 1875)

    def test_burial_row_is_a_death_event(self):
        c = gwt_genae.candidates(PAGE['defunciones'].decode(), 'defunciones')
        self.assertEqual(c[0]['events'], {'death': {'year': 1899, 'year_to': 1899, 'place': 'Villazul'}})

    def test_a_candidate_points_at_the_search_that_found_it(self):
        c = gwt_genae.candidates(PAGE['defunciones'].decode(), 'defunciones', 'https://genae.org/buscar/bloque?x=1')
        self.assertEqual(c[0]['url'], 'https://genae.org/buscar/bloque?x=1')

    def test_a_block_with_no_indexed_books_is_an_answer_with_no_rows(self):
        self.assertTrue(gwt_genae.is_block(NO_BOOKS.decode(), 'casadas'))
        self.assertEqual(gwt_genae.rows(NO_BOOKS.decode()), [])
        self.assertFalse(gwt_genae.is_block(NO_BOOKS.decode(), 'casados'))

    def test_a_full_page_is_flagged_as_cut(self):
        self.assertFalse(gwt_genae.is_cut(14))
        self.assertTrue(gwt_genae.is_cut(gwt_genae.PAGE_SIZE))

    def test_only_the_block_asked_for_is_an_answer(self):
        self.assertTrue(gwt_genae.is_block(PAGE['casados'].decode(), 'casados'))
        self.assertFalse(gwt_genae.is_block(PAGE['casados'].decode(), 'defunciones'))   # another block
        self.assertFalse(gwt_genae.is_block(EMPTY_FRAME.decode(), 'bautismos'))         # an empty frame
        self.assertFalse(gwt_genae.is_block(SEARCH_FORM.decode(), 'bautismos'))         # the search form
        # the table must be inside the section asked for, and an empty notice is no answer
        self.assertFalse(gwt_genae.is_block('<section id="bloque-casadas" data-aviso-cobertura=""></section>'
                                            '<section id="bloque-casados"><table></table></section>', 'casadas'))
        self.assertFalse(gwt_genae.is_block('<form><table><tbody id="filas-bautismos"></tbody></table></form>', 'bautismos'))


class Refused(Genae):
    """The site disallows /buscar and /registro to robots: the reader refuses before any request, and the shared
    gate is never touched, so no lane is paused by another lane's attempt."""

    def test_a_search_is_refused_before_any_request(self):
        gate = FakeGate()
        net = FakeNet(gate)
        code, _lines, text = self.search(net, gate)
        self.assertEqual(code, 1, text)
        self.assertIn('robots', text)
        self.assertEqual(net.requests, [])
        self.assertEqual(gate.hits, [])
        self.assertEqual(self.out_files(), [])
