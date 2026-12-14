"""gwt-ventanas on an invented tree.
ROOT (living) <- I10 (father, Death 1901 "Delmor Quarvan, 66, tejedor") and I11 (mother).
I10 <- I12 (father, no birth date) and I14. I12 <- I20 (contradictory mentions) and I21.
I11 <- I40 (living) and I41. I22 is another child of I20: his birth act ages I20.
I50 is a dead child of I10 and I11: his birth act ages I11 (the living root's act does not)."""
import contextlib, io, json, os, tempfile, unittest
import gwt_ventanas as V


def ev(handle, kind, year, desc=None):
    out = {'handle': handle, 'type': kind, 'date': {'year': year, 'dateval': [1, 1, year, False]}}
    if desc:
        out['description'] = desc
    return out


def person(n, refs, first, surname, parents=(), families=()):
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': [{'ref': r} for r in refs],
            'parent_family_list': list(parents), 'family_list': list(families),
            'primary_name': {'first_name': first, 'surname_list': [{'surname': surname}]}}


def fam(handle, father, mother, kids):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None,
            'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [{'ref': f'h{k}'} for k in kids], 'event_ref_list': []}


def dump():
    people = [
        person('ROOT', ['b-root', 'x-root'], 'Rosa', 'Quarvan', parents=['fr']),
        person('I10', ['b10', 'd10'], 'Delmor', 'Quarvan', parents=['f10'], families=['fr']),
        person('I11', ['b11', 'd11'], 'Vexa', 'Nerid', parents=['f40'], families=['fr']),
        person('I12', ['d12'], 'Harlo', 'Quarvan', parents=['f20'], families=['f10']),
        person('I14', ['d14'], 'Maria', 'Brenta', families=['f10']),
        person('I20', ['d20'], 'Zorvel', 'Quarvan', families=['f20']),
        person('I21', ['d21'], 'Elena', 'Harlo', families=['f20']),
        person('I22', ['b22'], 'Jorge', 'Quarvan', parents=['f20']),
        person('I40', ['b40'], 'Miguel', 'Harlo', families=['f40']),
        person('I41', ['d41'], 'Rosa', 'Vexa', families=['f40']),
        person('I50', ['b50', 'd50', 'x50'], 'Tomas', 'Quarvan', parents=['fr']),
    ]
    events = [
        ev('b-root', 'Birth', 1990, 'hijo de Quarvan Delmor y Vexa Nerid, 25 anos'),
        ev('x-root', 'Census', 1991, 'hijo de Vexa Nerid, 99 anos'),
        ev('b10', 'Birth', 1835, 'hijo de Harlo Quarvan 41 ans'),
        ev('d10', 'Death', 1901, 'Delmor Quarvan, 66, tejedor'),
        ev('b11', 'Birth', 1965, 'hija de Miguel Harlo 40 anos'),
        ev('d11', 'Death', 2020),
        ev('d12', 'Death', 1860),
        ev('d14', 'Death', 1870),
        ev('d20', 'Death', 1800, 'Zorvel Quarvan, 30, tejedor'),
        ev('d21', 'Death', 1805),
        ev('b22', 'Birth', 1794, 'hijo de Zorvel Quarvan, 50 ans'),
        ev('b40', 'Birth', 1930),
        ev('d41', 'Death', 1999),
        ev('b50', 'Birth', 1985, 'hijo de Vexa Nerid, 20 anos'),
        ev('x50', 'Census', 1986, 'hijo de Vexa Nerid, 99 anos'),
        ev('d50', 'Death', 2010),
    ]
    families = [fam('fr', 'I10', 'I11', ['ROOT', 'I50']), fam('f10', 'I12', 'I14', ['I10']),
                fam('f20', 'I20', 'I21', ['I12', 'I22']), fam('f40', 'I40', 'I41', ['I11'])]
    return {'objects': {'people': people, 'families': families, 'events': events, 'places': []}}


