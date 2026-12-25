"""Tests for gwt-geocode. An invented tree, recorded-shape provider answers with invented places, a fake transport:
no request ever leaves this machine. Run: cd geocode && python3 -m pytest -q"""
import contextlib, http.client, io, json, os, ssl, sys, tempfile, unittest, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'fetch'))

import gwt_geocode as G  # noqa: E402

FIX = os.path.join(HERE, 'fixtures')
TREE = os.path.join(FIX, 'tree.json')
DUMP = os.path.join(FIX, 'geonames-excerpt.txt')
with open(os.path.join(FIX, 'responses.json'), encoding='utf-8') as _f:
    RESP = json.load(_f)


class FakeHttp:
    """Answers from responses.json by host and query; anything else is an empty answer. Records every call."""

    def __init__(self):
        self.calls = []

    def get_json(self, url, params=None):
        params = params or {}
        self.calls.append((url, dict(params)))
        if 'nominatim' in url:
            return RESP['nominatim'].get(params.get('q'), [])
        if 'api-adresse' in url:
            return RESP['ban'].get(params.get('q'), {'features': []})
        if url.endswith('/candidates'):
            return RESP['carto_candidates'].get(params.get('q'), [])
        if url.endswith('/find'):
            return RESP['carto_find'][params['id']]
        raise AssertionError('unexpected url ' + url)


def run(*extra, overrides=None):
    """(exit code, report rows by gramps_id, ops by place, fake http)."""
    http = FakeHttp()
    with tempfile.TemporaryDirectory() as d:
        out = os.path.join(d, 'changes.jsonl')
        argv = ['--snapshot', TREE, '--out', out, '--geonames', DUMP, '--no-cache'] + list(extra)
        if overrides is not None:
            ov = os.path.join(d, 'overrides.tsv')
            with open(ov, 'w', encoding='utf-8') as f:
                f.write(overrides)
            argv += ['--overrides', ov]
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = G.main(argv, http=http)
        ops = {}
        if os.path.exists(out):
            with open(out, encoding='utf-8') as f:
                for line in f:
                    op = json.loads(line)
                    ops[op['place']] = op
    lines = buf.getvalue().splitlines()
    rows = {}
    if lines:
        head = lines[0].split('\t')
        for line in lines[1:]:
            r = dict(zip(head, line.split('\t')))
            rows[r['gramps_id']] = r
    return code, rows, ops, http, err.getvalue()


OVERRIDE = 'gramps_id\tlat\tlong\tnote\nP9006\t40.005\t-3.005\tthe old cemetery, from a 1900 town plan\n'


