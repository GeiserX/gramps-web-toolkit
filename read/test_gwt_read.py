"""Tests for gwt-read and the shared reader shape. Invented people and ids, a fake transport, a fake gate:
no request ever leaves this machine. Run: cd read && python3 -m unittest -v test_gwt_read"""
import contextlib, io, json, os, sys, tempfile, unittest, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ('rank', 'fscache', 'gate', 'novelty'):
    sys.path.insert(0, os.path.join(HERE, '..', sub))
sys.path.insert(0, HERE)

import gwt_read  # noqa: E402
import gwt_reader  # noqa: E402
import gwt_rank  # noqa: E402
import gwt_novelty  # noqa: E402
from gwt_gate import Paused  # noqa: E402

GX = 'http://gedcomx.org/'
TOKEN = 'tok-ZZ9-invented-session-0123456789abcdef'


def persona(pid, ark, given, surname, gender, facts=(), principal=False):
    return {'id': pid, 'principal': principal, 'gender': {'type': GX + gender},
            'identifiers': {GX + 'Persistent': ['https://www.familysearch.org/ark:/61903/1:1:' + ark]},
            'names': [{'nameForms': [{'fullText': '%s %s' % (given, surname),
                                      'parts': [{'type': GX + 'Given', 'value': given},
                                                {'type': GX + 'Surname', 'value': surname}]}]}],
            'facts': [{'type': GX + t, 'date': {'original': d, 'formal': '+' + d}, 'place': {'original': pl}}
                      for t, d, pl in facts]}


def entry(ark, child, father, mother):
    return {'id': ark, 'content': {'gedcomx': {
        'persons': [child, father, mother],
        'relationships': [{'type': GX + 'ParentChild', 'person1': {'resource': '#' + father['id']},
                           'person2': {'resource': '#' + child['id']}},
                          {'type': GX + 'ParentChild', 'person1': {'resource': '#' + mother['id']},
                           'person2': {'resource': '#' + child['id']}}]}}}


SEARCH = {'results': 2, 'entries': [
    entry('QZZ1-AAA',
          persona('p1', 'QZZ1-AAA', 'Ana', 'Zorvalo Quirell', 'Female', [('Christening', '1851', 'Villazul, Nortia')], True),
          persona('p2', 'QZZ1-AAB', 'Luis', 'Zorvalo', 'Male'),
          persona('p3', 'QZZ1-AAC', 'Rosa', 'Quirell', 'Female')),
    entry('QZZ2-BBB',
          persona('q1', 'QZZ2-BBB', 'Ana', 'Zorvalo Brin', 'Female', [('Christening', '1872', 'Montefrío, Sur')], True),
          persona('q2', 'QZZ2-BBC', 'Pedro', 'Zorvalo', 'Male'),
          persona('q3', 'QZZ2-BBD', 'Inés', 'Brin', 'Female')),
]}
RECORD = SEARCH['entries'][0]['content']['gedcomx']
COLLECTION_LIST = {'searchUtilsPOJO': {}, 'collectionList': [
    {'collectionId': '1111111', 'title': 'Zorvana County Marriages, 1711-1992', 'startYear': 1711,
     'endYear': 1992, 'placeIds': [33], 'recordType': 'VITAL', 'region': 'UNITED_STATES',
     'recordCount': 615},
    {'collectionId': '2222222', 'title': 'Nortia, Civil Records, 1700-1950',
     'startYear': 1700, 'endYear': 1950, 'placeIds': [27], 'recordType': 'VITAL', 'region': 'EUROPE',
     'recordCount': 480},
    {'collectionId': '9999999', 'title': 'Villazul Bautismos', 'recordType': 'VITAL', 'region': 'EUROPE'},
    {'collectionId': '7777777', 'title': 'Valdana Deaths, 1900-1950', 'startYear': 1900, 'endYear': 1950,
     'placeIds': [31], 'recordType': 'VITAL', 'region': 'UNITED_STATES', 'recordCount': 100}]}
CAPTCHA = (b'<html><head><title>Security check</title></head><body><div class="g-recaptcha"></div>'
           b'Please complete the captcha to continue</body></html>')
LOGIN = b'<html><body><form action="/auth/login"><input type="password" name="p">Sign in</form></body></html>'


class Resp:
    def __init__(self, status, body, ctype='application/json', url=None):
        self.status, self.body, self.headers, self.url = status, body, {'content-type': ctype}, url

    def geturl(self):
        return self.url

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeGate:
    def __init__(self, paused=False):
        self.waits, self.hits, self.deads, self.blocks, self.paused = [], [], [], [], paused

    def wait(self, lane):
        if self.paused:
            raise Paused(600, 'a hit 1 minute ago')
        self.waits.append(lane)

    def hit(self, lane, what):
        self.hits.append(what)

    def dead(self, lane, what):
        self.deads.append(what)

    def block(self, hours, why):
        self.blocks.append(hours)

    def denied(self, lane, what):
        raise AssertionError('a 403 is a hit here, never only a denial')


class FakeNet:
    """urlopen stand-in: answers from a queue, and checks the gate was asked before this call."""

    def __init__(self, gate, *answers):
        self.gate, self.answers, self.requests = gate, list(answers), []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        assert len(self.gate.waits) == len(self.requests), 'network call without a gate slot'
        status, body, *final = self.answers.pop(0)
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, 'x', {'content-type': 'text/html'}, io.BytesIO(body))
        return Resp(status, body, 'application/json' if body[:1] in (b'{', b'[') else 'text/html',
                    final[0] if final else req.full_url)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.out = os.path.join(self.dir, 'out')
        self.cache = os.path.join(self.dir, 'cache')
        self.gatedir = os.path.join(self.dir, 'gate')
        self.saved_env = dict(os.environ)
        os.environ['GWT_FS_TOKEN'] = TOKEN
        os.environ.pop('GWT_FS_TOKEN_FILE', None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)
        self.tmp.cleanup()

    def run_fs(self, args, net, gate):
        o, e = io.StringIO(), io.StringIO()
        argv = ['familysearch', '--cache-dir', self.cache, '--gate-dir', self.gatedir, '--lane', 't'] + args + \
            ['--out', self.out]
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = gwt_read.main(argv, urlopen=net, gate=gate)
        lines = dict(l.split('\t', 1) for l in o.getvalue().splitlines() if '\t' in l)
        return code, lines, o.getvalue() + e.getvalue()

    def search(self, net, gate, *extra):
        return self.run_fs(['search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1851', *extra], net, gate)

    def out_files(self):
        return sorted(os.listdir(self.out)) if os.path.isdir(self.out) else []