# The deceased's own age in common phrasings (#315 review): each must give I10, dead in 1901, the window 1830-1831.
DECEASED_AT_70 = (
    'Delmor Quarvan, labrador, edad 70 años',
    'Delmor Quarvan, natural de Teruel, edad 70 años',
    'Delmor Quarvan, viudo de María Ruiz, de edad 70 años',
    'Delmor Quarvan, casado con María Ruiz, edad 70 años',
    'Delmor Quarvan, hijo de Juan Quarvan y de María Ruiz, edad 70 años',
    'falleció ayer en esta villa Delmor Quarvan, edad 70 años',
    'En esta parroquia se dio sepultura a Delmor Quarvan, edad 70 años',
    'Acte de décès de Delmor Quarvan, âgé de 70 ans',
    'Le maire déclare que Delmor Quarvan, âgé de 70 ans, est décédé',
    'Sont comparus Jean Valnor et Pierre Torma, témoins, lesquels ont déclaré que Delmor Quarvan, âgé de 70 ans, est décédé',
    'Le 3 mars est décédé Delmor Quarvan, âgé de 70 ans',
    "L'officier de l'état civil constate le décès de Delmor Quarvan, âgé de 70 ans",
    "Le 3 mars, devant nous officier de l'état civil, Delmor Quarvan, âgé de 70 ans, est décédé",
    'Certifico y declaro que Delmor Quarvan, edad 70 años, falleció',
    'Delmor Quarvan, officier en retraite, âgé de 70 ans, est décédé',
    'Testigos Juan y Pedro. Delmor Quarvan, de 70 años',
    'Juan Ruiz, testigo, labrador, Delmor Quarvan, edad 70 años',  # a role reaches two comma parts, no more
    'Falleció Delmor Quarvan, notario, edad 70 años',  # an office that opens its part is the deceased's trade
    'Falleció Delmor Quarvan, cura de esta parroquia, edad 70 años',
    'Décédé Delmor Quarvan, juge, âgé de 70 ans',
    'Testigo Juan Gil. Delmor Quarvan, edad 70 años',  # a full stop after a short surname ends the clause
    'testigo Juan Ruiz, en el hospital falleció Delmor Quarvan, edad 70 años',  # «al» inside «hospital» is no «al»
    'compareció Juan Ruiz y reconoció el cadáver de Delmor Quarvan, edad 70 años',  # a word for the dead ends a party's reach
    'Ante el testigo Juan Ruiz se dio sepultura a Delmor Quarvan, edad 70 años',
    'comparecio Tomas Brenta, testigo, edad 40 anos, fallecio Delmor Quarvan, de edad de 70 anos',
    'delmor quarvan, labrador, edad 70 anos',  # text all of one case: a one-word part is a trade, not a name
)

# An age that belongs to someone else in the act: the deceased gets no window from it.
NOT_THE_DECEASEDS = (
    'murió Delmor Quarvan, ante el juez Juan Ruiz, edad 40 años',
    'murió Delmor Quarvan, ante el juez Juan Ruiz, labrador, edad 40 años',
    'murió Delmor Quarvan, ante el cura Juan Ruiz, edad 40 años',
    'murió Delmor Quarvan, ante el cura Juan Ruiz, labrador, edad 40 años',
    'murió Delmor Quarvan, albacea Juan Ruiz, edad 40 años',
    'murió Delmor Quarvan, albacea Juan Ruiz, labrador, edad 40 años',
    'murió Delmor Quarvan, su hijo Juan Quarvan, edad 40 años',
    'murió Delmor Quarvan, su hijo Juan Quarvan, labrador, edad 40 años',
    'murió Delmor Quarvan, presentes Juan Ruiz y Pedro Gil, edad 40 años',
    'murió Delmor Quarvan, presentes Juan Ruiz y Pedro Gil, labradores, edad 40 años',
    'murió Delmor Quarvan, asistentes Juan Ruiz y Pedro Gil, edad 40 años',
    'murió Delmor Quarvan, asistentes Juan Ruiz y Pedro Gil, labradores, edad 40 años',
    'murió Delmor Quarvan, testigo Juan Ruiz, hijo del difunto, edad 40 años',
    'fallecio Delmor Quarvan, testigo Tomas Brenta, hijo del ya difunto Delmor Quarvan de edad 40 anos',
    'fallecio Delmor Quarvan, Juan Delmor Quarvan 40 anos',  # another first given name is another person
    'murió Delmor Quarvan, testigo D. Juan Ruiz, labrador, edad 40 años',  # «D.» is no full stop
    'murió Delmor Quarvan, ante el notario Juan Ruiz, labrador, edad 40 años',
    'fallecio Delmor Quarvan, testigo Tomas Brenta, hijo del difunto Delmor Quarvan de edad 40 anos',
    'murió Delmor Quarvan; el declarante, hijo del finado, de edad de 40 años',
    'murió Delmor Quarvan, madrinas Rosa Ruiz y Ana Gil, labradoras, edad 40 años',
    'décédé Delmor Quarvan, déclarant Jean Valnor, cultivateur, âgé de 40 ans',
    'décédé Delmor Quarvan, parrains Jean Valnor et Pierre Torma, cultivateurs, âgé de 40 ans',
    'murio delmor quarvan, tomas brenta, edad 40 anos',  # text all of one case: two words name a person
)


