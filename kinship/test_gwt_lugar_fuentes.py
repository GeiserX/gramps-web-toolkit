"""gwt-lugar-fuentes on an invented tree.
ROOT <- I10 (father, no place) and I11 (mother, has a place). I10's siblings: I12 (citation: natural de Zorvel),
I13 (note: nacido en la Villa de Quarvan), I14 (note naming the known place Delmor without a birth phrase),
I15 (has a place already, with a note), I16 (a note with no place), I17 (living, with a note). I10's wife I18 has a
christening with a citation 'bautizada en Brenta'. A child I19 has an empty text."""
import contextlib, io, json, os, tempfile, unittest
import gwt_lugar_fuentes as F


def person(n, born, kind='Birth', place=None, cite=(), note=(), death=True, parents=(), families=()):
    refs = [{'ref': f'b{n}'}] + ([{'ref': f'd{n}'}] if death else [])
    birth = {'handle': f'b{n}', 'type': kind, 'date': {'year': born, 'dateval': [1, 1, born, False]}, 'citation_list': list(cite), 'note_list': list(note)}
    if place:
        birth['place'] = place
    events = [birth] + ([{'handle': f'd{n}', 'type': 'Death', 'date': {'year': born + 60, 'dateval': [1, 1, born + 60, False]}}] if death else [])
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': refs, 'parent_family_list': list(parents),
            'family_list': list(families)}, events


def fam(handle, father, mother, kids):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None, 'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [{'ref': f'h{k}'} for k in kids], 'event_ref_list': []}


def dump():
    specs = [
        dict(n='ROOT', born=1990, death=False, parents=['fr']),
        dict(n='I10', born=1760, parents=['f10'], families=['fr', 'fm']), dict(n='I11', born=1762, place='pl-v', families=['fr']),
        dict(n='I12', born=1758, parents=['f10'], cite=['c12']), dict(n='I13', born=1764, parents=['f10'], note=['n13']),
        dict(n='I14', born=1766, parents=['f10'], note=['n14']), dict(n='I15', born=1768, place='pl-d', parents=['f10'], note=['n15']),
        dict(n='I16', born=1770, parents=['f10'], note=['n16']), dict(n='I17', born=1990, death=False, parents=['f10'], note=['n17']),
        dict(n='I18', born=1765, kind='Christening', cite=['c18'], families=['fm']),
        dict(n='I19', born=1795, parents=['fm'], cite=['c19']),
    ]
    people, events = [], []
    for s in specs:
        p, e = person(**s)
        people.append(p)
        events += e
    families = [fam('fr', 'I10', 'I11', ['ROOT']), fam('f10', None, None, ['I10', 'I12', 'I13', 'I14', 'I15', 'I16', 'I17']),
                fam('fm', 'I10', 'I18', ['I19'])]
    citations = [{'handle': 'c12', 'page': 'Bautismo, natural de Zorvel, folio 3'},
                 {'handle': 'c18', 'page': 'Partida: bautizada en Brenta, libro 2'}, {'handle': 'c19', 'page': ''}]
    notes = [{'handle': 'n13', 'text': {'string': 'nacido en la Villa de Quarvan'}},
             {'handle': 'n14', 'text': {'string': 'vecino del pueblo; consta Delmor en el margen'}},
             {'handle': 'n15', 'text': {'string': 'natural de Zorvel'}}, {'handle': 'n16', 'text': {'string': 'sin datos'}},
             {'handle': 'n17', 'text': {'string': 'natural de Zorvel'}}]
    places = [{'handle': 'pl-d', 'name': {'value': 'Delmor'}}, {'handle': 'pl-v', 'name': {'value': 'Vexa'}}]
    return {'objects': {'people': people, 'families': families, 'events': events, 'citations': citations, 'notes': notes,
                        'places': places}}


