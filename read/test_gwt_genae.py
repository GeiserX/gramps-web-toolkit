"""Tests for `gwt-read genae`. Invented rows in fixtures/, a fake transport, a fake gate: no request ever leaves
this machine. Run: cd read && python3 -m unittest -v test_gwt_genae"""
import contextlib, io, json, os, unittest

from test_gwt_read import Base, FakeGate, FakeNet, CAPTCHA
import gwt_genae  # noqa: E402
import gwt_read  # noqa: E402
import gwt_rank  # noqa: E402

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
PAGE = {b: open(os.path.join(FIX, 'genae-%s.html' % b), 'rb').read() for b in gwt_genae.BLOCKS}
BUSCAR = open(os.path.join(FIX, 'genae-buscar.html'), 'rb').read()
ANSWERS = [(200, PAGE[b]) for b in gwt_genae.BLOCKS]
EMPTY_FRAME = b'<html><body><div id="resultados"></div></body></html>'
UNPARSEABLE_FORM = (b'<html><body><form id="form-busqueda" action="/buscar">'
                    b'<select name="l"><option value="">Todas</option>'
                    b'<option value="67">Lorca</option></select></form></body></html>')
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

    def test_a_numeric_id_passes_through(self):
        self.assertEqual(gwt_genae.resolve_locality('701', 'mu', self.MAP), ('701', 'Villazul'))
        with self.assertRaises(gwt_genae.LocalityError):
            gwt_genae.resolve_locality('', 'mu', self.MAP)

    def test_a_name_resolves_ignoring_case_accents_and_spaces(self):
        self.assertEqual(gwt_genae.resolve_locality('villazul', 'mu', self.MAP), ('701', 'Villazul'))
        self.assertEqual(gwt_genae.resolve_locality('  Peñafría  (norte) ', 'mu', self.MAP), ('702', 'Peñafria (Norte)'))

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

    def test_a_blank_value_stops(self):
        with self.assertRaises(gwt_genae.LocalityError):
            gwt_genae.resolve_locality('   ', 'mu', self.MAP)

    def test_optgroup_fixture_parses_provinces_and_known_localities(self):
        html = BUSCAR.decode('utf-8')
        self.assertTrue(gwt_genae.is_locality_list(html))
        lmap = gwt_genae.locality_map(html)
        self.assertEqual(gwt_genae.resolve_locality('Lorca', 'mu', lmap), ('67', 'Lorca'))
        self.assertEqual(gwt_genae.resolve_locality('Puerto Lumbreras', 'mu', lmap), ('82', 'Puerto Lumbreras'))
        self.assertEqual(gwt_genae.resolve_locality('Totana', 'mu', lmap), ('94', 'Totana'))
        self.assertEqual(gwt_genae.resolve_locality('Águilas', 'mu', lmap), ('3', 'Aguilas'))
        self.assertEqual(gwt_genae.resolve_locality('Almansa', 'ab', lmap), ('1007', 'Almansa'))
        with self.assertRaises(gwt_genae.LocalityError):
            gwt_genae.resolve_locality('Almansa', 'mu', lmap)

    def test_optgroup_closes_before_trailing_options_without_province(self):
        page = ('<select name="l">'
                '<optgroup data-provincia="mu" label="Murcia"><option value="67">Lorca</option></optgroup>'
                '<option value="999">Fuera</option>'
                '</select>')
        self.assertEqual(gwt_genae.locality_map(page), {'mu': [('67', 'Lorca')]})


    def test_locality_choices_are_read_only_from_the_named_select(self):
        wrong = '<select name="r"><optgroup data-provincia="mu"><option value="31">Zorvalo</option></optgroup></select>'
        right = '<select name="l"><optgroup data-provincia="mu"><option value="67">Zorvalo</option></optgroup></select>'
        self.assertEqual(gwt_genae.locality_map(wrong + right), {'mu': [('67', 'Zorvalo')]})
        self.assertFalse(gwt_genae.is_locality_list(wrong + '<select name="l"><option value="">Todas</option></select>'))
        self.assertFalse(gwt_genae.is_locality_list(right + right))
        self.assertFalse(gwt_genae.is_search_form('<select data-name="l">'))
        self.assertFalse(gwt_genae.is_search_form('<select title=" name=l " name="r">'))
        self.assertEqual(gwt_genae.locality_map(right.replace('name="l"', "name='l'")), {'mu': [('67', 'Zorvalo')]})
        self.assertEqual(gwt_genae.locality_map(right.replace('name="l"', 'name=l')), {'mu': [('67', 'Zorvalo')]})

    def test_search_form_is_recognised_parseable_or_not(self):
        self.assertTrue(gwt_genae.is_search_form(BUSCAR.decode()))
        self.assertTrue(gwt_genae.is_search_form(UNPARSEABLE_FORM.decode()))
        self.assertTrue(gwt_genae.is_search_form("<SELECT class='x' name='l'>"))
        self.assertFalse(gwt_genae.is_search_form(EMPTY_FRAME.decode()))
        self.assertFalse(gwt_genae.is_search_form(SEARCH_FORM.decode()))
        self.assertFalse(gwt_genae.is_search_form('<select name="lang">'))
        self.assertFalse(gwt_genae.is_search_form(''))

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

    def test_a_baptism_row_keeps_its_date_as_a_baptism_and_its_grandparents_as_literal_pairs(self):
        page = ('<section id="bloque-bautismos"><table><tbody>'
                '<tr class="" data-registro-tipo="B" data-registro-id="900099" data-registro-ano="1753">'
                '<td data-col="Nombre">Zqnario</td><td data-col="1º Apellido">Bxztler</td>'
                '<td data-col="Fecha">3 de marzo de 1753</td><td data-col="Padre">Bqnardo</td>'
                '<td data-col="Madre">Jxviera</td><td data-col="Abuelo paterno">Toribio</td>'
                '<td data-col="Abuela paterna">Rosa</td><td data-col="Abuelo materno">Miguel</td>'
                '<td data-col="Abuela materna">Ynes</td></tr></tbody></table></section>')
        c = gwt_genae.candidates(page, 'bautismos')
        self.assertEqual(c[0]['events'], {'baptism': {'year': 1753, 'year_to': 1753, 'place': ''}})   # never relabeled birth
        self.assertEqual(c[0]['locality'], '')
        self.assertEqual([c[0][key] for key, _ in gwt_genae.GRANDPARENT_POSITIONS], ['Toribio', 'Rosa', 'Miguel', 'Ynes'])
        self.assertIsNone(c[0]['paternal_grandparents'])
        self.assertIsNone(c[0]['maternal_grandparents'])
        self.assertEqual([r['role'] for r in c[0]['relatives']], ['father', 'mother'])   # never promoted to relatives

    def test_grouped_source_columns_stay_literal_and_do_not_fill_positions(self):
        cells = '<td data-col="Abuelos paternos">Talo / Mir [duda]</td><td data-col="Abuelos maternos">Cira y Teso</td>'
        c = self.grandparent_cells(cells)
        self.assertEqual((c['paternal_grandparents'], c['maternal_grandparents']), ('Talo / Mir [duda]', 'Cira y Teso'))
        self.assertEqual([c[key] for key, _ in gwt_genae.GRANDPARENT_POSITIONS], [None] * 4)

    def grandparent_cells(self, cells):
        page = ('<section id="bloque-bautismos" data-categoria="bautismos"><table><tbody>'
                '<tr class="" data-registro-tipo="bautismos" data-registro-id="9000123" data-registro-ano="1753">'
                '<td data-col="Nombre">Zim Boral</td>' + cells + '</tr></tbody></table></section>')
        return gwt_genae.candidates(page, 'bautismos')[0]

    def test_a_single_named_position_is_never_confused_with_another(self):
        for i, column in enumerate(('Abuelo paterno', 'Abuela paterna', 'Abuelo materno', 'Abuela materna')):
            c = self.grandparent_cells(f'<td data-col="{column}">Ari</td>')
            self.assertEqual([c[key] for key in ('paternal_grandfather', 'paternal_grandmother',
                                                'maternal_grandfather', 'maternal_grandmother')],
                             [None] * i + ['Ari'] + [None] * (3 - i))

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
        net = FakeNet(gate)                      # nothing to answer: any request would fail this test
        code, _lines, text = self.search(net, gate)
        self.assertEqual(code, 1, text)
        self.assertIn('robots', text)
        self.assertIn('by hand', text)
        self.assertEqual(net.requests, [])
        self.assertEqual(gate.hits, [])
        self.assertEqual(gate.waits, [])
        self.assertEqual(self.out_files(), [])

    def test_a_locality_search_is_refused_too(self):
        gate = FakeGate()
        net = FakeNet(gate)
        code, _lines, text = self.run_genae(['--given', 'Ana', '--surname', 'Zorvalo', '--locality', '701'],
                                            net, gate)
        self.assertEqual(code, 1, text)
        self.assertEqual(net.requests, [])
        self.assertEqual(gate.hits, [])