class Mentions(unittest.TestCase):
    def test_the_measured_formats(self):
        found = V.mentions('fallecio Julen Dorvay, 39, tuilier; de edad 42; el padre 37ans; age de 51')
        self.assertEqual([(m['name'], m['age']) for m in found],
                         [('julen dorvay', 39), ('', 42), ('el padre', 37), ('', 51)])
        self.assertEqual(V.mentions('fallecio Julen Dorvay; su hijo de edad 42'), [])  # the son's age, not his

    def test_stuck_number_and_accented_unit(self):
        found = V.mentions('hijo de Harlo Quarvan 37ans')
        self.assertEqual([(m['name'], m['age']) for m in found], [('hijo de harlo quarvan', 37)])
        found = V.mentions('agé de 66')
        self.assertEqual([m['age'] for m in found], [66])

    def test_one_number_one_mention(self):
        found = V.mentions('de edad de 37 anos')
        self.assertEqual(len(found), 1)

    def test_an_impossible_age_is_dropped(self):
        self.assertEqual(V.mentions('murio a los 150 anos'), [])

    def test_the_age_belongs_to_the_nearest_name(self):
        found = V.mentions('hijo de Quarvan Delmor y Vexa Nerid, 25 anos')
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['name'], 'vexa nerid')
        self.assertEqual(found[0]['quote'], 'Vexa Nerid, 25 anos')

    def test_y_de_splits_two_names(self):
        found = V.mentions('hijo de Delmor Quarvan 40 ans y de Vexa Quarvan 35 ans')
        self.assertEqual([(m['name'], m['age']) for m in found],
                         [('hijo de delmor quarvan', 40), ('vexa quarvan', 35)])

    def test_a_spouse_age_is_not_the_ancestors(self):
        self.assertEqual(V.mentions('bautice a Maria hijo de Pedro Almarzo casado con Rita Velande 30 anos'), [])
        self.assertEqual(V.mentions('hijo de Pedro Almarzo casado con Rita Quarvan 30 anos'), [])
        self.assertEqual(V.mentions('esposo de Vexa Quarvan 35 ans'), [])

    def test_a_wife_label_drops_the_age(self):
        self.assertEqual(V.mentions('padre Pedro Almarzo mujer Rita Velande 30 anos'), [])

    def test_a_widow_age_stays_hers(self):
        self.assertEqual(V.mentions('hijo de Rita Velande viuda de Pedro Almarzo 50 anos'), [])

    def test_a_grandfather_age_stays_his(self):
        self.assertEqual(V.mentions('hijo de Pedro Almarzo abuelos paternos Juan Almarzo 70 anos'), [])
        self.assertEqual(V.mentions('nieto de Juan Almarzo 70 anos'), [])
        self.assertEqual(V.mentions('nieto de Harlo Quarvan 80 ans'), [])
        self.assertEqual(V.mentions('hija de Pedro Almarzo y Rosa Velande, nieta de Juan Almarzo 70 anos'), [])

    def test_a_doubtful_digit_is_not_an_age(self):
        self.assertEqual(V.mentions('agé de 5? ans'), [])
        self.assertEqual([(m['name'], m['age']) for m in V.mentions('Julen Dorvay, 70 anos (margen: 76)')],
                         [('julen dorvay', 70)])

    def test_a_bare_relation_word_is_not_a_nameless_age(self):
        self.assertEqual(V.mentions('Julen Dorvay, viudo, 70 anos (margen: 76)'), [])

    def test_an_office_drops_the_age(self):
        self.assertEqual(V.mentions('el maire Pierre Zelnu, 40, firma'), [])
        self.assertEqual(V.mentions('el testigo Juan Almarzo 60 anos'), [])

    def test_an_explicit_age_keeps_the_name_before_it(self):
        found = V.mentions('hijo de Harlo Quarvan age de 41 ans')
        self.assertEqual([(m['name'], m['age']) for m in found], [('hijo de harlo quarvan', 41)])
        self.assertEqual(found[0]['quote'], 'hijo de Harlo Quarvan age de 41')
        self.assertEqual([(m['name'], m['age'], m['quote']) for m in V.mentions('fallecio age de 66')], [('', 66, 'age de 66')])

    def test_an_explicit_age_after_a_relation_word_is_the_relatives(self):
        self.assertEqual(V.mentions('fallecio Delmor Quarvan; su viuda Rosa Quarvan de edad 70 anos'), [])
        self.assertEqual(V.mentions('fallecio Delmor Quarvan, su viuda Rosa Quarvan, edad 70 anos'), [])
        self.assertEqual(V.mentions('fallecio Delmor Quarvan, viuda Rosa Quarvan, edad 70 anos'), [])

    def test_a_witness_or_godparent_age_after_a_comma_is_dropped(self):
        for text in (
            'fallecio Delmor Quarvan, testigo Tomas Brenta, edad 40 anos',
            'fallecio Delmor Quarvan, testigo Tomas Brenta, labrador, edad 40 anos',
            'fallecio Delmor Quarvan, padrino Pedro Almarzo, edad 45 anos',
            'fallecio Delmor Quarvan, madrina Lucia Nerid, de edad de 50 anos',
            'fallecio Delmor Quarvan, declarante Tomas Brenta, edad 38 anos',
            'fallecio Delmor Quarvan, compareciente Tomas Brenta, edad 38 anos',
            'fallecio Delmor Quarvan; testigos Tomas Brenta y Pedro Almarzo, edad 40 anos',
            'decede Delmor Quarvan, temoin Benoit Valnor, age de 40 ans',
            'decede Delmor Quarvan, parrain Benoit Valnor, age de 45 ans',
            'decede Delmor Quarvan, marraine Clara Torma, age de 42 ans',
            'decede Delmor Quarvan, declarant Benoit Valnor, age de 50 ans',
        ):
            self.assertEqual(V.mentions(text), [], text)

    def test_subject_age_after_comma_or_difunto_is_kept(self):
        found = V.mentions('fallecio Delmor Quarvan, de edad de 70 anos')
        self.assertEqual([(m['name'], m['age']) for m in found], [('delmor quarvan', 70)])
        found = V.mentions('difunto Delmor Quarvan de 70 anos')
        self.assertEqual([(m['name'], m['age']) for m in found], [('delmor quarvan', 70)])
        found = V.mentions('el difunto, de edad de 70 anos')
        self.assertEqual([(m['name'], m['age']) for m in found], [('', 70)])
        found = V.mentions('de edad de 70 anos')
        self.assertEqual([(m['name'], m['age']) for m in found], [('', 70)])

    def test_the_name_starts_after_que_a_or_the_subject_word(self):
        for text, name in (('Le maire déclare que Delmor Quarvan, âgé de 70 ans', 'delmor quarvan'),
                           ('se dio sepultura a Delmor Quarvan, edad 70 años', 'delmor quarvan'),
                           ('Acte de décès de Delmor Quarvan, âgé de 70 ans', 'de delmor quarvan'),
                           ('Testigos Juan y Pedro. Delmor Quarvan, de 70 años', 'delmor quarvan'),
                           ('hijo del difunto Pedro Quarvan de 40 anos', 'hijo del difunto pedro quarvan')):
            with self.subTest(text=text):
                self.assertEqual([m['name'] for m in V.mentions(text)], [name])

    def test_mixed_subject_and_witness_ages_keep_only_the_subject(self):
        for text in (
            'fallecio Delmor Quarvan, de edad de 70 anos, testigo Tomas Brenta, edad 40 anos',
            'comparecio Tomas Brenta, testigo, edad 40 anos; fallecio Delmor Quarvan, de edad de 70 anos',
            'comparecio Tomas Brenta, testigo, edad 40 anos, fallecio Delmor Quarvan, de edad de 70 anos',
        ):
            found = V.mentions(text)
            self.assertEqual([(m['name'], m['age']) for m in found], [('delmor quarvan', 70)], text)
        found = V.mentions('comparecio Tomas Brenta, testigo, edad 40 anos; Delmor Quarvan, edad 70 anos')
        self.assertEqual([(m['name'], m['age']) for m in found], [('delmor quarvan', 70)])