class Search(Base):
    def test_search_writes_envelope_and_candidates_gwt_rank_ranks(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(lines['source'], 'familysearch')
        env = json.load(open(lines['evidence']))
        self.assertEqual(env['url'], net.requests[0].full_url)
        self.assertEqual(env['json'], SEARCH)
        self.assertIn('captured_at', env)
        cands = json.load(open(lines['candidates']))['candidates']
        self.assertEqual([c['id'] for c in cands], ['QZZ1-AAA', 'QZZ2-BBB'])
        self.assertIn({'role': 'father', 'name': 'Luis Zorvalo'}, cands[0]['relatives'])
        self.assertTrue(lines['results'].startswith('2 total, 2 read'))
        # gwt-rank reads the candidates file as written, and puts the fitting baptism first
        rows = gwt_rank.load(lines['candidates'])
        ranked = gwt_rank.rank(rows, 'Ana', ['Zorvalo', 'Quirell'], gwt_rank.parse_facts('by=1851 bp=Villazul'))
        self.assertEqual((ranked[0]['id'], ranked[0]['tier']), ('QZZ1-AAA', 'strong'))
        # a christening is a named proxy for the birth, never a birth column: the far one is weak, not a conflict
        self.assertEqual(ranked[0]['scoring_proxy']['birth']['kind'], 'christening')
        self.assertEqual(ranked[1]['tier'], 'weak')
        self.assertIn('outside search window; review', ' '.join(ranked[1]['why']))

    def test_redirect_is_recorded_as_final_url_and_survives_the_cache(self):
        gate = FakeGate()
        moved = 'https://www.familysearch.org/service/search/hr/v3/personas?q.givenName=Ana'
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode(), moved))
        code, lines, _ = self.search(net, gate)
        self.assertEqual(code, 0)
        env = json.load(open(lines['evidence']))
        self.assertEqual((env['url'], env['final_url']), (net.requests[0].full_url, moved))
        code, lines, _ = self.search(net, gate)
        self.assertEqual(json.load(open(lines['evidence']))['final_url'], moved)
        self.assertEqual(len(net.requests), 1)

    def test_search_url_carries_the_query(self):
        url = gwt_read.search_url('Ana', ['Zorvalo', 'Quirell'], by=1851, years=2, place='Villazul',
                                  father='Luis Zorvalo', mother='Rosa Quirell', collection='9999999')
        self.assertTrue(url.startswith('https://www.familysearch.org/service/search/hr/v2/personas?'))
        for part in ('q.givenName=Ana', 'q.surname=Zorvalo%20Quirell', 'q.birthLikeDate.from=1849',
                     'q.birthLikeDate.to=1853', 'q.anyPlace=Villazul', 'q.fatherGivenName=Luis',
                     'q.fatherSurname=Zorvalo', 'q.motherGivenName=Rosa', 'f.collectionId=9999999', 'count=20'):
            self.assertIn(part, url)

    def test_second_identical_search_is_served_from_cache(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        self.assertEqual(self.search(net, gate)[0], 0)
        code, lines, _ = self.search(net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(len(net.requests), 1, 'the second search went to the network')
        self.assertEqual(len(gate.waits), 1, 'a cached answer still asked the gate')
        self.assertIn('(cache)', lines['results'])

    def test_gate_is_asked_before_every_network_call(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (200, json.dumps(RECORD).encode()))
        self.search(net, gate)
        self.run_fs(['record', '1:1:QZZ1-AAA'], net, gate)
        self.assertEqual((len(gate.waits), len(net.requests)), (2, 2))

    def test_paused_gate_makes_no_request(self):
        gate = FakeGate(paused=True)
        net = FakeNet(gate)
        code, _, text = self.search(net, gate)
        self.assertEqual(code, gwt_reader.EXIT_PAUSED)
        self.assertEqual(net.requests, [])
        self.assertIn('do other work', text)

    def test_no_results_exits_2(self):
        gate = FakeGate()
        code, lines, _ = self.search(FakeNet(gate, (200, b'{"results": 0, "entries": []}')), gate)
        self.assertEqual(code, 2)
        self.assertEqual(json.load(open(lines['candidates'])), {'candidates': []})


class Stops(Base):
    def assert_stop(self, status, body, code, gate_list):
        gate = FakeGate()
        net = FakeNet(gate, (status, body), (status, body))
        got, lines, text = self.search(net, gate)
        self.assertEqual(got, code, text)
        self.assertNotIn('candidates', lines)
        self.assertEqual(self.out_files(), [], 'a STOP wrote files')
        self.assertEqual(len(getattr(gate, gate_list)), 1, 'the gate did not hear about it')
        # never cached: the next run asks the site again instead of replaying the block
        self.search(net, gate)
        self.assertEqual(len(net.requests), 2, 'a STOP answer was served from the cache')
        return text

    def test_429_stops_and_pauses(self):
        self.assert_stop(429, b'slow down', gwt_reader.EXIT_WALL, 'hits')

    def test_403_stops_and_blocks_the_account_for_a_day(self):
        gate = FakeGate()
        code, _, text = self.search(FakeNet(gate, (403, b'forbidden')), gate)
        self.assertEqual((code, gate.blocks, len(gate.hits), self.out_files()), (gwt_reader.EXIT_WALL, [24], 1, []))
        self.assertIn('24 h', text)
        self.assert_stop(403, b'forbidden', gwt_reader.EXIT_WALL, 'hits')

    def test_200_captcha_page_is_a_stop(self):
        self.assert_stop(200, CAPTCHA, gwt_reader.EXIT_WALL, 'hits')

    def test_200_login_page_is_a_stop(self):
        self.assert_stop(200, LOGIN, gwt_reader.EXIT_DEAD, 'deads')

    def test_200_empty_frame_is_a_stop(self):
        self.assert_stop(200, b'<html><body><iframe src="/x"></iframe></body></html>', gwt_reader.EXIT_WALL, 'hits')

    def test_401_is_dead(self):
        self.assert_stop(401, b'{"error":"unauthorized"}', gwt_reader.EXIT_DEAD, 'deads')

    def test_unexpected_json_is_not_saved_or_cached(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, b'{"error": "odd"}'), (200, b'{"error": "odd"}'))
        self.assertEqual(self.search(net, gate)[0], 1)
        self.assertEqual(self.search(net, gate)[0], 1)
        self.assertEqual((len(net.requests), self.out_files(), gate.hits), (2, [], []))


class Token(Base):
    def test_token_is_sent_but_never_written_or_logged(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (429, b'no'), (200, json.dumps(RECORD).encode()))
        _, _, text1 = self.search(net, gate)
        _, _, text2 = self.run_fs(['search', '--given', 'Otra', '--surname', 'Persona'], net, gate)
        _, _, text3 = self.run_fs(['record', 'https://www.familysearch.org/ark:/61903/1:1:QZZ1-AAA'], net, gate)
        self.assertEqual(net.requests[0].get_header('Authorization'), 'Bearer ' + TOKEN)
        self.assertNotIn(TOKEN, text1 + text2 + text3)
        written = 0
        for d in (self.out, self.cache, self.gatedir):
            for root, _, files in os.walk(d):
                for name in files:
                    with open(os.path.join(root, name), 'rb') as f:
                        self.assertNotIn(TOKEN.encode(), f.read(), name)
                    written += 1
        self.assertGreaterEqual(written, 4, 'the scan read nothing, so it proves nothing')

    def test_no_token_no_request(self):
        os.environ.pop('GWT_FS_TOKEN')
        gate = FakeGate()
        net = FakeNet(gate)
        code, _, text = self.search(net, gate)
        self.assertEqual((code, net.requests, gate.waits), (64, [], []))
        self.assertIn('GWT_FS_TOKEN', text)

    def test_token_file(self):
        os.environ.pop('GWT_FS_TOKEN')
        path = os.path.join(self.dir, 'tok')
        with open(path, 'w') as f:
            f.write(TOKEN + '\n')
        os.environ['GWT_FS_TOKEN_FILE'] = path
        self.assertEqual(gwt_read.token_from_env(), TOKEN)


class Record(Base):
    def test_record_by_ark(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(RECORD).encode()))
        code, lines, _ = self.run_fs(['record', '1:1:QZZ1-AAA'], net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(net.requests[0].full_url, 'https://www.familysearch.org/ark:/61903/1:1:QZZ1-AAA')
        self.assertEqual(net.requests[0].get_header('Accept'), 'application/x-gedcomx-v1+json')
        cands = json.load(open(lines['candidates']))['candidates']
        self.assertEqual([(c['id'], c['name']) for c in cands], [('QZZ1-AAA', 'Ana Zorvalo Quirell')])

    def test_bad_ark_is_refused_without_a_request(self):
        gate = FakeGate()
        net = FakeNet(gate)
        self.assertEqual(self.run_fs(['record', '3:1:NOT-ARECORD'], net, gate)[0], 64)
        self.assertEqual(net.requests, [])
        self.assertEqual(gwt_read.ark_id('https://www.familysearch.org/ark:/61903/1:1:QZZ1-AAA?lang=es'), '1:1:QZZ1-AAA')


class Saved(Base):
    """gwt-read saved: FamilySearch JSON the user already saved, converted from local files only."""

    def convert(self, doc, *args):
        path = os.path.join(self.dir, 'saved.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(doc, fh)
        o, e = io.StringIO(), io.StringIO()
        argv = ['saved', *args, '--input', path, '--out', self.out]
        gate = FakeGate()
        net = FakeNet(gate)
        os.environ.pop('GWT_FS_TOKEN', None)      # no token: the saved path never needs one
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = gwt_read.main(argv, urlopen=net, gate=gate)
        self.assertFalse(gate.waits or net.requests)
        lines = dict(l.split('\t', 1) for l in o.getvalue().splitlines() if '\t' in l)
        return code, lines, o.getvalue() + e.getvalue()


class SavedSearch(Saved):
    def test_search_writes_envelope_and_candidates_gwt_rank_ranks(self):
        code, lines, _ = self.convert(SEARCH, 'search')
        self.assertEqual(code, 0)
        self.assertEqual(lines['source'], 'familysearch')
        env = json.load(open(lines['evidence']))
        self.assertTrue(env['offline'])
        self.assertEqual(env['json'], SEARCH)
        self.assertTrue(env['url'].startswith('urn:sha256:'))
        cands = json.load(open(lines['candidates']))['candidates']
        self.assertEqual([c['id'] for c in cands], ['QZZ1-AAA', 'QZZ2-BBB'])
        self.assertTrue(lines['results'].startswith('2 read'))

    def test_saved_is_its_own_path_outside_the_registry(self):
        self.assertNotIn('saved', gwt_read.sources())
        for opt in ('--cache-dir', '--gate-dir', '--lane', '--account', '--user-agent', '--refresh'):
            with self.subTest(opt=opt), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                gwt_read.main(['saved', opt, 'x', 'search', '--input', 'f.json', '--out', self.out])
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gwt_read.main(['saved', 'control'])

    def test_the_familysearch_source_keeps_its_own_commands(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gwt_read.main(['familysearch', 'collections', '--input', 'f.json', '--out', self.out])

    def test_only_saved_files_are_accepted(self):
        for argv in (['search'], ['record', '1:1:QZZ1-AAA'], ['collections']):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                gwt_read.main(['saved', *argv, '--out', self.out])

    def test_malformed_or_incomplete_search_is_not_zero(self):
        for doc in ({}, [], {'entries': []}, {'results': 3, 'entries': []}, {'entries': [{}]},
                    {'results': False, 'entries': []}, dict(SEARCH, results=0)):
            with self.subTest(doc=doc):
                self.assertEqual(self.convert(doc, 'search')[0], 1)
                self.assertEqual(self.out_files(), [])

    def test_two_principals_cannot_hide_an_empty_entry(self):
        people = [dict(p, principal=True) for p in RECORD['persons'][:2]]
        entries = [{'id': 'QZZ3-CCC', 'content': {'gedcomx': {'persons': people}}}, {}]
        self.assertEqual(self.convert({'entries': entries}, 'search')[0], 1)
        self.assertEqual(self.out_files(), [])

    def test_record_without_a_match_or_principal_is_an_error(self):
        code, _, _ = self.convert({'persons': [{'id': 'other'}]}, 'record', '1:1:QZZ1-AAA')
        self.assertEqual(code, 1)
        self.assertEqual(self.out_files(), [])

    def test_explicit_zero_in_a_saved_envelope(self):
        code, paths, _ = self.convert({'json': {'entries': [], 'results': 0}}, 'search')
        self.assertEqual(code, 2)
        self.assertEqual(json.load(open(paths['candidates'])), {'candidates': []})


class Transport(Base):
    def test_outages(self):
        for status in (0, 500, 502, 503, 504, 501, 505):
            with self.subTest(status=status):
                gate = FakeGate()
                net = FakeNet(gate, (status, b'down'))
                with contextlib.redirect_stderr(io.StringIO()):
                    code = gwt_read.main(['genae', '--cache-dir', self.cache, 'search', '--given', 'Ana',
                                          '--out', self.out], urlopen=net, gate=gate)
                self.assertEqual(code, 1 if status in (501, 505) else 8)
                self.assertEqual((len(net.requests), gate.hits, self.out_files()), (1, [], []))
        self.assertEqual(gwt_reader.classify_answer(0, {}, b'refused: local'), 'http')

    def test_rate_headers_and_restricted_answers(self):
        from unittest.mock import Mock
        for status, body in ((429, b''), (200, CAPTCHA), (403, b'')):
            with self.subTest(status=status):
                gate = Mock()
                cache = Mock()
                cache.fetch.side_effect = lambda m, u, h, d, f, **kw: f(m, u, h, d)
                headers = {'ReTrY-AfTeR': '2200', 'Date': 'Sat, 03 Jan 2026 00:00:00 GMT'}
                reader = gwt_reader.Reader(cache, gate, 't', lambda *args: (status, headers, body))
                with self.assertRaises(gwt_reader.Stop) as result:
                    reader.get('https://example.org', on_403=lambda _: 'restricted', page=lambda _: False)
                if status == 403:
                    self.assertIsInstance(result.exception, gwt_reader.Restricted)
                    gate.denied.assert_called_once()
                    gate.hit.assert_not_called()
                else:
                    self.assertEqual(result.exception.exit_code, 3)
                    self.assertEqual(gate.hit.call_args.kwargs, {} if status == 200 else
                                     {'retry_after': '2200', 'server_date': headers['Date']})


class Collections(Saved):
    def rows(self, lines):
        with open(lines['collections'], encoding='utf-8') as fh:
            return [l.split('\t') for l in fh.read().splitlines()]

    def test_collections_writes_the_tsv(self):
        code, lines, _ = self.convert(COLLECTION_LIST, 'collections')
        self.assertEqual(code, 0)
        self.assertEqual(lines['source'], 'familysearch')
        rows = self.rows(lines)
        self.assertEqual(rows[0], list(gwt_read.COLLECTIONS_COLUMNS))
        self.assertEqual(len(rows), 5)
        alabama = rows[1]
        self.assertEqual(alabama[0], '1111111')
        self.assertEqual(alabama[1], 'Zorvana County Marriages, 1711-1992')
        self.assertEqual(alabama[2], '1711-1992')
        self.assertEqual(alabama[5], '615')
        self.assertEqual(alabama[6], '33')
        self.assertEqual(rows[3][2], '', 'a collection without years leaves the years cell empty')
        self.assertTrue(lines['results'].startswith('4 of 4 collections'))

    def test_is_collection_list(self):
        self.assertTrue(gwt_read.is_collection_list(COLLECTION_LIST))
        self.assertFalse(gwt_read.is_collection_list({'collectionList': {}}))
        self.assertFalse(gwt_read.is_collection_list([]))

    def test_name_filter_matches_words_case_and_accents_aside(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='MARRIAGES')
        self.assertEqual([r['id'] for r in rows], ['1111111'])
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='bautismos')
        self.assertEqual([r['id'] for r in rows], ['9999999'])

    def test_name_filter_matches_whole_words_only(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='ana')
        self.assertEqual(rows, [], "'ana' is a word of no title: Zorvana and Valdana carry it only inside a word")
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='valdana deaths')
        self.assertEqual([r['id'] for r in rows], ['7777777'])

    def test_year_filter_keeps_the_edges_and_drops_collections_without_years(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1700)
        self.assertEqual([r['id'] for r in rows], ['2222222'], 'the start year itself is covered')
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1992)
        self.assertEqual([r['id'] for r in rows], ['1111111'], 'the end year itself is covered')
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1600)
        self.assertEqual(rows, [], 'a collection without years never matches a year filter')

    def test_year_filter_without_a_match_is_empty(self):
        code, lines, _ = self.convert(COLLECTION_LIST, 'collections', '--year', '1600')
        self.assertEqual(code, gwt_reader.EXIT_EMPTY)
        self.assertTrue(lines['results'].startswith('0 of 4 collections'))