class LocalityActualMarkup(unittest.TestCase):
    def test_inert_markup_is_not_a_locality_form_or_a_second_control(self):
        control = '<select name="l"><option data-provincia="mu" value="710">Villazul</option></select>'
        ghost = control.replace('Villazul', 'Almarzo').replace('710', '719')
        for before, after in [('<!--', '-->'), ('<script>let t = `', '`;</script>'),
                              ('<template><template>', '</template></template>'),
                              ('<textarea>', '</textarea>'), ('<noscript>', '</noscript>')]:
            with self.subTest(before=before):
                inert = before + ghost + after
                self.assertFalse(gwt_genae.is_search_form(inert))
                self.assertEqual(gwt_genae.locality_map(inert), {})
                self.assertEqual(gwt_genae.locality_map(inert + control), {'mu': [('710', 'Villazul')]})

    def test_inert_options_do_not_supply_places_for_the_real_select(self):
        valid = '<option data-provincia="mu" value="710">Villa<span>zul</span></option>'
        ghost = '<option data-provincia="mu" value="719">Almarzo</option>'
        page = '<select name="l">' + '<!--' + ghost + '-->' + '<template>' + ghost + '</template>' + valid + '</select>'
        self.assertEqual(gwt_genae.locality_map(page), {'mu': [('710', 'Villazul')]})

    def test_tag_shaped_attribute_text_cannot_add_or_hide_a_control(self):
        real = '<select name="l"><option data-provincia="mu" value="710">Villazul</option></select>'
        ghost = '<select name="l"><option data-provincia="mu" value="719">Almarzo</option></select>'
        title = "<br title='" + ghost + "'>"
        self.assertFalse(gwt_genae.is_search_form(title))
        self.assertEqual(gwt_genae.locality_map(title), {})
        self.assertTrue(gwt_genae.is_search_form(title + real))
        self.assertEqual(gwt_genae.locality_map(title + real), {'mu': [('710', 'Villazul')]})

    def test_tag_shaped_title_inside_the_control_is_not_an_option(self):
        page = ('<select name="l"><br title=\'<option data-provincia="mu" value="719">Almarzo</option>\'>'
                '<option data-provincia="mu" value="710">Villa<span title="&lt;option&gt;">zul</span></option></select>')
        self.assertEqual(gwt_genae.locality_map(page), {'mu': [('710', 'Villazul')]})

    def test_ambiguous_attributes_and_raw_text_are_never_location_labels(self):
        page = ('<select name="l"><optgroup data-provincia="mu">'
                '<option value="719" value="720">Almarzo</option>'
                '<option value="721" data-provincia="mu" data-provincia="ab">Brineda</option>'
                '<option value="710">Villa<script>not part of the label</script>zul</option>'
                '</optgroup></select>')
        self.assertEqual(gwt_genae.locality_map(page), {'mu': [('710', 'Villazul')]})

    def test_nested_unfinished_control_cannot_supply_localities(self):
        page = ('<select name="l"><option data-provincia="mu" value="710">Villazul</option>'
                '<select name="other"><option data-provincia="mu" value="719">Almarzo</option></select></select>')
        self.assertTrue(gwt_genae.is_search_form(page))
        self.assertEqual(gwt_genae.locality_map(page), {})
