"""gwt-georef on invented places.
Harlo (no coordinates, two register rows), Quarvan (matches on the village name), Delmor (already has
coordinates), Brenta (no register row), Zorvel (matches on the parish name), an empty-name place, and one
dummy person so the dump loads."""
import contextlib, io, json, os, tempfile, unittest
import gwt_georef as G

REGISTER = '\n'.join([
    'pueblo,provincia,parroquia,lat,lon,calidad,koha,nota',
    'Harlo,Nerid,San Harlo,38.00001,-1.00001,exacta,koha:111,calle mayor',
    'Harlo,Ostrel,Nuestra Harlo,38.00002,-1.00002,aproximada,,centro del pueblo',
    'Quarvan,Vexa,Santa Quarvan,38.10001,-1.10001,exacta,,tejado',
    'Ostrel,Vexa,Zorvel,38.10002,-1.10002,aproximada,koha:999999,centro',
    'Brex,Vexa,Beox,not-a-number,-1.0,exacta,,',
    'Lorbex,Vexa,Lorbex,999.0,-1.0,exacta,,',
    'Xerla,Nerid,San Xerla,38.10003,-1.10003,exacta,koha:999998,',
    'Xerla,Nerid,Xerla,38.10003,-1.10003,aproximada,,centro',
])


def dump():
    places = [
        {'handle': 'pl-h', 'name': {'value': 'Harlo'}},
        {'handle': 'pl-q', 'name': {'value': 'Quarvan'}},
        {'handle': 'pl-d', 'name': {'value': 'Delmor'}, 'lat': '37.1', 'long': '-1.2'},
        {'handle': 'pl-b', 'name': {'value': 'Brenta'}},
        {'handle': 'pl-z', 'name': {'value': 'Zorvel'}},
        {'handle': 'pl-x', 'name': {'value': 'Xerla'}},
        {'handle': 'pl-e', 'name': {'value': ''}},
    ]
    return {'objects': {'people': [{'gramps_id': 'P000001', 'handle': 'hP'}], 'places': places}}


class ProvinceContext(unittest.TestCase):
    def test_explicit_ancestry_filters_namesakes_and_requires_the_same_province(self):
        p = {'handle': 'p', 'name': {'value': 'Província Ficticia'}, 'place_type': {'string': 'Province'},
             'lat': '40.1', 'long': '2.2'}
        v = {'handle': 'v', 'name': {'value': 'Villa Ficticia'}, 'placeref_list': [{'ref': 'i'}]}
        intermediate = {'handle': 'i', 'name': {'value': 'Concejo Ficticio'}, 'place_type': 'Municipality',
                        'placeref_list': [{'ref': 'p'}], 'lat': '40.1', 'long': '2.2'}
        actual = dict(pueblo='Villa Ficticia', provincia='Provincia Ficticia', parroquia='', lat=40, lon=2,
                      calidad='exacta', koha='local')
        foreign = dict(actual, provincia='Provincia Ficticia del Norte', lat=48, koha='foreign')
        unknown = dict(actual, provincia='', lat=51, koha='unknown')
        for bad in (foreign, unknown):
            with self.subTest(province=bad['provincia']):
                [out] = G.proposals([v, intermediate, p], [bad])
                self.assertEqual((out['estado'], out['lat'], out['lon']), ('ambiguo', '', ''))
        [out] = G.proposals([v, intermediate, p], [foreign, unknown, actual])
        self.assertEqual((out['estado'], out['lat'], out['fuente']), ('propuesta', '40.00000', 'local'))
        other = dict(p, handle='q', name={'value': 'Provincia Ficticia del Norte'})
        two = dict(v, placeref_list=[{'ref': 'i'}, {'ref': 'q'}])
        [out] = G.proposals([two, intermediate, p, other], [actual])
        self.assertEqual((out['estado'], out['lat']), ('ambiguo', ''))
        [out] = G.proposals([dict(v, placeref_list=[])], [actual])
        self.assertEqual(out['estado'], 'propuesta')


class Georef(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'd.json')
        json.dump(dump(), open(self.path, 'w'))
        self.reg = os.path.join(self.dir, 'r.csv')
        open(self.reg, 'w').write(REGISTER)

    def cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = G.main(['--dump', self.path, '--registro', self.reg, *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *extra):
        code, out, _ = self.cli(*extra)
        return code, [l.split('\t') for l in out.splitlines()[1:]]

    def test_proposals_come_out_ordered_and_only_from_the_register(self):
        code, rows = self.rows()
        self.assertEqual(code, 0)
        self.assertEqual([r[0] for r in rows], ['Brenta', 'Harlo', 'Quarvan', 'Xerla', 'Zorvel'])
        self.assertEqual(rows[2], ['Quarvan', 'pl-q', '38.10001', '-1.10001', 'exacta', 'Quarvan', 'propuesta'])
        self.assertEqual(rows[3], ['Xerla', 'pl-x', '38.10003', '-1.10003', 'aproximada', 'koha:999998', 'propuesta'])
        self.assertEqual(rows[4], ['Zorvel', 'pl-z', '38.10002', '-1.10002', 'aproximada', 'koha:999999', 'propuesta'])

    def test_a_place_with_coordinates_or_no_name_is_not_listed(self):
        got = [r[0] for r in self.rows()[1]]
        self.assertNotIn('Delmor', got)
        self.assertEqual(len(got), 5)

    def test_a_name_with_no_register_row_is_sin_pista(self):
        self.assertEqual(self.rows()[1][0], ['Brenta', 'pl-b', '', '', '', '', 'sin-pista'])

    def test_two_different_coordinates_make_an_ambiguo(self):
        row = self.rows()[1][1]
        self.assertEqual(row[0:3], ['Harlo', 'pl-h', ''])
        self.assertEqual(row[6], 'ambiguo')
        self.assertEqual(row[5], 'Harlo (Nerid);Harlo (Ostrel)')

    def test_register_rows_with_bad_coordinates_are_skipped(self):
        _, _, err = self.cli()
        self.assertIn('2 register row(s) skipped', err)

    def test_a_missing_register_is_an_empty_one(self):
        os.remove(self.reg)
        code, rows = self.rows()
        self.assertEqual(code, 0)
        self.assertEqual({r[6] for r in rows}, {'sin-pista'})

    def test_exit_1_when_nothing_needs_coordinates(self):
        d = {'objects': {'people': [{'gramps_id': 'P000001', 'handle': 'hP'}],
                         'places': [{'handle': 'pl-d', 'name': {'value': 'Delmor'}, 'lat': '37.1', 'long': '-1.2'}]}}
        json.dump(d, open(self.path, 'w'))
        self.assertEqual(self.cli()[0], 1)

    def test_bad_dump_is_refused(self):
        self.assertEqual(G.main(['--dump', os.path.join(self.dir, 'none.json'), '--registro', self.reg]), 2)

    def test_json_output(self):
        code, out, _ = self.cli('--json')
        doc = json.loads(out)
        self.assertTrue(doc['propuesta'])
        self.assertEqual(len(doc['rows']), 5)


if __name__ == '__main__':
    unittest.main()