class Anchor(unittest.TestCase):
    def test_no_anchor(self):
        self.assertIsNone(V.tail_after_anchor('comparecio el cura de la parroquia'))

    def test_anchor_at_the_start(self):
        self.assertEqual(V.tail_after_anchor('hijo de Harlo Quarvan 41 ans'), 0)

    def test_anchor_after_other_words(self):
        pos = V.tail_after_anchor('el dia cinco nacio, hijo de Harlo Quarvan')
        self.assertEqual(pos, len('el dia cinco nacio, '))

    def test_a_parent_clause_ends_at_a_semicolon_or_a_declarant(self):
        self.assertEqual(V.parent_clauses('nacio hijo de Harlo Quarvan 41 ans; declaro Harlo Quarvan, 80, vecino'),
                         ['hijo de Harlo Quarvan 41 ans'])
        self.assertEqual(V.parent_clauses('hijo de Harlo Quarvan 41 ans declaro Harlo Quarvan, 80'),
                         ['hijo de Harlo Quarvan 41 ans '])
        self.assertEqual(V.parent_clauses('declaro el padre Harlo Quarvan, 40, vecino'), ['padre Harlo Quarvan, 40, vecino'])
        self.assertEqual(V.parent_clauses('comparecio el cura'), [])
        self.assertEqual(V.parent_clauses('vecino;hijo de Harlo Quarvan 41 ans'), ['hijo de Harlo Quarvan 41 ans'])
        self.assertEqual(V.parent_clauses('fils de Pierre Valnor 30 ans, temoin Jean Torma 40 ans'),
                         ['fils de Pierre Valnor 30 ans, '])  # a French witness ends the parent's clause
        self.assertEqual([(m['name'], m['age']) for clause in V.parent_clauses(
            'hijo de Harlo Quarvan y de Maria Ruiz, su padre Harlo Quarvan, 37 años') for m in V.mentions(clause, False)],
            [('su padre harlo quarvan', 37)])  # in a birth act "su padre" is the parent, not a party
        self.assertEqual(V.parent_clauses('fils de Pierre Valnor 30 ans, parrain Jean Torma 40 ans'),
                         ['fils de Pierre Valnor 30 ans, '])