class ParentsOnly(Saved):
    def test_parents_only_keeps_the_exact_father_and_marks_the_rest(self):
        code, lines, _ = self.convert(SEARCH, 'search', '--father', 'Luis Zorvalo', '--parents-only')
        self.assertEqual(code, 0)
        self.assertEqual(lines['parents-only'], '1 of 2 records kept')
        cands = json.load(open(lines['candidates']))['candidates']
        self.assertEqual(len(cands), 2, 'a record out of the filter is marked, never deleted')
        self.assertNotIn('parents_only', cands[0])
        self.assertEqual(cands[1]['parents_only'], 'out')
        persons = open(lines['persons'], encoding='utf-8').read()
        self.assertIn('Ana Zorvalo Quirell', persons)
        self.assertNotIn('Zorvalo Brin', persons)
        nov = [json.loads(l) for l in open(lines['novelty'], encoding='utf-8')]
        self.assertEqual([n['ark'] for n in nov], ['QZZ1-AAA'])

    def test_parents_only_without_a_parent_is_a_usage_error(self):
        code, _, text = self.convert(SEARCH, 'search', '--parents-only')
        self.assertEqual(code, gwt_read.EXIT_USAGE)
        self.assertIn('--parents-only needs --father or --mother', text)

    def test_parents_only_without_any_match_exits_empty(self):
        code, lines, _ = self.convert(SEARCH, 'search', '--father', 'Nobody Here', '--parents-only')
        self.assertEqual(code, gwt_reader.EXIT_EMPTY)
        self.assertEqual(lines['parents-only'], '0 of 2 records kept')
        cands = json.load(open(lines['candidates']))['candidates']
        self.assertEqual([c.get('parents_only') for c in cands], ['out', 'out'])

    def test_a_sexless_parent_satisfies_father_by_name(self):
        doc = {'results': 1, 'entries': [
            entry('QZZ3-CCC',
                  persona('r1', 'QZZ3-CCC', 'Ana', 'Zorvalo Quirell', 'Female',
                          [('Christening', '1851', 'Villazul, Nortia')], True),
                  persona('r2', 'QZZ3-CCD', 'Luis', 'Zorvalo', 'Unknown'),
                  persona('r3', 'QZZ3-CCE', 'Rosa', 'Quirell', 'Female'))]}
        code, lines, _ = self.convert(doc, 'search', '--father', 'Luis Zorvalo', '--parents-only')
        self.assertEqual(code, 0)
        self.assertEqual(lines['parents-only'], '1 of 1 records kept')

    def test_the_match_is_exact_after_normalization_not_a_substring(self):
        code, _, _ = self.convert(SEARCH, 'search', '--father', 'LUIS  ZORVALO ', '--parents-only')
        self.assertEqual(code, 0, 'case and extra spaces are the same name')
        code, lines, _ = self.convert(SEARCH, 'search', '--mother', 'Rosa Quir\xe9ll', '--parents-only')
        self.assertEqual(code, 0, 'accents are the same name')
        code, _, _ = self.convert(SEARCH, 'search', '--father', 'Luis Zorvalo Quirell', '--parents-only')
        self.assertEqual(code, gwt_reader.EXIT_EMPTY, 'a longer name is not the father')