class Fuentes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'd.json')
        json.dump(dump(), open(self.path, 'w'))

    def cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = F.main(['--dump', self.path, '--root', 'ROOT', *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *extra):
        code, out, _ = self.cli(*extra)
        return code, [l.split('\t') for l in out.splitlines()[1:]]

    def test_the_places_written_in_the_sources_of_the_relatives(self):
        code, rows = self.rows()
        self.assertEqual(code, 0)
        self.assertEqual(rows, [['I10', '1', 'I12', 'hermano', 'Zorvel', 'cita', 'no', 'indicio', 'natural'],
                                ['I10', '1', 'I13', 'hermano', 'Villa de Quarvan', 'nota', 'no', 'indicio', 'natural'],
                                ['I10', '1', 'I14', 'hermano', 'Delmor', 'nota', 'si', 'indicio', 'mencion'],
                                ['I10', '1', 'I18', 'conyuge', 'Brenta', 'cita', 'no', 'indicio', 'bautizado']])

    def test_a_relative_with_a_place_already_is_not_listed(self):
        self.assertNotIn('I15', [r[2] for r in self.rows()[1]])

    def test_a_text_with_no_place_and_an_empty_citation_give_no_row(self):
        got = [r[2] for r in self.rows()[1]]
        self.assertNotIn('I16', got)
        self.assertNotIn('I19', got)

    def test_a_possibly_living_relative_is_not_listed(self):
        self.assertNotIn('I17', [r[2] for r in self.rows()[1]])

    def test_an_ancestor_with_a_place_or_the_root_is_not_a_subject(self):
        got = [r[0] for r in self.rows()[1]]
        self.assertNotIn('I11', got)
        self.assertNotIn('ROOT', got)

    def test_a_christening_counts_like_a_birth(self):
        self.assertIn('I18', [r[2] for r in self.rows()[1]])

    def test_header_and_stderr_count(self):
        _, out, err = self.cli()
        self.assertEqual(out.splitlines()[0], 'person\tgen\tpariente\trelacion\tlugar\tvia\tconocido\tindicio\ttipo_frase')
        self.assertIn('1 ancestor(s)', err)

    def test_json_marks_every_row_indicio(self):
        _, out, _ = self.cli('--json')
        doc = json.loads(out)
        self.assertTrue(doc['indicio'] and all(r['indicio'] for r in doc['rows']))
        self.assertEqual(len(doc['rows']), 4)
        self.assertTrue(all(r['tipo_frase'] for r in doc['rows']))

    def test_max_gen_and_root_and_exit_codes(self):
        self.assertEqual(self.cli('--max-gen', '0')[0], 2)
        self.assertEqual(self.cli('--root', 'Z9')[0], 2)
        self.assertEqual(F.main(['--dump', os.path.join(self.dir, 'none.json'), '--root', 'ROOT']), 2)
        self.assertEqual(self.cli('--root', 'I11')[0], 1)

    def test_the_ancestors_own_sources_are_a_propio_hint(self):
        def f(o):
            o['citations'].append({'handle': 'c10', 'page': 'natural de Zorvel, consta'})
            for e in o['events']:
                if e['handle'] == 'bI10':
                    e['citation_list'] = ['c10']
        self.edit(f)
        rows = self.rows()[1]
        self.assertEqual(rows[0], ['I10', '1', 'I10', 'propio', 'Zorvel', 'cita', 'no', 'indicio', 'natural'])
        self.assertEqual(len(rows), 5)

    def test_a_propio_row_with_a_known_place_says_si(self):
        def f(o):
            o['notes'].append({'handle': 'n10', 'text': {'string': 'natural de Delmor, alli nacio'}})
            for e in o['events']:
                if e['handle'] == 'bI10':
                    e['note_list'] = ['n10']
        self.edit(f)
        self.assertEqual(self.rows()[1][0], ['I10', '1', 'I10', 'propio', 'Delmor', 'nota', 'si', 'indicio', 'natural'])

    def test_a_propio_row_never_comes_from_an_ancestor_with_a_place(self):
        def f(o):
            o['citations'].append({'handle': 'c15', 'page': 'natural de Zorvel'})
            for e in o['events']:
                if e['handle'] == 'bI15':
                    e['citation_list'] = ['c15']
        self.edit(f)
        self.assertEqual([r for r in self.rows()[1] if r[3] == 'propio'], [])

    def marriage(self, o, who, handle, page):
        o['citations'].append({'handle': handle, 'page': page})
        o['events'].append({'handle': 'm' + handle, 'type': 'Marriage', 'date': {'year': 1820}, 'citation_list': [handle]})
        o['families'].append({'handle': 'f' + handle, 'father_handle': 'h' + who, 'mother_handle': None,
                              'child_ref_list': [], 'event_ref_list': [{'ref': 'm' + handle}]})
        self.by_id(o, who)['family_list'] = ['f' + handle]

    def test_the_marriage_of_a_child_is_a_hint(self):
        def f(o):
            self.marriage(o, 'I19', 'c19b', 'casamiento: natural de Harlo, feligres')
        self.edit(f)
        self.assertIn(['I10', '1', 'I19', 'hijo', 'Harlo', 'cita', 'no', 'indicio', 'boda'], self.rows()[1])

    def test_the_own_marriage_of_the_ancestor_is_a_propio_hint(self):
        def f(o):
            self.marriage(o, 'I10', 'c10m', 'velaciones: natural de Zorvel')
        self.edit(f)
        self.assertIn(['I10', '1', 'I10', 'propio', 'Zorvel', 'cita', 'no', 'indicio', 'boda'], self.rows()[1])

    def test_a_marriage_of_a_relative_with_a_place_gives_no_row(self):
        def f(o):
            self.marriage(o, 'I15', 'c15m', 'casamiento: natural de Harlo')
        self.edit(f)
        self.assertEqual([r for r in self.rows()[1] if r[2] == 'I15'], [])

    def test_only_marriage_events_of_the_families_are_read(self):
        def f(o):
            o['citations'].append({'handle': 'c19d', 'page': 'natural de Harlo'})
            o['events'].append({'handle': 'x19', 'type': 'Death', 'date': {'year': 1860}, 'citation_list': ['c19d']})
            o['families'].append({'handle': 'fx19', 'father_handle': 'hI19', 'mother_handle': None,
                                  'child_ref_list': [], 'event_ref_list': [{'ref': 'x19'}]})
            self.by_id(o, 'I19')['family_list'] = ['fx19']
        self.edit(f)
        self.assertEqual([r for r in self.rows()[1] if r[2] == 'I19'], [])

    def test_a_marriage_shared_with_the_spouse_is_read_once(self):
        def f(o):
            o['citations'].append({'handle': 'c10s', 'page': 'velaciones: natural de Zorvel'})
            o['events'].append({'handle': 'm10s', 'type': 'Marriage', 'date': {'year': 1785}, 'citation_list': ['c10s']})
            for fam_ in o['families']:
                if fam_['handle'] == 'fm':
                    fam_['event_ref_list'] = [{'ref': 'm10s'}]
        self.edit(f)
        rows = [r for r in self.rows()[1] if r[4] == 'Zorvel' and r[2] in ('I10', 'I18')]
        self.assertEqual(rows, [['I10', '1', 'I10', 'propio', 'Zorvel', 'cita', 'no', 'indicio', 'boda']])

    def test_the_kind_of_each_birth_phrase(self):
        self.assertEqual(F.phrase_kind('natural de Zorvel', 'Zorvel'), 'natural')
        self.assertEqual(F.phrase_kind('nacido en Zorvel', 'Zorvel'), 'natural')
        self.assertEqual(F.phrase_kind('oriundo de Zorvel', 'Zorvel'), 'natural')
        self.assertEqual(F.phrase_kind('bautizado en Zorvel', 'Zorvel'), 'bautizado')
        self.assertEqual(F.phrase_kind('vecino de Zorvel', 'Zorvel'), 'vecino')
        self.assertEqual(F.phrase_kind('consta Zorvel en el margen', 'Zorvel'), 'mencion')
        self.assertEqual(F.phrase_kind('vecino de Delmor, natural de Zorvel', 'Zorvel'), 'natural')
        self.assertEqual(F.phrase_kind('naturales de Zorvel', 'Zorvel'), 'natural')

    def test_the_kind_of_two_phrases_in_one_text(self):
        self.assertEqual(F.phrase_kind('natural de Zorvel y bautizado en Brenta', 'Brenta'), 'bautizado')

    def test_a_vecino_phrase_says_vecino(self):
        def f(o):
            for n in o['notes']:
                if n['handle'] == 'n13':
                    n['text'] = {'string': 'vecino de Quarvan'}
        self.edit(f)
        self.assertIn(['I10', '1', 'I13', 'hermano', 'Quarvan', 'nota', 'no', 'indicio', 'vecino'], self.rows()[1])

    def test_the_kind_comes_from_a_text_of_the_same_via(self):
        def f(o):
            o['notes'].append({'handle': 'n12', 'text': {'string': 'vecino de Zorvel'}})
            for e in o['events']:
                if e['handle'] == 'bI12':
                    e['note_list'] = ['n12']
        self.edit(f)
        rows = [r for r in self.rows()[1] if r[4] == 'Zorvel']
        self.assertEqual(rows, [['I10', '1', 'I12', 'hermano', 'Zorvel', 'cita', 'no', 'indicio', 'natural'],
                                ['I10', '1', 'I12', 'hermano', 'Zorvel', 'nota', 'no', 'indicio', 'vecino']])

    def test_the_kind_is_read_from_a_text_that_writes_the_place(self):
        def f(o):
            o['citations'].append({'handle': 'c12x', 'page': 'folio 7, sin lugar'})
            for e in o['events']:
                if e['handle'] == 'bI12':
                    e['citation_list'] = ['c12x', 'c12']
        self.edit(f)
        rows = [r for r in self.rows()[1] if r[4] == 'Zorvel']
        self.assertEqual(rows, [['I10', '1', 'I12', 'hermano', 'Zorvel', 'cita', 'no', 'indicio', 'natural']])

    def test_an_event_that_is_not_a_birth_does_not_set_the_kind(self):
        def f(o):
            o['citations'].append({'handle': 'c12d', 'page': 'vecino de Zorvel'})
            for e in o['events']:
                if e['handle'] == 'dI12':
                    e['citation_list'] = ['c12d']
            self.by_id(o, 'I12')['event_ref_list'] = [{'ref': 'dI12'}, {'ref': 'bI12'}]
        self.edit(f)
        rows = [r for r in self.rows()[1] if r[4] == 'Zorvel']
        self.assertEqual(rows, [['I10', '1', 'I12', 'hermano', 'Zorvel', 'cita', 'no', 'indicio', 'natural']])

    def test_a_known_place_with_hyphens_is_found_in_a_text(self):
        def f(o):
            o['places'].append({'handle': 'pl-vq', 'name': {'value': 'Val-de-Quarvan'}})
            for n in o['notes']:
                if n['handle'] == 'n16':
                    n['text'] = {'string': 'consta Val-de-Quarvan en el margen'}
                if n['handle'] == 'n14':
                    n['text'] = {'string': 'consta Delmor, en el margen'}
        self.edit(f)
        rows = self.rows()[1]
        self.assertIn(['I10', '1', 'I16', 'hermano', 'Val-de-Quarvan', 'nota', 'si', 'indicio', 'mencion'], rows)
        self.assertIn(['I10', '1', 'I14', 'hermano', 'Delmor', 'nota', 'si', 'indicio', 'mencion'], rows)

    def test_a_note_of_a_citation_is_read(self):
        def f(o):
            o['notes'].append({'handle': 'n16c', 'text': {'string': 'natural de Zorvel'}})
            o['citations'].append({'handle': 'c16', 'page': 'folio 4', 'note_list': ['n16c']})
            for e in o['events']:
                if e['handle'] == 'bI16':
                    e['citation_list'] = ['c16']
                    e['note_list'] = []
        self.edit(f)
        self.assertEqual([r for r in self.rows()[1] if r[2] == 'I16'],
                         [['I10', '1', 'I16', 'hermano', 'Zorvel', 'nota', 'no', 'indicio', 'natural']])

    def test_a_note_of_a_citation_and_of_the_event_is_read_once(self):
        def f(o):
            o['notes'].append({'handle': 'n16c', 'text': {'string': 'natural de Zorvel'}})
            o['citations'].append({'handle': 'c16', 'page': 'folio 4', 'note_list': ['n16c']})
            for e in o['events']:
                if e['handle'] == 'bI16':
                    e['citation_list'] = ['c16']
                    e['note_list'] = ['n16c']
        self.edit(f)
        self.assertEqual([r for r in self.rows()[1] if r[2] == 'I16'],
                         [['I10', '1', 'I16', 'hermano', 'Zorvel', 'nota', 'no', 'indicio', 'natural']])

    def test_each_row_keeps_the_kind_of_its_own_text(self):
        def f(o):
            o['citations'] += [{'handle': 'c16v', 'page': 'vecino de Zorvel'}, {'handle': 'c16n', 'page': 'natural de Zorvel'}]
            for e in o['events']:
                if e['handle'] == 'bI16':
                    e['citation_list'] = ['c16v', 'c16n']
        self.edit(f)
        self.assertEqual([r[8] for r in self.rows()[1] if r[2] == 'I16'], ['vecino', 'natural'])

    def test_a_wrapped_event_type_is_read_as_its_text(self):
        def f(o):
            for e in o['events']:
                if e['handle'] == 'bI12':
                    e['type'] = {'string': 'Birth'}
            self.marriage(o, 'I19', 'c19w', 'casamiento: natural de Harlo')
            for e in o['events']:
                if e['handle'] == 'mc19w':
                    e['type'] = {'string': 'Marriage'}
        self.edit(f)
        rows = self.rows()[1]
        self.assertIn(['I10', '1', 'I12', 'hermano', 'Zorvel', 'cita', 'no', 'indicio', 'natural'], rows)
        self.assertIn(['I10', '1', 'I19', 'hijo', 'Harlo', 'cita', 'no', 'indicio', 'boda'], rows)

    def edit(self, fn):
        data = dump()
        fn(data['objects'])
        json.dump(data, open(self.path, 'w'))

    def by_id(self, objs, pid):
        return [p for p in objs['people'] if p['gramps_id'] == pid][0]

    def test_only_birth_baptism_and_christening_events_are_read(self):
        def f(o):
            for e in o['events']:
                if e['handle'] == 'dI16':
                    e['citation_list'] = ['c12']
        self.edit(f)
        self.assertNotIn('I16', [r[2] for r in self.rows()[1]])

    def test_a_possibly_living_ancestor_is_not_a_subject(self):
        def f(o):
            for e in o['events']:
                if e['handle'] == 'bI10':
                    e['date'] = {'year': 1920, 'dateval': [1, 1, 1920, False]}
            self.by_id(o, 'I10')['event_ref_list'] = [{'ref': 'bI10'}]
        self.edit(f)
        self.assertEqual(self.cli()[0], 1)

    def test_an_ancestor_with_a_birth_place_is_not_a_subject(self):
        def f(o):
            for e in o['events']:
                if e['handle'] == 'bI10':
                    e['place'] = 'pl-v'
        self.edit(f)
        self.assertEqual(self.cli()[0], 1)

    def test_a_spouse_met_in_two_families_is_read_once(self):
        def f(o):
            o['families'].append(fam('fm2', 'I10', 'I18', []))
            self.by_id(o, 'I10')['family_list'].append('fm2')
        self.edit(f)
        self.assertEqual([r[2] for r in self.rows()[1]].count('I18'), 1)

    def test_max_gen_limits_the_generations_walked(self):
        def f(o):
            p, e = person('I20', 1730, families=['f20'])
            o['people'].append(p)
            o['events'] += e
            o['families'].append(fam('f20', 'I20', None, ['I10']))
            self.by_id(o, 'I10')['parent_family_list'] = ['f20', 'f10']
            for e in o['events']:
                if e['handle'] == 'bI10':
                    e['citation_list'] = ['c12']
        self.edit(f)
        self.assertIn('2', [r[1] for r in self.rows()[1]])
        self.assertEqual({r[1] for r in self.rows('--max-gen', '1')[1]}, {'1'})

    def test_a_place_found_by_a_phrase_and_as_a_known_name_is_one_place(self):
        self.assertEqual(F.written_places('natural de Delmor', ['Delmor']), ['Delmor'])

    def test_a_citation_text_may_be_a_dict(self):
        self.assertEqual(F.text_of({'text': {'string': 'abc'}}), 'abc')
        self.assertEqual(F.text_of({'page': ' '}), '')

    def test_the_same_place_written_twice_in_one_text_is_one_row(self):
        self.assertEqual(F.written_places('natural de Zorvel y bautizado en Zorvel', []), ['Zorvel'])

    def test_a_closing_quotation_mark_is_not_part_of_the_place(self):
        self.assertEqual(F.written_places('natural de Zorvel\u00bb. Pagina 12', []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de Zorvel" y de Delmor', []), ['Zorvel'])
        self.assertEqual(F.written_places("natural de Zorvel' fin", []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de Zorvel (Delmor)', []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de Zorvel(Delmor)', []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de Zorvel\u00abDelmor', []), ['Zorvel'])

    def test_an_opening_quotation_mark_before_the_place_is_read_but_not_kept(self):
        self.assertEqual(F.written_places('natural de \u00abZorvel, vecino', []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de \u00abZorvel\u00bb', []), ['Zorvel'])
        self.assertEqual(F.written_places('natural de "Delmor"', ['Delmor']), ['Delmor'])

    def test_a_place_with_a_known_name_before_a_quotation_mark_is_known(self):
        self.assertEqual(F.written_places('natural de Zorvel\u00bb', ['Zorvel']), ['Zorvel'])

    def test_a_known_place_is_found_as_a_whole_word_only(self):
        self.assertEqual(F.written_places('el Delmorado', ['Delmor']), [])
        self.assertEqual(F.written_places('el delmor', ['Delmor']), ['Delmor'])


def chain_dump():
    """root (1990) up a dated chain to a punta with no events at all (gen 7); its child has a note, no place."""
    years = [1990, 1960, 1935, 1910, 1885, 1860, 1810]
    ids = ['R'] + [f'A{i}' for i in range(1, 7)]
    people, events, families, notes = [], [], [], []
    for i, pid in enumerate(ids):
        p, e = person(pid, years[i], note=['nc'] if i == 6 else [],
                      parents=[f'f{i}'], families=[f'f{i - 1}'] if i else [])
        people.append(p)
        events += e
    for i in range(len(ids) - 1):
        families.append(fam(f'f{i}', ids[i + 1], None, [ids[i]]))
    people.append({'gramps_id': 'PU', 'handle': 'hPU', 'event_ref_list': [], 'parent_family_list': [],
                   'family_list': ['f6'],
                   'primary_name': {'first_name': 'Y', 'surname_list': [{'surname': 'Invented'}]}})
    families.append(fam('f6', 'PU', None, ['A6']))
    notes.append({'handle': 'nc', 'text': {'string': 'nacido en la Villa de Quarvan'}})
    return {'objects': {'people': people, 'families': families, 'events': events, 'citations': [], 'notes': notes,
                        'places': []}}


class VivosGen6(unittest.TestCase):
    """A punta with no events at all is long dead when it sits deep, and its relatives' sources are read."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'c.json')
        json.dump(chain_dump(), open(self.path, 'w'))

    def test_a_punta_with_no_events_at_gen_7_is_a_subject(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = F.main(['--dump', self.path, '--root', 'R'])
        rows = [l.split('\t') for l in out.getvalue().splitlines()[1:]]
        self.assertEqual(0, code)
        self.assertEqual([['PU', '7', 'A6', 'hijo', 'Villa de Quarvan', 'nota', 'no', 'indicio', 'natural']],
                         [r for r in rows if r[0] == 'PU'])


if __name__ == '__main__':
    unittest.main()