def who(first, surname):
    return {'primary_name': {'first_name': first, 'surname_list': [{'surname': surname}]}}


class Attribution(unittest.TestCase):
    def test_same_surname_spouse_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('rita quarvan', who('Harlo', 'Quarvan')))

    def test_a_homonym_brother_is_not_the_ancestor(self):
        pierre = who('Pierre Philippe', 'Valnor')
        self.assertFalse(V.name_points_at('antonin valnor', pierre))
        self.assertTrue(V.name_points_at('pierre philippe valnor', pierre))

    def test_a_surname_used_as_a_given_name_is_not_the_ancestor(self):
        louis = who('Louis', 'Martin')
        self.assertFalse(V.name_points_at('martin blot', louis))
        self.assertFalse(V.name_points_at('louis blot', louis))
        self.assertTrue(V.name_points_at('louis martin', louis))

    def test_a_homonym_official_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('michel zelnu', who('Pierre', 'Zelnu')))

    def test_a_different_given_name_is_not_the_ancestor(self):
        self.assertFalse(V.name_points_at('alexandre tornex', who('Henriette', 'Tornex')))

    def test_a_spelling_variant_of_the_given_name_counts(self):
        self.assertTrue(V.name_points_at('javiela verlaz', who('Xaviera', 'Verlaz')))
        self.assertTrue(V.name_points_at('zorvell quarvan', who('Zorvel', 'Quarvan')))

    def test_a_compound_surname_matches_whole_or_by_one_word(self):
        pedro = who('Pedro', 'Almarzo Velande')
        self.assertTrue(V.name_points_at('pedro almarzo velande', pedro))
        self.assertTrue(V.name_points_at('pedro almarzo', pedro))
        self.assertTrue(V.name_points_at('pedro velande', pedro))
        self.assertTrue(V.name_points_at('almarzo velande', pedro))
        self.assertFalse(V.name_points_at('antonin almarzo', pedro))
        self.assertFalse(V.name_points_at('pedro velande tormano', pedro))

    def test_the_surname_is_a_whole_word(self):
        self.assertFalse(V.name_points_at('pepe tormano', who('Rosa', 'Torma')))

    def test_the_surname_alone_contradicts_no_one(self):
        self.assertTrue(V.name_points_at('quarvan', who('Harlo', 'Quarvan')))

    def test_role_words_before_the_name_do_not_hide_the_given(self):
        self.assertTrue(V.name_points_at('hijo de harlo quarvan', who('Harlo', 'Quarvan')))
        self.assertTrue(V.name_points_at('fallecio delmor quarvan', who('Delmor', 'Quarvan')))