def _c(ark, name, year=None, father='', mother='', place='', role='Principal', typed=None, both=()):
    c = {'id': ark, 'name': name, 'role': role, 'events': {}, 'relatives': []}
    if year or place:
        c['events']['birth'] = {'year': year, 'place': place}
    if father:
        c['relatives'].append({'role': 'father', 'name': father})
    if mother:
        c['relatives'].append({'role': 'mother', 'name': mother})
    for q in both:
        c['relatives'].append({'role': 'parent', 'name': q})
    if typed:
        c['place_orig'] = typed
    return c


class Persons(Saved):
    """One line per person, with the arks of every record that looks like the same one."""

    def test_records_of_one_person_are_grouped(self):
        rows = gwt_read.person_rows([
            _c('QZZ1-AAA', 'Ana Zorvalo', 1851, 'Luis Zorvalo', 'Rosa Quirell', 'Villazul'),
            _c('QZZ1-AAB', 'ANA ZORVALO', 1852, 'luis zorvalo', place='Montefr\u00edo', role='Child'),
            _c('QZZ1-AAC', 'Pedro Zorvalo', 1850, 'Luis Zorvalo')])
        self.assertEqual([r['name'] for r in rows], ['Ana Zorvalo', 'Pedro Zorvalo'])
        ana = rows[0]
        self.assertEqual((ana['records'], ana['years'], ana['arks']), (2, '1851-1852', 'QZZ1-AAA,QZZ1-AAB'))
        self.assertEqual((ana['father'], ana['mother']), ('luis zorvalo', 'rosa quirell'))
        self.assertEqual(ana['places'], 'Villazul / Montefr\u00edo')
        self.assertEqual(ana['roles'], 'Principal / Child')

    def test_parents_of_unknown_sex_are_kept_in_their_own_column(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, both=('Luis Zorvalo', 'Rosa Quirell')),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('ROSA QUIRELL', 'Luis Zorvalo'))])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['father'], rows[0]['mother']), ('', ''))
        self.assertEqual(rows[0]['parents'], 'luis zorvalo / rosa quirell')

    def test_a_parent_name_is_listed_once_and_a_new_one_is_added(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', both=('Luis Zorvalo',)),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', both=('Luis Zorvalo', 'Rosa Quirell'))])
        self.assertEqual(rows[0]['parents'], 'luis zorvalo / rosa quirell')

    def test_two_records_with_other_unsexed_parents_stay_apart(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, both=('Luis Zorvalo',)),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('Juan Brin',))])
        self.assertEqual(len(rows), 2)

    def test_conflicting_second_unsexed_or_mixed_parents_stay_apart(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, both=('Luis Zorvalo', 'Rosa Quirell')),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('Luis Zorvalo', 'Maria Brin'))])
        self.assertEqual(len(rows), 2)
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, 'Luis Zorvalo', 'Rosa Quirell'),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('Luis Zorvalo', 'Maria Brin'))])
        self.assertEqual(len(rows), 2)
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, 'Luis Zorvalo', 'Rosa Quirell'),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('Rosa Quirell', 'Luis Zorvalo'))])
        self.assertEqual(len(rows), 1)

    def test_place_only_birth_does_not_hide_christening_year(self):
        a = {'id': 'QZZ1-AAA', 'name': 'Ana Zorvalo', 'role': 'Principal', 'relatives': [],
             'events': {'birth': {'year': None, 'year_to': None, 'place': 'Villazul'},
                        'christening': {'year': 1851, 'year_to': 1851, 'place': ''}}}
        b = {'id': 'QZZ1-AAB', 'name': 'Ana Zorvalo', 'role': 'Principal', 'relatives': [],
             'events': {'christening': {'year': 1861, 'year_to': 1861, 'place': ''}}}
        rows = gwt_read.person_rows([a, b])
        self.assertEqual([(r['years'], r['year_kinds']) for r in rows], [('1851', 'christening'), ('1861', 'christening')])
        nov = gwt_read.novelty_rows([a])[0]
        self.assertEqual((nov['year'], nov['year_kind'], nov['place'], nov['place_kind']),
                         (1851, 'christening', 'Villazul', 'birth'))

    def test_a_record_with_no_parents_joins_a_person_with_unsexed_parents(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, both=('Luis Zorvalo',)),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851)])
        self.assertEqual((len(rows), rows[0]['parents']), (1, 'luis zorvalo'))
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851),
                                     _c('QZZ1-AAB', 'Ana Zorvalo', 1851, both=('Luis Zorvalo',))])
        self.assertEqual((len(rows), rows[0]['parents']), (1, 'luis zorvalo'))

    def test_a_named_father_and_a_parent_without_sex_are_both_kept(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, father='Luis Zorvalo', both=('Rosa Quirell',))])
        self.assertEqual((rows[0]['father'], rows[0]['parents']), ('luis zorvalo', 'rosa quirell'))

    def test_novelty_still_reads_the_file_with_the_new_column(self):
        sys.path.insert(0, os.path.join(HERE, '..', 'novelty'))
        import gwt_novelty
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, both=('Luis Zorvalo',))])
        path = gwt_read.write_persons(os.path.join(self.dir, 'x'), rows)
        got = gwt_novelty.read_persons(path)
        self.assertEqual((got[0]['name'], got[0]['parents']), ('Ana Zorvalo', 'luis zorvalo'))

    def test_other_parents_or_far_years_keep_two_people_apart(self):
        base = _c('QZZ1-AAA', 'Ana Zorvalo', 1851, 'Luis Zorvalo', 'Rosa Quirell')
        self.assertEqual(len(gwt_read.person_rows([base, _c('QZZ1-AAB', 'Ana Zorvalo', 1851, 'Juan Zorvalo')])), 2)
        self.assertEqual(len(gwt_read.person_rows([base, _c('QZZ1-AAB', 'Ana Zorvalo', 1851, '', 'Maria Brin')])), 2)
        self.assertEqual(len(gwt_read.person_rows([base, _c('QZZ1-AAB', 'Ana Zorvalo', 1856, 'Luis Zorvalo')])), 2)
        self.assertEqual(len(gwt_read.person_rows([base, _c('QZZ1-AAB', 'Ana Zorvalo', 1853, 'Luis Zorvalo')])), 1)
        self.assertEqual(len(gwt_read.person_rows([base, _c('QZZ1-AAB', 'Ana Zorvalo', 1854, 'Luis Zorvalo')])), 2)

    def test_a_record_without_year_or_parents_joins_the_person(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, 'Luis Zorvalo'), _c('QZZ1-AAB', 'Ana Zorvalo')])
        self.assertEqual((len(rows), rows[0]['records']), (1, 2))

    def test_a_record_that_fits_two_groups_joins_none(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1820), _c('QZZ1-AAB', 'Ana Zorvalo', 1860),
                                     _c('QZZ1-AAC', 'Ana Zorvalo')])
        self.assertEqual([r['arks'] for r in rows], ['QZZ1-AAA', 'QZZ1-AAB', 'QZZ1-AAC'])

    def test_a_record_that_fits_one_group_of_two_joins_it(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1820), _c('QZZ1-AAB', 'Ana Zorvalo', 1860),
                                     _c('QZZ1-AAC', 'Ana Zorvalo', 1861)])
        self.assertEqual([r['arks'] for r in rows], ['QZZ1-AAA', 'QZZ1-AAB,QZZ1-AAC'])

    def test_a_record_without_a_name_is_never_grouped(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', ''), _c('QZZ1-AAB', '')])
        self.assertEqual([r['arks'] for r in rows], ['QZZ1-AAA', 'QZZ1-AAB'])

    def test_the_same_ark_twice_counts_once_and_a_typed_place_list_is_read(self):
        rows = gwt_read.person_rows([_c('QZZ1-AAA', 'Ana Zorvalo', 1851, typed=['Sur', 'Norte']),
                                     _c('QZZ1-AAA', 'Ana Zorvalo', 1851, typed='Sur / Norte')])
        self.assertEqual((rows[0]['records'], rows[0]['places']), (1, 'Sur / Norte'))

    def test_a_search_writes_the_tsv_and_prints_two_lines(self):
        code, lines, _ = self.convert(SEARCH, 'search')
        self.assertEqual(code, 0)
        self.assertTrue(lines['persons'].endswith('.persons.tsv'))
        self.assertEqual(lines['people'], '2 in 2 records')
        with open(lines['persons'], encoding='utf-8') as f:
            got = [l.rstrip('\n').split('\t') for l in f]
        self.assertEqual(got[0], list(gwt_read.PERSON_COLUMNS))
        self.assertEqual([len(r) for r in got], [10, 10, 10])
        self.assertEqual(got[1][0], 'Ana Zorvalo Quirell')

    def test_tabs_and_line_breaks_in_a_value_cannot_split_a_line(self):
        path = gwt_read.write_persons(os.path.join(self.dir, 'p'), gwt_read.person_rows(
            [_c('QZZ1-AAA', 'Ana\tZorvalo\nX', 1851, place='Vil\tla')]))
        lines = open(path, encoding='utf-8').read().splitlines()
        self.assertEqual((len(lines), len(lines[1].split('\t'))), (2, 10))

class Novelty(Saved):
    """The search also writes a JSON Lines file in the fields gwt-novelty reads."""

    def rows(self, *extra):
        code, lines, _ = self.convert(SEARCH, 'search', *extra)
        self.assertEqual(code, 0)
        with open(lines['novelty'], encoding='ascii') as f:
            return [json.loads(l) for l in f], lines

    def test_one_row_per_candidate_with_the_novelty_fields(self):
        rows, lines = self.rows()
        self.assertTrue(lines['novelty'].endswith('.novelty.jsonl'))
        self.assertEqual([r['ark'] for r in rows], ['QZZ1-AAA', 'QZZ2-BBB'])
        first = rows[0]
        self.assertEqual((first['name'], first['father'], first['mother'], first['year']),
                         ('Ana Zorvalo Quirell', 'Luis Zorvalo', 'Rosa Quirell', 1851))
        self.assertIn('Villazul', first['place'])
        self.assertEqual(first['note'], 'role Principal')

    def test_near_marks_the_row_and_never_drops_one(self):
        rows, _ = self.rows('--near', 'VILLAZUL', '--near', 'otra')
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['note'], 'role Principal; near villazul')
        self.assertEqual(rows[1]['note'], 'role Principal; near none')

    def test_accents_and_case_do_not_hide_a_place(self):
        rows, _ = self.rows('--near', 'MONTEFRIO')
        self.assertEqual([r['note'].split('; ')[1] for r in rows], ['near none', 'near montefrio'])

    def test_near_matches_whole_words_only(self):
        for word in ('vill', 'azul', 'mon', 'efrio', 'su'):
            with self.subTest(word):
                rows, _ = self.rows('--near', word)
                self.assertTrue(all(r['note'].endswith('near none') for r in rows))
        rows, _ = self.rows('--near', 'villazul nortia')
        self.assertEqual(rows[0]['note'], 'role Principal; near villazul nortia')
        rows, _ = self.rows('--near', 'Nortia', '--near', 'sur')
        self.assertEqual([r['note'].split('; ')[1] for r in rows], ['near nortia', 'near sur'])

    def test_a_row_without_a_name_says_so_in_its_note(self):
        rows = gwt_read.novelty_rows([{'id': 'QZZ9-ZZZ', 'role': 'Principal', 'events': {}}])
        self.assertNotIn('name', rows[0])
        self.assertIn('NO NAME', rows[0]['note'])
        self.assertNotIn('NO NAME', gwt_read.novelty_rows([{'id': 'a', 'name': 'Ana Zorvalo'}])[0]['note'])

    def test_a_place_the_index_typed_is_one_string_with_and_without_near(self):
        cand = {'id': 'QZZ8-AAA', 'name': 'Ana Zorvalo', 'role': 'Principal', 'events': {},
                'place_orig': ['Montefr\u00edo, Nortia', 'Parroquia Sur']}
        plain = gwt_read.novelty_rows([cand])[0]
        self.assertEqual(plain['place'], 'Montefr\u00edo, Nortia / Parroquia Sur')
        marked = gwt_read.novelty_rows([cand], near=['MONTEFRIO', 'sur', 'luna'])[0]
        self.assertEqual(marked['place'], plain['place'])
        self.assertEqual(marked['note'], 'role Principal; near montefrio,sur')
        self.assertTrue(all(isinstance(r['place'], str) for r in gwt_read.novelty_rows([cand, dict(cand, place_orig='Solo Texto')])))
        both = dict(cand, events={'birth': {'year': 1851, 'place': 'Villazul'}})
        self.assertEqual(gwt_read.novelty_rows([both])[0]['place'], 'Villazul')
        self.assertIn('montefrio', gwt_read.novelty_rows([both], near=['montefrio'])[0]['note'])

    def test_named_substitute_events_feed_novelty_places_and_grouping(self):
        cand = {'id': 'QZZ7-CCC', 'name': 'Ana Zorvalo', 'role': 'Principal', 'relatives': [],
                'events': {'baptism': {'year': 1851, 'year_to': 1851, 'place': 'Villazul'},
                           'burial': {'year': 1901, 'year_to': 1901, 'place': 'Velio'}}}
        row = gwt_read.novelty_rows([cand])[0]
        self.assertEqual((row['year'], row['year_kind'], row['place'], row['place_kind'],
                          row['death_year'], row['death_year_kind']),
                         (1851, 'baptism', 'Villazul', 'baptism', 1901, 'burial'))
        self.assertEqual(gwt_read._typed_places(cand), ['Villazul', 'Velio'])
        self.assertEqual(gwt_read.person_rows([cand])[0]['years'], '1851')
        self.assertEqual(list(cand['events']), ['baptism', 'burial'])

    def test_novelty_keeps_the_person_row_substitute_order(self):
        cand = {'id': 'QZZ7-CCD', 'name': 'Ana Zorvalo', 'role': 'Principal', 'relatives': [],
                'events': {'christening': {'year': 1800, 'year_to': 1800, 'place': 'Villazul'},
                           'baptism': {'year': 1810, 'year_to': 1810, 'place': 'Otra'},
                           'burial': {'year': 1900, 'year_to': 1900, 'place': 'Velio'},
                           'cremation': {'year': 1901, 'year_to': 1901, 'place': 'Lejos'}}}
        row = gwt_read.novelty_rows([cand])[0]
        self.assertEqual((row['year'], row['year_kind'], row['place'], row['death_year'], row['death_year_kind']),
                         (1800, 'christening', 'Villazul', 1900, 'burial'))
        self.assertEqual(gwt_read.person_rows([cand])[0]['years'], '1800')

    def test_a_named_baptism_proxy_does_not_judge_as_a_birth_conflict(self):
        cand = {'id': 'QZZ7-CCE', 'name': 'Ana Fota', 'role': 'Principal',
                'relatives': [{'role': 'father', 'name': 'Luis Fota'},
                              {'role': 'mother', 'name': 'Rosa Tolle'}],
                'events': {'baptism': {'year': 1810, 'year_to': 1810, 'place': 'Villazul'}}}
        row = gwt_read.novelty_rows([cand])[0]
        people = [{'gramps_id': 'I1', 'handle': 'h1', 'name_given': 'Ana', 'name_surname': 'Fota',
                   'birth': {'date': '1800-01-01'}},
                  {'gramps_id': 'I2', 'handle': 'h2', 'name_given': 'Luis', 'name_surname': 'Fota'},
                  {'gramps_id': 'I3', 'handle': 'h3', 'name_given': 'Rosa', 'name_surname': 'Tolle'}]
        fams = [{'handle': 'f1', 'father_handle': 'h2', 'mother_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}]
        verdict = gwt_novelty.judge(gwt_novelty.Tree(people, fams), row)
        self.assertEqual((row['year'], row['year_kind']), (1810, 'baptism'))
        self.assertEqual(verdict['verdict'], 'present')
        self.assertIn('approximation, not a birth contradiction', verdict['why'])

    def test_a_blank_near_word_marks_nothing(self):
        rows, _ = self.rows('--near', ' ')
        self.assertEqual(rows[0]['note'], 'role Principal')

    def test_the_file_is_ascii(self):
        rows, lines = self.rows()
        raw = open(lines['novelty'], 'rb').read()
        raw.decode('ascii')
        self.assertEqual(gwt_read.novelty_rows([]), [])


class RecordPersons(Saved):
    def rows(self, lines):
        with open(lines['record-persons'], encoding='utf-8') as fh:
            return [l.split('\t') for l in fh.read().splitlines()]

    def test_mismatched_record_identifier_cannot_relabel_the_principal(self):
        code, _, _ = self.convert(RECORD, 'record', '1:1:QZZ9-ZZZ')
        self.assertEqual(code, 1)
        self.assertEqual(self.out_files(), [])

    def test_nonprincipal_ark_with_query_string_selects_that_persona(self):
        for url in ('https://www.familysearch.org/ark:/61903/1:1:QZZ2-BBB?lang=es',
                    'https://www.familysearch.org/ark:/61903/1:1:QZZ2-BBB'):
            doc = json.loads(json.dumps(RECORD))
            doc['persons'][1]['identifiers'] = {'http://gedcomx.org/Persistent': [url]}
            cands = gwt_read._saved_candidates(doc, '1:1:QZZ2-BBB')
            self.assertEqual(len(cands), 1)
            self.assertEqual((cands[0]['id'], cands[0]['name'], cands[0]['principal']),
                             ('QZZ2-BBB', 'Luis Zorvalo', False))

    def test_ark_in_query_string_only_is_rejected_as_mismatch(self):
        doc = json.loads(json.dumps(RECORD))
        doc['persons'][1]['identifiers'] = {
            'http://gedcomx.org/Persistent': ['https://example.org/?ref=1:1:QZZ2-BBB']}
        with self.assertRaises(ValueError):
            gwt_read._saved_candidates(doc, '1:1:QZZ2-BBB')

    def test_image_reference_is_reported_without_fetching(self):
        doc = dict(RECORD, sourceDescriptions=[{'about': 'https://example.org/ark:/61903/3:1:TEST-AAA'}])
        code, paths, _ = self.convert(doc, 'record', '1:1:QZZ1-AAA')
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(paths)[1][4:], ['3:1:TEST-AAA', 'unchecked'])

    def test_record_writes_one_row_per_person_of_the_record(self):
        code, lines, _ = self.convert(RECORD, 'record', '1:1:QZZ1-AAA')
        self.assertEqual(code, 0)
        rows = self.rows(lines)
        self.assertEqual(rows[0], ['role', 'name', 'birth', 'death', 'image_ark', 'image'])
        self.assertEqual([r[:3] for r in rows[1:]], [['Principal', 'Ana Zorvalo Quirell', '1851'],
                                                     ['father', 'Luis Zorvalo', ''],
                                                     ['mother', 'Rosa Quirell', '']])
        self.assertTrue(all(r[5] == 'unchecked' and r[4] == '' for r in rows[1:]))


class ReaderShape(unittest.TestCase):
    def test_classify_answer(self):
        c = gwt_reader.classify_answer
        self.assertEqual(c(200, {}, b'{"a": 1}'), 'ok')
        self.assertEqual(c(200, {}, b''), 'empty')
        self.assertEqual(c(200, {}, b'  \n'), 'empty')
        self.assertEqual(c(429, {}, b'{}'), 'wall')
        self.assertEqual(c(403, {}, b'{}'), 'blocked')
        self.assertEqual(c(500, {}, b'{}'), 'transient')
        self.assertEqual(c(418, {}, b'{}'), 'http')
        self.assertEqual(c(200, {}, b'<div id="_Incapsula_Resource"></div>'), 'wall')
        self.assertEqual(c(200, {}, b'{"x": 1}', expect=lambda d: 'entries' in d), 'unexpected')

    def test_write_search_scrubs_secrets(self):
        with tempfile.TemporaryDirectory() as d:
            env = gwt_reader.envelope('https://example.org/s?q=1', text='Authorization: Bearer abcdefghijklmnopqrstuvwxyz')
            base = gwt_reader.write_search(d, 'k', env, [])
            self.assertNotIn('abcdefghijklmnop', open(base + '.json').read())

    def test_manifest_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            png = os.path.join(d, 'image.png')
            with open(png, 'wb') as f:
                f.write(b'\x89PNG\r\n\x1a\n' + b'\x00' * 8 + (640).to_bytes(4, 'big') + (480).to_bytes(4, 'big'))
            row = gwt_reader.manifest_row(png, 'image', 'https://example.org/i.png', 'free', 'c1', 'i1', image=True)
            self.assertEqual((row['width'], row['height'], row['original']), (640, 480, 'yes'))
            m = os.path.join(d, 'manifest.tsv')
            gwt_reader.write_manifest(m, [row])
            self.assertEqual(gwt_reader.read_manifest(m)[0]['sha256'], row['sha256'])


if __name__ == '__main__':
    unittest.main()