class Spots(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.rows, cls.ops, cls.http, cls.err = run(overrides=OVERRIDE)

    def test_a_church_15_km_off_falls_back_to_the_town(self):
        r = self.rows['P9004']
        self.assertEqual(r['match'], 'town-centroid')
        self.assertEqual((r['lat'], r['long']), ('40.000000', '-3.000000'))
        self.assertIn('15.0 km from Villaejemplo, over the 5 km limit', r['note'])
        self.assertEqual(self.ops['P9004']['set'], {'lat': 40.0, 'long': -3.0})

    def test_a_parish_never_matches_a_modern_namesake(self):
        # «Parroquia de San Ejemplo Obrero» is 0.8 km away, but it is not «Iglesia de San Ejemplo»
        self.assertNotEqual(self.rows['P9004']['lat'], '40.007200')

    def test_the_note_names_the_nearest_answer_refused_for_its_name(self):
        # so the user can tell a namesake from nothing at all, and decide on an overrides row
        self.assertIn('nominatim: nearest by another name is «Parroquia de San Ejemplo Obrero», 0.8 km',
                      self.rows['P9004']['note'])

    def test_a_spot_near_its_town_gets_its_own_point(self):
        r = self.rows['P9005']
        self.assertEqual((r['match'], r['provider'], r['distance_km']), ('own-point', 'nominatim', '1.2'))
        self.assertEqual(self.ops['P9005']['set'], {'lat': 40.0108, 'long': -3.0})

    def test_an_override_wins(self):
        r = self.rows['P9006']
        self.assertEqual((r['match'], r['lat'], r['long']), ('override', '40.005000', '-3.005000'))
        self.assertEqual(self.ops['P9006']['set'], {'lat': 40.005, 'long': -3.005})
        self.assertIn('1900 town plan', r['note'])

    def test_a_street_has_the_tighter_limit(self):
        r = self.rows['P9011']
        self.assertEqual(r['match'], 'town-centroid')
        self.assertIn('over the 2 km limit', r['note'])

    def test_a_hamlet_nobody_has_takes_its_town(self):
        self.assertEqual((self.rows['P9007']['match'], self.rows['P9007']['lat']), ('town-centroid', '40.000000'))

    def test_a_spot_with_no_town_above_gets_no_point(self):
        # the dump has a Torre Lontana, but with no town there is nothing to check the 5 km against
        r = self.rows['P9014']
        self.assertEqual(r['match'], 'unresolved')
        self.assertIn('no town above it', r['note'])
        self.assertNotIn('P9014', self.ops)

    def test_a_town_of_the_same_name_is_not_the_spot(self):
        # «Santa Prueba» the hamlet is nearer, but a town is never the point of a chapel
        self.assertEqual(self.rows['P9005']['lat'], '40.010800')

    def test_a_spot_under_a_town_no_event_uses(self):
        r = self.rows['P9009']
        self.assertEqual((r['match'], r['lat']), ('own-point', '40.201000'))


class Containers(unittest.TestCase):
    def test_a_container_gets_no_point(self):
        code, rows, ops, http, _ = run()
        self.assertEqual(code, 0)
        # Otroejemplo was looked up, as the town its chapel is checked against, but no event uses it
        self.assertTrue(any(c[1].get('q') == 'Otroejemplo' for c in http.calls))
        self.assertNotIn('P9008', ops)
        self.assertNotIn('P9008', rows)
        self.assertNotIn('P9031', ops)

    def test_a_container_with_a_point_is_reported(self):
        _, rows, ops, _, _ = run()
        self.assertEqual(rows['P9002']['match'], 'container')
        self.assertNotIn('P9002', ops)

    def test_an_override_on_a_container_writes_nothing(self):
        _, rows, ops, _, _ = run(overrides='P9008\t40.3\t-3.3\n')
        self.assertNotIn('P9008', ops)
        # the chapel is now checked against the overridden town, 14 km from it, so it falls back to that point
        self.assertEqual((rows['P9009']['match'], rows['P9009']['lat']), ('town-centroid', '40.300000'))


class Settlements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.rows, cls.ops, cls.http, _ = run()

    def test_spain_through_cartociudad(self):
        r = self.rows['P9003']
        self.assertEqual((r['match'], r['provider'], r['lat']), ('settlement', 'cartociudad', '40.000000'))

    def test_a_town_and_its_municipality_are_one_place(self):
        # CartoCiudad gives the town's point and the municipality's centroid, 22 km apart, with one INE code:
        # that is not two namesakes, and the town's point wins
        self.assertEqual((self.rows['P9003']['match'], self.rows['P9003']['lat']), ('settlement', '40.000000'))

    def test_a_spanish_toponym(self):
        r = self.rows['P9015']
        self.assertEqual((r['match'], r['provider'], r['distance_km']), ('own-point', 'cartociudad', '0.2'))

    def test_an_unknown_country_says_how_to_name_it(self):
        r = self.rows['P9051']
        self.assertEqual(r['match'], 'unresolved')
        self.assertIn('--country Ruritania=CC', r['note'])

    def test_france_through_ban_by_exact_name(self):
        r = self.rows['P9022']
        self.assertEqual((r['provider'], r['lat'], r['long']), ('ban', '48.500000', '-1.500000'))

    def test_ban_is_asked_with_the_departement_and_keeps_its_commune(self):
        # a far namesake in another département is in the answer too; the département picks the commune
        self.assertIn({'q': 'Saint-Exemple-sur-Mer Département Exemple', 'type': 'municipality', 'limit': '5'},
                      [c[1] for c in self.http.calls])
        self.assertNotIn('places of that name', self.rows['P9022']['note'])

    def test_italy_through_the_geonames_dump(self):
        self.assertEqual((self.rows['P9032']['provider'], self.rows['P9032']['lat']), ('geonames-dump', '43.300000'))
        r = self.rows['P9033']
        self.assertEqual((r['match'], r['provider'], r['lat']), ('own-point', 'geonames-dump', '43.305000'))

    def test_a_country_an_event_uses_gets_its_centroid(self):
        self.assertEqual((self.rows['P9030']['match'], self.rows['P9030']['lat']), ('area', '42.833330'))

    def test_another_country_is_refused(self):
        r = self.rows['P9010']
        self.assertEqual(r['match'], 'unresolved')
        self.assertIn('another country (pt)', r['note'])
        self.assertNotIn('P9010', self.ops)

    def test_two_far_namesakes_and_nothing_to_choose_by(self):
        r = self.rows['P9034']
        self.assertEqual(r['match'], 'unresolved')
        self.assertIn('2 places of that name', r['note'])

    def test_ops_are_update_place_with_a_ruling(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, 'c.jsonl')
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                G.main(['--snapshot', TREE, '--out', out, '--no-cache', '--ruling', 'R-7'], http=FakeHttp())
            with open(out, encoding='utf-8') as f:
                op = json.loads(f.readline())
        self.assertEqual(set(op), {'op', 'key', 'ruling', 'place', 'set'})
        self.assertEqual((op['op'], op['ruling']), ('update_place', 'R-7'))
        self.assertEqual(op['key'], 'geocode-' + op['place'])


class Countries(unittest.TestCase):
    def test_a_country_code_given_by_hand(self):
        _, rows, _, http, _ = run('--country', 'Ruritania=RR')
        self.assertIn({'q': 'Pueblo Raro, Ruritania', 'countrycodes': 'rr', 'format': 'jsonv2', 'addressdetails': '1',
                       'namedetails': '1', 'limit': '10'}, [c[1] for c in http.calls])
        self.assertNotIn('--country', rows['P9051']['note'])

    def test_an_unknown_country_never_takes_a_namesake_abroad(self):
        # the dump has an Italian Pueblo Raro; with no code for Ruritania nothing may be searched worldwide
        _, rows, ops, http, _ = run('--providers', 'geonames-dump,nominatim')
        self.assertEqual(rows['P9051']['match'], 'unresolved')
        self.assertIn('--country Ruritania=CC', rows['P9051']['note'])
        self.assertNotIn('P9051', ops)
        self.assertFalse(any(c[1].get('q') == 'Pueblo Raro, Ruritania' for c in http.calls))


class ParishesAndFarms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.code, cls.rows, cls.ops, cls.http, _ = run('--country', 'Ruritania=rr')

    def test_a_parish_with_no_town_above_is_the_settlement(self):
        # English, Scandinavian and Galician trees file events at the parish, with only a county above
        r = self.rows['P9061']
        self.assertEqual((r['match'], r['lat']), ('settlement', '51.000000'))
        self.assertEqual(self.ops['P9061']['set'], {'lat': 51.0, 'long': -1.0})

    def test_a_farm_is_checked_against_its_parish(self):
        r = self.rows['P9062']
        self.assertEqual((r['match'], r['lat'], r['distance_km']), ('own-point', '51.008000', '0.9'))

    def test_a_parish_under_a_town_is_its_church(self):
        self.assertEqual(self.rows['P9063']['match'], 'town-centroid')


class KeepPoints(unittest.TestCase):
    def test_places_with_a_point_are_left_alone_by_default(self):
        for extra in ((), ('--only-missing',)):
            _, rows, ops, http, _ = run(*extra)
            self.assertEqual(rows['P9013']['match'], 'kept')
            self.assertNotIn('P9013', ops)
            self.assertNotIn('P9016', ops)
            self.assertFalse(any(c[1].get('q') == 'Villa Movida' for c in http.calls))

    def test_recheck_moves_a_point_and_says_from_where(self):
        _, rows, ops, _, _ = run('--recheck')
        self.assertEqual(ops['P9013']['set'], {'lat': 40.61, 'long': -3.61})
        self.assertIn("moves the tree's point 1.4 km, from 40.600000, -3.600000", rows['P9013']['note'])

    def test_explicit_min_move_reports_small_proposal_without_op(self):
        code, rows, ops, _, _ = run('--recheck', '--min-move', '2')
        self.assertEqual(code, 0)
        self.assertNotIn('P9013', ops)
        self.assertEqual(rows['P9013']['match'], 'below-min-move')
        self.assertEqual(rows['P9013']['lat'], '40.610000')
        self.assertIn('40.600000, -3.600000', rows['P9013']['note'])

    def test_explicit_min_move_labels_sub_floor_proposals_without_changing_ops(self):
        _, rows, ops, _, _ = run('--recheck', '--min-move', '2')
        self.assertEqual(rows['P9012']['match'], 'below-min-move')
        self.assertIn('no op', rows['P9012']['note'])
        self.assertNotIn('P9012', ops)
        g = G.Geocoder({'town': {'name': {'value': 'Quirell'}, 'gramps_id': 'X1',
                                 'lat': '40.60', 'long': '-3.60'}}, [{'place': 'town'}], [], recheck=True, min_move=2)
        g.memo['town'] = {'match': 'settlement', 'lat': 40.60, 'lon': -3.60}
        same, ops = g.run()
        self.assertEqual(same[0]['match'], 'settlement')
        self.assertFalse(ops)

    def test_explicit_override_can_still_move_point_under_threshold(self):
        _, rows, ops, _, _ = run('--recheck', '--min-move', '2', overrides='P9013\t40.601\t-3.601\n')
        self.assertEqual(ops['P9013']['set'], {'lat': 40.601, 'long': -3.601})
        self.assertEqual(rows['P9013']['match'], 'override')

    def test_min_move_validation(self):
        for km in ('-1', '0.01', 'inf', 'nan', 'invalid'):
            with self.subTest(km=km), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
                run('--recheck', '--min-move', km)
            self.assertEqual(err.exception.code, 2)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as err:
            run('--min-move', '2')
        self.assertEqual(err.exception.code, 2)

    def test_child_reference_uses_original_town_if_a_small_move_is_held(self):
        g = G.Geocoder({'town': {'lat': '40.60', 'long': '-3.60'}}, [], [], recheck=True, min_move=2)
        g.memo['town'] = {'match': 'settlement', 'lat': 40.61, 'lon': -3.61}
        self.assertEqual(g.reference('town'), (40.60, -3.60))
        g.memo['town']['match'] = 'override'
        self.assertEqual(g.reference('town'), (40.61, -3.61))

    def test_recheck_ignores_a_move_of_a_few_metres(self):
        _, rows, ops, _, _ = run('--recheck')
        self.assertEqual(rows['P9012']['match'], 'settlement')
        self.assertNotIn('P9012', ops)

    def test_recheck_never_puts_the_town_over_a_spot_of_the_tree(self):
        # the old convent is in no gazetteer: its hand-placed point must not become the town's
        _, rows, ops, _, _ = run('--recheck')
        self.assertEqual(rows['P9016']['match'], 'town-centroid')
        self.assertNotIn('P9016', ops)
        self.assertEqual((rows['P9016']['lat'], rows['P9016']['long']), ('40.004000', '-3.004000'))
        self.assertIn("keeps the tree's point", rows['P9016']['note'])

    def test_a_point_in_degrees_and_minutes_is_kept_as_it_is(self):
        # Gramps also stores 40°10'00"N; the tool cannot read it, so it must never overwrite it
        for extra in ((), ('--recheck',)):
            _, rows, ops, _, _ = run(*extra)
            self.assertEqual(rows['P9017']['match'], 'kept')
            self.assertIn('not in decimal degrees', rows['P9017']['note'])
            self.assertNotIn('P9017', ops)

    def test_a_container_with_a_point_in_degrees_is_reported(self):
        _, rows, _, _, _ = run()
        self.assertEqual(rows['P9019']['match'], 'container')

    def test_an_override_wins_over_a_kept_point(self):
        _, rows, ops, _, _ = run(overrides='P9013\t40.7\t-3.7\n')
        self.assertEqual(ops['P9013']['set'], {'lat': 40.7, 'long': -3.7})


class Names(unittest.TestCase):
    def test_same_ending(self):
        self.assertTrue(G.same_ending('Iglesia de San Ejemplo', 'San Ejemplo', 'es'))
        self.assertTrue(G.same_ending('Iglesia de San Ejemplo', 'Parroquia de San Ejemplo', 'es'))
        self.assertFalse(G.same_ending('Iglesia de San Ejemplo', 'Parroquia de San Ejemplo Obrero', 'es'))
        self.assertFalse(G.same_ending('Iglesia de San Ejemplo', 'San Ejemplo Obrero', 'es'))
        self.assertFalse(G.same_ending('San Ejemplo', 'Parroquia de San Ejemplo Obrero', 'es'))
        self.assertFalse(G.same_ending('San Ejemplo', 'Santa María', 'es'))
        self.assertTrue(G.same_ending('Parroquia de N.ª S.ª del Ejemplo', 'Nuestra Señora del Ejemplo', 'es'))
        self.assertFalse(G.same_ending('Iglesia de Villa Prueba', 'Villa Prueba', 'es', 'Villa Prueba'))
        self.assertTrue(G.same_ending('Iglesia de Villa Prueba', 'Villa Prueba', 'es', 'Otra Villa'))

    def test_same_name(self):
        self.assertTrue(G.same_name('Villanueva (Vilanova)', ['Vilanova']))
        self.assertTrue(G.same_name('Saint-Exemple', ['saint exemple']))
        self.assertFalse(G.same_name('Saint-Exemple', ['Saint-Exemple-sur-Mer']))


class Transport(unittest.TestCase):
    def test_nominatim_gets_one_request_a_second(self):
        now = [0.0]
        slept = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def sleep(s):
            slept.append(s)
            now[0] += s
        h = G.Http(None, clock=lambda: now[0], sleep=sleep, opener=lambda req, timeout: Resp(b'[]'))
        h.get_json(G.Nominatim.URL, {'q': 'a'})
        h.get_json(G.Nominatim.URL, {'q': 'b'})
        self.assertEqual(len(slept), 1)
        self.assertGreaterEqual(slept[0], 1.0)

    def test_the_cache_answers_a_repeat(self):
        seen = []

        class Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def opener(req, timeout):
            seen.append(req.get_header('User-agent'))
            return Resp(b'[{"x": 1}]')
        with tempfile.TemporaryDirectory() as d:
            h = G.Http(d, contact='someone@example.org', clock=lambda: 1e6, sleep=lambda s: None, opener=opener)
            self.assertEqual(h.get_json(G.Nominatim.URL, {'q': 'a'}), [{'x': 1}])
            self.assertEqual(h.get_json(G.Nominatim.URL, {'q': 'a'}), [{'x': 1}])
        self.assertEqual(len(seen), 1)
        self.assertIn('someone@example.org', seen[0])
        self.assertIn('github.com/GeiserX/gramps-web-toolkit', seen[0])


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def scripted(*answers):
    """An opener that raises or returns each answer in turn (the last one repeats), and counts its calls."""
    calls = []

    def opener(req, timeout):
        calls.append(req.full_url)
        a = answers[min(len(calls), len(answers)) - 1]
        if isinstance(a, BaseException):
            raise a
        return Resp(a)
    return opener, calls


def quiet_http(opener, cache=None):
    return G.Http(cache, clock=lambda: 1e6, sleep=lambda s: None, opener=opener)


class Failures(unittest.TestCase):
    def http_error(self, code):
        return urllib.error.HTTPError(G.Nominatim.URL, code, 'x', {}, None)

    def test_a_dropped_connection_is_retried(self):
        opener, calls = scripted(http.client.RemoteDisconnected('closed'), b'[{"x": 1}]')
        self.assertEqual(quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'}), [{'x': 1}])
        self.assertEqual(len(calls), 2)

    def test_a_reset_mid_body_is_retried(self):
        opener, calls = scripted(ConnectionResetError(54, 'reset'), http.client.IncompleteRead(b''), b'[]')
        self.assertEqual(quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'}), [])
        self.assertEqual(len(calls), 3)

    def test_a_block_stops_every_later_request_to_that_host(self):
        opener, calls = scripted(self.http_error(403))
        h = quiet_http(opener)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            for q in 'abc':
                with self.assertRaises(G.ProviderError) as cm:
                    h.get_json(G.Nominatim.URL, {'q': q})
        self.assertEqual(len(calls), 1)
        self.assertIn('--contact', str(cm.exception))
        self.assertEqual(err.getvalue().count('nominatim.openstreetmap.org'), 1)

    def test_a_host_that_keeps_failing_is_given_up(self):
        opener, calls = scripted(urllib.error.URLError('no route'))
        h = quiet_http(opener)
        with contextlib.redirect_stderr(io.StringIO()):
            for q in 'abcdefgh':
                with self.assertRaises(G.ProviderError):
                    h.get_json(G.Nominatim.URL, {'q': q})
        self.assertEqual(len(calls), 9)  # three questions of three tries each, then none

    def test_a_certificate_error_is_not_retried(self):
        for exc in (urllib.error.URLError(ssl.SSLCertVerificationError('self-signed certificate')),
                    ssl.SSLCertVerificationError('self-signed certificate')):
            opener, calls = scripted(exc)
            with self.assertRaises(G.ProviderError):
                quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'})
            self.assertEqual(len(calls), 1)

    def test_a_page_that_is_not_json_is_not_retried(self):
        opener, calls = scripted(b'<html>busy</html>')
        with self.assertRaises(G.ProviderError):
            quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'})
        self.assertEqual(len(calls), 1)

    def test_an_empty_answer_is_no_answer(self):
        # CartoCiudad's /find answers 204 with no body for an unknown id
        opener, calls = scripted(b'')
        self.assertIsNone(quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'}))
        self.assertEqual(len(calls), 1)

    def test_a_damaged_cache_file_is_asked_again(self):
        opener, calls = scripted(b'[1]')
        with tempfile.TemporaryDirectory() as d:
            h = quiet_http(opener, d)
            url = G.Nominatim.URL + '?q=a'
            with open(h._cache_path(url), 'w') as f:
                f.write('')
            self.assertEqual(h.get_json(G.Nominatim.URL, {'q': 'a'}), [1])
        self.assertEqual(len(calls), 1)

    def test_a_404_is_not_retried(self):
        opener, calls = scripted(self.http_error(404))
        with self.assertRaises(G.ProviderError):
            quiet_http(opener).get_json(G.Nominatim.URL, {'q': 'a'})
        self.assertEqual(len(calls), 1)

    def test_an_answer_between_failures_resets_the_count(self):
        # «three questions in a row»: fail, fail, answer, fail, fail leaves the host alive
        def opener(req, timeout):
            calls.append(req.full_url)
            if 'q=ok' in req.full_url:
                return Resp(b'[]')
            raise urllib.error.URLError('no route')
        calls = []
        h = quiet_http(opener)
        with contextlib.redirect_stderr(io.StringIO()):
            for q in ('a', 'b', 'ok', 'c', 'd'):
                try:
                    h.get_json(G.Nominatim.URL, {'q': q})
                except G.ProviderError:
                    pass
        self.assertEqual((len(calls), h.dead), (13, {}))

    def test_one_answer_is_enough_for_exit_0(self):
        opener, calls = scripted(b'[]', urllib.error.URLError('no route'))
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = G.main(['--snapshot', TREE, '--out', os.path.join(d, 'c.jsonl'), '--no-cache'],
                          http=quiet_http(opener))
        self.assertEqual(code, 0)

    def test_a_cached_answer_counts_as_an_answer(self):
        # a warm re-run where the provider is down for the one new question still answered from the cache
        opener, calls = scripted(b'[1]', urllib.error.URLError('no route'))
        with tempfile.TemporaryDirectory() as d:
            quiet_http(opener, d).get_json(G.Nominatim.URL, {'q': 'a'})
            h = quiet_http(opener, d)
            self.assertEqual(h.get_json(G.Nominatim.URL, {'q': 'a'}), [1])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(G.ProviderError):
                h.get_json(G.Nominatim.URL, {'q': 'b'})
        self.assertEqual((h.requests, h.ok), (3, 1))

    def test_the_unknown_country_note_names_the_provider_error(self):
        opener, calls = scripted(self.http_error(403))
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            G.main(['--snapshot', TREE, '--out', os.path.join(d, 'c.jsonl'), '--no-cache',
                    '--providers', 'nominatim'], http=quiet_http(opener))
        row = next(line for line in out.getvalue().splitlines() if line.startswith('P9051\t'))
        self.assertIn('--country Ruritania=CC', row)
        self.assertIn('nominatim: nominatim.openstreetmap.org answered 403', row)

    def test_no_provider_answering_exits_3(self):
        opener, calls = scripted(urllib.error.URLError('no route'))
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = G.main(['--snapshot', TREE, '--out', os.path.join(d, 'c.jsonl'), '--no-cache'],
                          http=quiet_http(opener))
        self.assertEqual(code, 3)
        self.assertIn('no provider answered', err.getvalue())

    def test_an_out_file_that_cannot_be_written_stops_before_any_request(self):
        http = FakeHttp()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            code = G.main(['--snapshot', TREE, '--out', os.path.join(d, 'nope', 'c.jsonl'), '--no-cache'], http=http)
        self.assertEqual((code, http.calls), (2, []))


class OddAnswers(unittest.TestCase):
    """A provider answering in a shape it never documented is a note on the place, never a crash of the run."""

    class OddHttp(FakeHttp):
        def get_json(self, url, params=None):
            self.calls.append((url, dict(params or {})))
            if 'nominatim' in url:
                return {'error': 'Unable to geocode'}
            if 'api-adresse' in url:
                return {'features': [{'properties': {'name': 'x', 'context': '98, Département Exemple, Région Exemple'},
                                      'geometry': None}]}
            return None  # CartoCiudad

    def test_every_provider(self):
        http = self.OddHttp()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            code = G.main(['--snapshot', TREE, '--out', os.path.join(d, 'c.jsonl'), '--no-cache',
                           '--country', 'España=es', '--geonames', DUMP], http=http)
        rows = {line.split('\t')[0]: line for line in out.getvalue().splitlines()}
        self.assertEqual(code, 0)
        self.assertIn('cartociudad: unexpected answer', rows['P9003'])
        self.assertIn('nominatim: unexpected answer', rows['P9003'])
        self.assertIn('ban: unexpected answer', rows['P9022'])


def in_memory(places, events, providers, **kw):
    """A Geocoder over a tree built in the test: places as (handle, gramps_id, name, type, parent, lat, long)."""
    P = {h: {'handle': h, 'gramps_id': g, 'name': {'value': n}, 'place_type': t,
             'placeref_list': [{'ref': par}] if par else [], 'lat': la, 'long': lo}
         for h, g, n, t, par, la, lo in places}
    return G.Geocoder(P, [{'handle': 'e%d' % i, 'place': h} for i, h in enumerate(events)], providers, **kw)


class Spot:
    """A provider that answers every spot question with the given candidates."""
    name = 'fake'

    def __init__(self, found):
        self.found = found

    def applies(self, ctx):
        return True

    def search(self, ctx):
        return self.found


class Choices(unittest.TestCase):
    def test_ban_reads_a_province_when_there_is_no_department(self):
        http = FakeHttp()
        g = in_memory([('c', 'X1', 'France', 'Country', None, '', ''),
                       ('p', 'X2', 'Provence Exemple', 'Province', 'c', '', ''),
                       ('v', 'X3', 'Villexemple', 'Town', 'p', '', '')], ['v'], [G.Ban(http)],
                      countries={'France': 'fr'})
        g.run()
        self.assertEqual(http.calls[0][1]['q'], 'Villexemple Provence Exemple')

    def test_ban_never_proposes_a_namesake_in_an_unverified_departement(self):
        def feature(context, lat=47):
            props = {'name': 'Villexemple', 'score': 0.99}
            if context is not None:
                props['context'] = context
            return {'properties': props, 'geometry': {'coordinates': [2, lat]}}

        class BanReply:
            def __init__(self, features):
                self.features = features

            def get_json(self, url, params):
                return {'features': self.features}

        places = [('c', 'X1', 'FR', 'Country', None, '', ''),
                  ('d', 'X2', 'Département Exemple', 'Department', 'c', '', ''),
                  ('v', 'X3', 'Villexemple', 'Town', 'd', '', '')]
        for context in ('97, Autre Département, Région Exemple',
                        '97, Département Exemple du Nord, Région Exemple',
                        '97, Autre Département, Département Exemple', None, 37):
            with self.subTest(context=context):
                g = in_memory(places, ['v'], [G.Ban(BanReply([feature(context)]))])
                rows, ops = g.run()
                self.assertEqual(rows[0]['match'], 'unresolved')
                self.assertEqual(ops, [])

        fallback = Spot([G.cand(48, 2, 'settlement', ['Villexemple'], 'fake', cc='fr')])
        g = in_memory(places, ['v'], [G.Ban(BanReply([feature(None)])), fallback])
        self.assertEqual(g.run()[0][0]['provider'], 'fake')

        features = [feature('97, Autre Département, Région Exemple'),
                    feature('98, departement exemple, Région Exemple', 48)]
        g = in_memory(places, ['v'], [G.Ban(BanReply(features))])
        self.assertEqual(g.run()[1][0]['set'], {'lat': 48.0, 'long': 2.0})

        by_code = dict(name='Villexemple', department='98')
        self.assertEqual([p['lat'] for p in G.Ban(BanReply(features)).search(by_code)], [48.0])
        no_department = dict(name='Villexemple', department=None)
        self.assertEqual([p['lat'] for p in G.Ban(BanReply(features)).search(no_department)], [47.0, 48.0])

    def test_ban_uses_a_historical_province_only_as_a_query_hint(self):
        class HistoricalReply(FakeHttp):
            def get_json(self, url, params=None):
                self.calls.append((url, dict(params or {})))
                return {'features': [{'properties': {'name': 'Villexemple', 'score': .9,
                                                     'context': '98, Département Moderne, Région Exemple'},
                                      'geometry': {'coordinates': [2, 48]}}]}

        http = HistoricalReply()
        places = [('c', 'X1', 'FR', 'Country', None, '', ''),
                  ('p', 'X2', 'Province Historique', 'Province', 'c', '', ''),
                  ('v', 'X3', 'Villexemple', 'Town', 'p', '', '')]
        _, ops = in_memory(places, ['v'], [G.Ban(http)]).run()
        self.assertEqual(http.calls[0][1]['q'], 'Villexemple Province Historique')
        self.assertEqual(ops[0]['set'], {'lat': 48.0, 'long': 2.0})

        http = HistoricalReply()
        places[1] = ('p', 'X2', 'Province Historique', 'Province', 'd', '', '')
        places.append(('d', 'X4', 'Département Attribué', 'Department', 'c', '', ''))
        rows, ops = in_memory(places, ['v'], [G.Ban(http)]).run()
        self.assertEqual(http.calls[0][1]['q'], 'Villexemple Département Attribué')
        self.assertEqual(rows[0]['match'], 'unresolved')
        self.assertEqual(ops, [])

    def test_the_note_names_the_nearest_of_several_refused_answers(self):
        near = G.cand(40.0045, -3.0, 'spot', ['Ermita Cercana'], 'fake')  # 0.5 km, listed first
        far = G.cand(40.027, -3.0, 'spot', ['Ermita Lejana'], 'fake')   # 3.0 km, listed last
        g = in_memory([('c', 'X1', 'ES', 'Country', None, '', ''),
                       ('v', 'X2', 'Villaejemplo', 'Town', 'c', '40.0', '-3.0'),
                       ('k', 'X3', 'Iglesia de San Foo', 'Church', 'v', '', '')], ['k'], [Spot([near, far])])
        rows, _ = g.run()
        note = next(r['note'] for r in rows if r['gramps_id'] == 'X3')
        self.assertIn('«Ermita Cercana», 0.5 km', note)


class BanDepartment(unittest.TestCase):
    """A commune the BAN puts in another département, or in none, is never the place's point."""

    @staticmethod
    def ask(contexts, *above, extra=()):
        """(lat of the point or None, the BAN question) for Villexemple under `above`, (type, name) from the nearest
        up. Answer i of the BAN has context i and latitude 41 + i, so each one is a far namesake of the others."""
        http = FakeHttp()
        feats = [{'properties': {'name': 'Villexemple', 'score': 0.9, 'context': c},
                  'geometry': {'coordinates': [2, 41 + i]}} for i, c in enumerate(contexts)]
        http.get_json = lambda url, params=None: http.calls.append(params) or {'features': feats}
        chain = [('Town', 'Villexemple'), *above, ('Country', 'FR')]
        places = [('h%d' % i, 'X%d' % i, n, t, 'h%d' % (i + 1) if i + 1 < len(chain) else None, '', '')
                  for i, (t, n) in enumerate(chain)]
        rows, ops = in_memory(places, ['h0'], [G.Ban(http), *extra]).run()
        return (ops[0]['set']['lat'] if ops else None), http.calls[0]['q']

    def lat(self, contexts, *above, **kw):
        return self.ask(contexts, *above, **kw)[0]

    VIENNE = '86, Vienne, Nouvelle-Aquitaine'
    HAUTE_VIENNE = '87, Haute-Vienne, Nouvelle-Aquitaine'

    def test_vienne_is_not_haute_vienne(self):
        for typ in ('Department', 'Province'):
            with self.subTest(type=typ):
                self.assertEqual(self.lat([self.HAUTE_VIENNE, self.VIENNE], (typ, 'Vienne')), 42)
                self.assertEqual(self.lat([self.HAUTE_VIENNE, self.VIENNE], (typ, 'Haute-Vienne')), 41)
                self.assertIsNone(self.lat([self.HAUTE_VIENNE], (typ, 'Vienne')))

    def test_no_context_and_the_region_prove_nothing(self):
        for name in ('Vienne', 'Département Exemple'):
            for context in (None, 86, '', '86', 'Vienne', '98, Autre, Vienne', '98, Autre, Département Exemple'):
                with self.subTest(name=name, context=context):
                    self.assertIsNone(self.lat([context], ('Department', name)))

    def test_incomplete_direct_context_is_refused_without_an_exception(self):
        for context in ('86', '98, ', ', Departement exemple', None):
            self.assertFalse(G.Ban.in_department('Département Exemple', context))

    def test_the_next_provider_is_asked_when_the_ban_confirms_nothing(self):
        other = Spot([G.cand(48, 2, 'settlement', ['Villexemple'], 'fake', cc='fr')])
        self.assertEqual(self.lat([self.HAUTE_VIENNE], ('Department', 'Vienne'), extra=[other]), 48)

    def test_documented_rename_but_not_a_split_historical_department(self):
        renamed = "22, Côtes-d'Armor, Bretagne"
        for typ in ('Department', 'Province'):
            self.assertEqual(self.lat([self.VIENNE, renamed], (typ, 'Côtes-du-Nord')), 42)
            self.assertIsNone(self.lat([self.VIENNE], (typ, 'Côtes-du-Nord')))
        self.assertIsNone(self.lat(['93, Seine-Saint-Denis, Île-de-France'], ('Department', 'Seine')))
        self.assertIsNone(self.lat(['2B, Haute-Corse, Corse'], ('Department', 'Corse (20)')))

    def test_provider_code_and_name_must_agree(self):
        for answer in ('86, Haute-Vienne, Nouvelle-Aquitaine', '87, Vienne, Nouvelle-Aquitaine',
                       '86, , Nouvelle-Aquitaine', '98, Vienne, Nouvelle-Aquitaine', '86, La Vienne'):
            for label in ('Vienne', '86', '86 - Vienne'):
                with self.subTest(answer=answer, label=label):
                    self.assertIsNone(self.lat([answer], ('Department', label)))
        self.assertIsNone(self.lat(['91, Département Exemple, Région Exemple'], ('Department', 'Département Exemple')))
        self.assertEqual(self.lat(['86, Vienne'], ('Department', '86')), 41)

    def test_ways_of_writing_a_department(self):
        here, away = '41, Loir-et-Cher, Centre-Val de Loire', '37, Indre-et-Loire, Centre-Val de Loire'
        for label in ('Loir-et-Cher (41)', '41 - Loir-et-Cher', 'LOIR ET CHER', '41', 'Loir-et-Cher (Centre)',
                      'Département du Loir-et-Cher'):
            for typ in ('Department', 'Province'):
                with self.subTest(label=label, type=typ):
                    self.assertEqual(self.lat([away, here], (typ, label)), 42)
        self.assertEqual(self.lat([away, "01, Ain, Auvergne-Rhône-Alpes"], ('Department', "L'Ain (1)")), 42)
        self.assertEqual(self.lat([away, '974, La Réunion'], ('Department', 'La Réunion')), 42)
        self.assertEqual(self.lat([away, '974, Réunion'], ('Department', 'La Réunion')), 42)

    def test_a_label_that_contradicts_itself_confirms_nothing(self):
        both = ['41, Loir-et-Cher, Centre-Val de Loire', '37, Indre-et-Loire, Centre-Val de Loire']
        for typ in ('Department', 'Province'):
            self.assertIsNone(self.lat(both[:1], (typ, 'Loir-et-Cher (37)')))
            self.assertIsNone(self.lat(both[1:], (typ, 'Loir-et-Cher (37)')))
            self.assertIsNone(self.lat(both[:1], (typ, 'Loir-et-Cher (99)')))
        self.assertIsNone(self.lat([self.VIENNE], ('Department', 'Vienne (Haute-Vienne)')))

    def test_a_department_the_table_does_not_know_must_match_whole(self):
        exact = '98, Departement exemple, Région Exemple'
        longer = '97, Département Exemple du Nord, Région Exemple'
        self.assertEqual(self.lat([longer, exact], ('Department', 'Département Exemple')), 42)
        self.assertIsNone(self.lat([longer], ('Department', 'Département Exemple')))
        # a number beside an unknown name is not enough: départements outside France once had today's numbers
        self.assertIsNone(self.lat(['91, Essonne, Île-de-France'], ('Department', 'Territoire Exemple (91)')))

    def test_outside_the_table_only_the_full_label_and_valid_context_match(self):
        answer = '98, Département Exemple, Région Exemple'
        self.assertEqual(self.lat([answer], ('Department', 'Departement Exemple')), 41)
        self.assertEqual(self.lat([answer], ('Department', '98')), 41)
        for context, label in [(answer, 'Ancien (Département Exemple)'),
                               ('junk, Département Exemple', 'Département Exemple'),
                               ('!98, Département Exemple', 'Département Exemple'), ('98, Vienne', '98'),
                               ('98, 98, Bretagne', '98'), ('98, 1-23, Bretagne', '98')]:
            with self.subTest(context=context, label=label):
                self.assertIsNone(self.lat([context], ('Department', label)))

    def test_a_province_with_two_department_codes_never_confirms_a_commune(self):
        for label in ('86/87', '86-87', '86 (87)', '2A/2B'):
            with self.subTest(label=label):
                self.assertIsNone(self.lat(["22, Côtes-d'Armor, Bretagne"], ('Province', label)))
                exact = '2A, Corse-du-Sud, Corse' if label == '2A/2B' else self.VIENNE
                self.assertIsNone(self.lat([exact], ('Province', label)))

    def test_an_old_province_is_only_a_hint(self):
        self.assertEqual(self.ask([self.VIENNE], ('Province', 'Province Exemple')), (41, 'Villexemple Province Exemple'))

    def test_historical_year_ranges_in_a_province_stay_query_hints(self):
        for era in ('1480-1790', '1480–1790'):
            with self.subTest(era=era):
                label = f'Anjou ({era})'
                self.assertEqual(self.ask(['49, Maine-et-Loire, Pays de la Loire'], ('Province', label)),
                                 (41, f'Villexemple {label}'))

    def test_which_name_above_decides(self):
        typed = ('Department', 'Vienne')
        self.assertEqual(self.ask([self.HAUTE_VIENNE, self.VIENNE], ('Province', 'Haute-Vienne'), typed),
                         (42, 'Villexemple Vienne'))
        self.assertEqual(self.ask([self.HAUTE_VIENNE, self.VIENNE], ('Province', 'Province Exemple'),
                                  ('Province', 'Vienne')), (42, 'Villexemple Vienne'))
        self.assertEqual(self.lat([self.HAUTE_VIENNE, self.VIENNE], ('Department', ' '), ('Province', 'Vienne')), 42)

    def test_every_department_of_today_has_its_own_number(self):
        today = [d.strip().split(' ', 1) for d in G.FR_DEPARTMENTS.split(',')]
        self.assertEqual((len(today), len({c for c, _ in today}), len({n for _, n in today})), (101, 101, 101))
        for code, name in today:
            self.assertEqual(G.department_codes('%s (%s)' % (name, code)), {code.lower()})


class BadInputs(unittest.TestCase):
    def test_not_a_snapshot(self):
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False) as f:
            f.write('[1, 2]')
        try:
            code, *_, err = run_with(f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(code, 2)

    def test_a_bad_override_row(self):
        code, *_ = run(overrides='P9006\tforty\t-3\n')
        self.assertEqual(code, 2)

    def test_an_overrides_file_saved_with_a_bom(self):
        # Excel and Notepad put a byte-order mark first; the first row must still win
        for text in ('\ufeff' + OVERRIDE, '\ufeffP9006\t40.005\t-3.005\r\n'):
            code, rows, ops, _, _ = run(overrides=text)
            self.assertEqual((code, rows['P9006']['match']), (0, 'override'))

    def test_an_event_whose_place_is_not_a_handle(self):
        with open(TREE, encoding='utf-8') as f:
            tree = json.load(f)
        tree['objects']['events'][0]['place'] = {'x': 1}
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(tree, f)
        try:
            code, err = run_with(f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual(code, 2)
        self.assertIn('place', err)

    def test_a_line_break_in_a_name_stays_in_its_row(self):
        with open(TREE, encoding='utf-8') as f:
            tree = json.load(f)
        next(p for p in tree['objects']['places'] if p['gramps_id'] == 'P9002')['name']['value'] = 'Provincia\nEjemplo'
        with tempfile.TemporaryDirectory() as d:
            snap = os.path.join(d, 't.json')
            with open(snap, 'w', encoding='utf-8') as f:
                json.dump(tree, f)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
                G.main(['--snapshot', snap, '--out', os.path.join(d, 'c.jsonl'), '--no-cache'], http=FakeHttp())
        lines = buf.getvalue().splitlines()
        self.assertEqual({len(line.split('\t')) for line in lines}, {len(G.COLUMNS)})

    def test_an_unknown_provider(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            G.main(['--snapshot', TREE, '--out', os.devnull, '--providers', 'nominatim,nope'], http=FakeHttp())


def run_with(snapshot):
    err = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
        code = G.main(['--snapshot', snapshot, '--out', os.devnull, '--no-cache'], http=FakeHttp())
    return code, err.getvalue()


if __name__ == '__main__':
    unittest.main()


def test_an_overrides_row_without_id_or_a_duplicate_is_refused(tmp_path):

    p = tmp_path / 'o.tsv'
    p.write_text('P0001\t37.9\t-1.1\t\n\t37.9\t-1.1\t\n')
    try:
        G.load_overrides(str(p))
    except G.BadInput as e:
        assert 'line 2' in str(e) and 'needs a gramps_id' in str(e)
    else:
        raise AssertionError('an empty gramps_id is refused')
    p.write_text('P0001\t37.9\t-1.1\t\nP0001\t38.0\t-1.2\t\n')
    try:
        G.load_overrides(str(p))
    except G.BadInput as e:
        assert 'line 2' in str(e) and 'already in the file' in str(e)
    else:
        raise AssertionError('a duplicate gramps_id is refused')