class Rows(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'dump.json')
        json.dump(dump(), open(self.path, 'w'))

    def cli(self, *extra):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                code = V.main(['--dump', self.path, '--root', 'ROOT', *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self):
        code, out, err = self.cli()
        assert code == 0, err
        lines = out.strip().split('\n')[1:]
        return {r.split('\t')[0]: r.split('\t') for r in lines}

    def test_a_death_age_closes_the_window(self):
        row = self.rows()['I10']
        self.assertEqual(row[2], '1835')
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[4], '1829-1840')
        self.assertEqual(row[6], 'ok')
        self.assertIn('Delmor Quarvan, 66,', row[7])
        self.assertIn('(Death 1901)', row[7])

    def test_a_childs_birth_ages_the_parent(self):
        row = self.rows()['I11']
        self.assertEqual(row[3], '1964-1965')
        self.assertEqual(row[6], 'ok')
        self.assertIn('(Birth de un hijo 1985)', row[7])

    def test_no_birth_date_is_sin_fecha(self):
        row = self.rows()['I12']
        self.assertEqual(row[2], '')
        self.assertEqual(row[3], '1793-1794')
        self.assertEqual(row[4], '1788-1799')
        self.assertEqual(row[6], 'sin fecha')

    def test_contradictory_mentions(self):
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770 vs 1743-1744')
        self.assertEqual(row[4], '')
        self.assertEqual(row[6], 'contradiccion')

    def test_two_names_contradicting_is_ambigua(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd20':
                e['description'] = 'Zorvell Quarvan, 30, tejedor'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770 vs 1743-1744')
        self.assertEqual(row[6], 'ambigua')

    def test_living_people_are_skipped(self):
        rows = self.rows()
        self.assertNotIn('I40', rows)
        self.assertNotIn('ROOT', rows)
        self.assertEqual(sorted(rows), ['I10', 'I11', 'I12', 'I20'])

    def test_the_living_childs_act_is_not_read(self):
        data = dump()
        for f in data['objects']['families']:
            if f['handle'] == 'fr':
                f['child_ref_list'] = [{'ref': 'hROOT'}]
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I11', self.rows())

    def test_json(self):
        code, out, err = self.cli('--json')
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertTrue(data['indicio'])
        self.assertEqual(len(data['rows']), 4)

    def test_no_mentions_exits_1(self):
        data = dump()
        for e in data['objects']['events']:
            e.pop('description', None)
        json.dump(data, open(self.path, 'w'))
        code, out, err = self.cli()
        self.assertEqual(code, 1)
        self.assertIn('# 0 ancestor(s)', err)

    def test_bad_root_exits_2(self):
        code, out, err = self.cli('--root', 'P999999')
        self.assertEqual(code, 2)
        self.assertIn('P999999 is not in the dump', err)

    def test_a_death_mention_must_name_the_deceased(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'declaro Harlo Brenta, 40, vecino; fallecio Delmor Quarvan, 66, tejedor'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I10']
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[5], '1')
        self.assertEqual(row[6], 'ok')

    def test_a_widow_with_the_same_surname_makes_no_contradiction(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'fallecio Delmor Quarvan, 66, tejedor; su viuda Rosa Quarvan, 70, tejedora'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I10']
        self.assertEqual(row[3], '1834-1835')
        self.assertEqual(row[5], '1')
        self.assertEqual(row[6], 'ok')

    def test_a_wrong_given_name_in_a_birth_act_is_not_read(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b22':
                e['description'] = 'hijo de Rosa Quarvan, 50 ans'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I20']
        self.assertEqual(row[3], '1769-1770')
        self.assertEqual(row[6], 'sin fecha')

    def test_a_parent_cannot_die_under_twelve(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd10':
                e['description'] = 'Delmor Quarvan, 5, tejedor'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I10', self.rows())

    def test_a_nameless_death_age_counts(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'd14':
                e['description'] = 'fallecio age de 66'
        json.dump(data, open(self.path, 'w'))
        rows = self.rows()
        self.assertEqual(rows['I14'][3], '1803-1804')

    def test_the_declarant_age_before_the_anchor_does_not_count(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'presente Harlo Quarvan, 80, vecino; hijo de Harlo Quarvan 41 ans'
        json.dump(data, open(self.path, 'w'))
        row = self.rows()['I12']
        self.assertEqual(row[3], '1793-1794')
        self.assertEqual(row[5], '1')

    def test_a_child_parent_age_is_dropped(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'hijo de Harlo Quarvan 5 ans'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I12', self.rows())

    def test_a_birth_act_without_the_kinship_phrase_is_not_read(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'b10':
                e['description'] = 'Harlo Quarvan 41 ans'
        json.dump(data, open(self.path, 'w'))
        self.assertNotIn('I12', self.rows())

    def describe(self, **texts):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] in texts:
                e['description'] = texts[e['handle']]
        return data

    def test_a_birth_act_read_from_its_anchor(self):
        json.dump(self.describe(b10='nacio hijo de Harlo Quarvan 41 ans'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I12'][3], '1793-1794')

    def test_a_named_explicit_parent_age_counts(self):
        json.dump(self.describe(b10='hijo de Harlo Quarvan age de 41 ans'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I12'][3], '1793-1794')

    def test_a_declarant_after_the_parent_clause_is_not_the_parent(self):
        for text in ('hijo de Harlo Quarvan 41 ans; declaro Harlo Quarvan, 80, vecino',
                     'hijo de Harlo Quarvan 41 ans declaro Harlo Quarvan, 80, vecino'):
            json.dump(self.describe(b10=text), open(self.path, 'w'))
            row = self.rows()['I12']
            self.assertEqual((row[3], row[5], row[6]), ('1793-1794', '1', 'sin fecha'))

    def test_the_widows_explicit_age_is_not_the_deceaseds(self):
        json.dump(self.describe(d10='fallecio Delmor Quarvan; su viuda Rosa Quarvan de edad 70 anos'), open(self.path, 'w'))
        self.assertNotIn('I10', self.rows())

    def test_a_witness_or_padrino_age_after_a_comma_is_not_the_deceaseds(self):
        for text in (
            'fallecio Delmor Quarvan, testigo Tomas Brenta, edad 40 anos',
            'fallecio Delmor Quarvan, testigo Tomas Brenta, labrador, edad 40 anos',
            'fallecio Delmor Quarvan, padrino Pedro Almarzo, edad 45 anos',
            'fallecio Delmor Quarvan, Tomas Brenta, edad 40 anos',
            'decede Delmor Quarvan, temoin Benoit Valnor, age de 40 ans',
        ):
            json.dump(self.describe(d10=text), open(self.path, 'w'))
            self.assertNotIn('I10', self.rows(), text)

    def test_the_deceaseds_own_age_still_narrows_the_window(self):
        for text in (
            'de edad de 70 anos',
            'fallecio Delmor Quarvan, de edad de 70 anos',
            'difunto Delmor Quarvan de 70 anos',
            'el difunto, de edad de 70 anos',
        ):
            json.dump(self.describe(d10=text), open(self.path, 'w'))
            row = self.rows()['I10']
            self.assertEqual((row[3], row[5]), ('1830-1831', '1'), text)

    def test_the_deceaseds_age_in_common_phrasings_gives_the_window(self):
        for text in DECEASED_AT_70:
            with self.subTest(text=text):
                json.dump(self.describe(d10=text), open(self.path, 'w'))
                self.assertEqual(self.rows().get('I10', [''] * 4)[3], '1830-1831')

    def test_an_age_of_someone_else_in_the_act_gives_no_window(self):
        for text in NOT_THE_DECEASEDS:
            with self.subTest(text=text):
                json.dump(self.describe(d10=text), open(self.path, 'w'))
                code, out, _ = self.cli()
                self.assertNotIn('I10\t', out)

    def test_a_death_act_with_both_subject_and_witness_ages_uses_only_the_subject(self):
        for text in (
            'fallecio Delmor Quarvan, de edad de 70 anos, testigo Tomas Brenta, edad 40 anos',
            'comparecio Tomas Brenta, testigo, edad 40 anos, fallecio Delmor Quarvan, de edad de 70 anos',
        ):
            json.dump(self.describe(d10=text), open(self.path, 'w'))
            row = self.rows()['I10']
            self.assertEqual((row[3], row[5]), ('1830-1831', '1'), text)

    def test_a_missing_name_is_not_a_second_name(self):
        json.dump(self.describe(d20='age de 30'), open(self.path, 'w'))
        self.assertEqual(self.rows()['I20'][6], 'contradiccion')

    def test_a_baptism_year_bounds_the_birth_from_above(self):
        for kind, year, estado in (('Baptism', 1800, 'sin fecha'), ('Baptism', 1794, 'ok'), ('Baptism', 1790, 'fuera'),
                                   ('Birth', 1800, 'fuera')):
            data = dump()
            data['objects']['events'].append(ev('x12', kind, year))
            for p in data['objects']['people']:
                if p['gramps_id'] == 'I12':
                    p['event_ref_list'].append({'ref': 'x12'})
            json.dump(data, open(self.path, 'w'))
            row = self.rows()['I12']
            self.assertEqual((row[2], row[3], row[6]), (str(year), '1793-1794', estado), kind + str(year))

    def test_a_wrapped_event_type_is_read_as_its_text(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] in ('d10', 'b10'):
                e['type'] = {'string': e['type']}
        json.dump(data, open(self.path, 'w'))
        rows = self.rows()
        self.assertIn('(Death 1901)', rows['I10'][7])
        self.assertIn('(Birth de un hijo 1835)', rows['I12'][7])

    def test_max_gen_zero_exits_2(self):
        code, out, err = self.cli('--max-gen', '0')
        self.assertEqual(code, 2)
        self.assertIn('--max-gen must be 1 or more', err)

    def test_a_missing_file_exits_2(self):
        code, out, err = contextlib.redirect_stderr(io.StringIO()), None, None
        with contextlib.redirect_stderr(io.StringIO()) as err:
            code = V.main(['--dump', os.path.join(self.dir, 'none.json'), '--root', 'ROOT'])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
