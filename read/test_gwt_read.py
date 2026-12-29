"""Tests for gwt-read and the shared reader shape. Invented people and ids, a fake transport, a fake gate:
no request ever leaves this machine. Run: cd read && python3 -m unittest -v test_gwt_read"""
import contextlib, io, json, os, re, signal, stat, sys, tempfile, threading, unittest, unittest.mock, urllib.error, urllib.request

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
    {'collectionId': '1743384', 'title': 'Alabama County Marriages, 1711-1992', 'startYear': 1711,
     'endYear': 1992, 'placeIds': [33], 'recordType': 'VITAL', 'region': 'UNITED_STATES',
     'recordCount': 6049753},
    {'collectionId': '5000626', 'title': 'Africa, French Colonial Civil Registration Records, 1700-1950',
     'startYear': 1700, 'endYear': 1950, 'placeIds': [1927089], 'recordType': 'VITAL', 'region': 'EUROPE',
     'recordCount': 2789809},
    {'collectionId': '9999999', 'title': 'Villazul Bautismos', 'recordType': 'VITAL', 'region': 'EUROPE'},
    {'collectionId': '7777777', 'title': 'Montana Deaths, 1900-1950', 'startYear': 1900, 'endYear': 1950,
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
        self.auth_expiries = []
        self.asked = []

    def wait(self, lane, account=None):
        if self.paused:
            raise Paused(600, 'a hit 1 minute ago')
        self.waits.append((lane, account))

    def hit(self, lane, what, retry_after=None, server_date=None):
        self.hits.append(what)
        self.asked.append((retry_after, server_date))

    def dead(self, lane, what):
        self.deads.append(what)

    def auth_expired(self, lane, account, session, what):
        self.auth_expiries.append((account, session, what))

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
        os.environ.pop('GWT_FS_TOKEN', None)
        self.tokfile = self.write_token(TOKEN)
        os.environ['GWT_FS_TOKEN_FILE'] = self.tokfile
        for k in [k for k in os.environ if k.startswith('GWT_FS_TOKEN_FILE_')]:
            os.environ.pop(k)

    def write_token(self, text, name='tok', mode=0o600):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='ascii') as f:
            f.write(text)
        os.chmod(path, mode)
        return path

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
        self.assertEqual(list(cands[0]['events']), ['christening'])
        self.assertTrue(lines['results'].startswith('2 total, 2 read'))
        # gwt-rank reads the candidates file as written; a christening is a named proxy, never a birth column
        rows = gwt_rank.load(lines['candidates'])
        ranked = gwt_rank.rank(rows, 'Ana', ['Zorvalo', 'Quirell'], gwt_rank.parse_facts('by=1851 bp=Villazul'))
        self.assertEqual((ranked[0]['id'], ranked[0]['tier']), ('QZZ1-AAA', 'strong'))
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

    def test_search_url_carries_the_marriage_year(self):
        url = gwt_read.search_url('Ana', ['Zorvalo'], my=1830, years=3)
        for part in ('q.marriageLikeDate.from=1827', 'q.marriageLikeDate.to=1833'):
            self.assertIn(part, url)
        self.assertNotIn('birthLikeDate', url)

    def test_search_with_marriage_year_reaches_the_request(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, _ = self.search(net, gate, '--my', '1830')
        self.assertEqual(code, 0)
        url = net.requests[0].full_url
        self.assertIn('q.marriageLikeDate.from=1828', url)
        self.assertIn('q.marriageLikeDate.to=1832', url)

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


class Collections(Base):
    def list(self, net, gate, *extra):
        return self.run_fs(['collections', *extra], net, gate)

    def rows(self, lines):
        with open(lines['collections'], encoding='utf-8') as fh:
            return [l.split('\t') for l in fh.read().splitlines()]

    def test_collections_writes_the_tsv(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()))
        code, lines, _ = self.list(net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(lines['source'], 'familysearch')
        rows = self.rows(lines)
        self.assertEqual(rows[0], list(gwt_read.COLLECTIONS_COLUMNS))
        self.assertEqual(len(rows), 5)
        alabama = rows[1]
        self.assertEqual(alabama[0], '1743384')
        self.assertEqual(alabama[1], 'Alabama County Marriages, 1711-1992')
        self.assertEqual(alabama[2], '1711-1992')
        self.assertEqual(alabama[5], '6049753')
        self.assertEqual(alabama[6], '33')
        self.assertEqual(rows[3][2], '', 'a collection without years leaves the years cell empty')
        self.assertTrue(lines['results'].startswith('4 of 4 collections'))

    def test_collections_url_is_the_observed_endpoint(self):
        self.assertEqual(gwt_read.collections_url(),
                         'https://www.familysearch.org/search/orchestration/collectionListData')

    def test_is_collection_list(self):
        self.assertTrue(gwt_read.is_collection_list(COLLECTION_LIST))
        self.assertFalse(gwt_read.is_collection_list({'collectionList': {}}))
        self.assertFalse(gwt_read.is_collection_list([]))

    def test_name_filter_matches_words_case_and_accents_aside(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='MARRIAGES')
        self.assertEqual([r['id'] for r in rows], ['1743384'])
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='bautismos')
        self.assertEqual([r['id'] for r in rows], ['9999999'])

    def test_name_filter_matches_whole_words_only(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='ana')
        self.assertEqual(rows, [], "'ana' is a word of no title: Alabama and Montana carry it only inside a word")
        rows = gwt_read.collection_rows(COLLECTION_LIST, name='montana deaths')
        self.assertEqual([r['id'] for r in rows], ['7777777'])

    def test_year_filter_keeps_the_edges_and_drops_collections_without_years(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1700)
        self.assertEqual([r['id'] for r in rows], ['5000626'], 'the start year itself is covered')
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1992)
        self.assertEqual([r['id'] for r in rows], ['1743384'], 'the end year itself is covered')
        rows = gwt_read.collection_rows(COLLECTION_LIST, year=1600)
        self.assertEqual(rows, [], 'a collection without years never matches a year filter')

    def test_year_filter_without_a_match_is_empty(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()))
        code, lines, _ = self.list(net, gate, '--year', '1600')
        self.assertEqual(code, gwt_reader.EXIT_EMPTY)
        self.assertTrue(lines['results'].startswith('0 of 4 collections'))

    def test_second_listing_is_served_from_cache(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()))
        self.assertEqual(self.list(net, gate)[0], 0)
        code, lines, _ = self.list(net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(len(net.requests), 1, 'the second listing went to the network')
        self.assertIn('(cache)', lines['results'])


class CollectionName(Base):
    def search_named(self, net, gate, *extra):
        return self.run_fs(['search', '--surname', 'Zorvalo', *extra], net, gate)

    def test_pick_exact_title_then_unique_words(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST)
        row, _ = gwt_read.pick_collection(rows, 'alabama county marriages, 1711-1992')
        self.assertEqual(row['id'], '1743384')
        row, _ = gwt_read.pick_collection(rows, 'bautismos')
        self.assertEqual(row['id'], '9999999')
        row, _ = gwt_read.pick_collection(rows, 'records')
        self.assertEqual(row['id'], '5000626', "'records' is a whole word of one title only")
        two = [{'id': '1', 'title': 'Villazul Bautismos', 'years': '', 'region': '', 'type': '',
                'records': 0, 'place_ids': []},
               {'id': '2', 'title': 'Villazul Matrimonios', 'years': '', 'region': '', 'type': '',
                'records': 0, 'place_ids': []}]
        row, matches = gwt_read.pick_collection(two, 'villazul')
        self.assertIsNone(row)
        self.assertEqual([m['id'] for m in matches], ['1', '2'])
        row, matches = gwt_read.pick_collection(rows, 'no such collection at all')
        self.assertIsNone(row)
        self.assertEqual(matches, [])

    def test_pick_collection_duplicate_exact_title_picks_none(self):
        two = [{'id': '1', 'title': 'Villazul Bautismos'}, {'id': '2', 'title': 'villazul  bautismos'}]
        row, matches = gwt_read.pick_collection(two, 'Villazul Bautismos')
        self.assertIsNone(row, 'two collections with the same title pick none, never the first')
        self.assertEqual([m['id'] for m in matches], ['1', '2'])

    def test_search_by_collection_name_carries_the_id(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()), (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search_named(net, gate, '--collection-name', 'Villazul')
        self.assertEqual(code, 0)
        self.assertTrue(lines['collection'].startswith('9999999\tVillazul Bautismos'))
        self.assertIn('f.collectionId=9999999', net.requests[1].full_url)
        self.assertNotIn('coverage', lines, 'a collection without years says nothing about coverage')

    def test_coverage_gap_is_printed_before_the_search(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()), (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search_named(net, gate, '--collection-name', 'Alabama', '--by', '1712')
        self.assertEqual(code, 0)
        self.assertEqual(lines['coverage'], '1743384 covers 1711-1992; not covered: 1710-1710')

    def test_coverage_full_overlap_stays_quiet(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST)
        alabama = [r for r in rows if r['id'] == '1743384'][0]
        self.assertEqual(gwt_read.coverage_gap(alabama, [1851], 2), [])
        self.assertEqual(gwt_read.coverage_gap(alabama, [1713], 2), [], 'an asked range starting at the edge is covered')
        self.assertEqual(gwt_read.coverage_gap(alabama, [1990], 2), [])
        self.assertEqual(gwt_read.coverage_gap(alabama, [], 2), [])

    def test_coverage_gap_is_clipped_to_the_asked_range(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST)
        alabama = [r for r in rows if r['id'] == '1743384'][0]
        self.assertEqual(gwt_read.coverage_gap(alabama, [2000], 2), ['1998-2002'],
                         'the asked range is all above the collection: the gap is the asked range, no more')
        self.assertEqual(gwt_read.coverage_gap(alabama, [1600], 2), ['1598-1602'],
                         'the asked range is all below the collection: the gap is the asked range, no more')

    def test_a_name_that_picks_nothing_makes_no_search(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()))
        code, _, text = self.search_named(net, gate, '--collection-name', 'no such collection at all')
        self.assertEqual(code, 64)
        self.assertEqual(len(net.requests), 1, 'a name that picks no collection still searched')
        self.assertIn('no title carries those words', text)

    def test_duplicate_exact_titles_pick_none_and_list_both(self):
        dup = {'collectionList': [
            {'collectionId': '1', 'title': 'Villazul Bautismos', 'startYear': 1800, 'endYear': 1900,
             'recordType': 'VITAL', 'region': 'EUROPE', 'recordCount': 10},
            {'collectionId': '2', 'title': 'villazul  bautismos', 'startYear': 1800, 'endYear': 1900,
             'recordType': 'VITAL', 'region': 'EUROPE', 'recordCount': 20}]}
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(dup).encode()))
        code, _, text = self.search_named(net, gate, '--collection-name', 'Villazul Bautismos')
        self.assertEqual(code, 64)
        self.assertEqual(len(net.requests), 1, 'an ambiguous name still searched')
        self.assertIn('1\tVillazul Bautismos', text)
        self.assertIn('2\tvillazul  bautismos', text)

    def test_collection_and_collection_name_exclude_each_other(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(COLLECTION_LIST).encode()), (200, json.dumps(SEARCH).encode()))
        code, _, text = self.search_named(net, gate, '--collection', '111', '--collection-name', 'Alabama')
        self.assertEqual(code, 64)
        self.assertEqual(len(net.requests), 0, 'the option check runs before any request')


EMPTY_SEARCH = {'results': 0, 'entries': []}


class CoverageConclusion(Base):
    """An empty answer says whether the collection covers the asked years: the exit code stays 2, and the
    conclusion line is what keeps a coverage gap from being recorded as 'no such record'."""

    def search_empty(self, gate, *extra, collections=False):
        answers = [(200, json.dumps(EMPTY_SEARCH).encode())]
        if collections:
            answers.insert(0, (200, json.dumps(COLLECTION_LIST).encode()))
        net = FakeNet(gate, *answers)
        return self.run_fs(['search', '--surname', 'Zorvalo', *extra], net, gate)

    def test_empty_inside_the_years_says_covered(self):
        code, lines, _ = self.search_empty(FakeGate(), '--collection-name', 'Alabama', '--by', '1851',
                                           collections=True)
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\tcovered')
        self.assertNotIn('coverage', lines, 'nothing to warn about: the collection holds those years')

    def test_empty_above_the_years_says_outside(self):
        code, lines, _ = self.search_empty(FakeGate(), '--collection-name', 'Alabama', '--by', '1600',
                                           collections=True)
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\toutside')
        self.assertEqual(lines['coverage'], '1743384 covers 1711-1992; not covered: 1598-1602')

    def test_empty_across_the_lower_edge_says_partial(self):
        code, lines, _ = self.search_empty(FakeGate(), '--collection-name', 'Alabama', '--by', '1712',
                                           '--dy', '1700', collections=True)
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\tpartial')
        self.assertEqual(lines['coverage'], '1743384 covers 1711-1992; not covered: 1698-1710')

    def test_empty_from_a_collection_without_years_says_unknown(self):
        code, lines, _ = self.search_empty(FakeGate(), '--collection-name', 'Villazul Bautismos',
                                           '--by', '1851', collections=True)
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\tunknown')
        self.assertNotIn('coverage', lines, 'a collection without years says nothing about coverage')

    def test_empty_from_a_collection_picked_by_id_says_unknown(self):
        gate = FakeGate()
        code, lines, _ = self.search_empty(gate, '--collection', '1743384', '--by', '1851')
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\tunknown',
                         'the catalogue is not read for an id, so the years are not known')
        self.assertEqual(len(gate.waits), 1, 'picking by id still makes one request, not two')

    def test_empty_without_a_year_says_not_asked(self):
        code, lines, _ = self.search_empty(FakeGate(), '--collection-name', 'Alabama', collections=True)
        self.assertEqual(code, 2)
        self.assertEqual(lines['conclusion'], 'empty\tnot-asked')

    def test_an_answer_with_results_says_nothing_new(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.run_fs(['search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1851'], net, gate)
        self.assertEqual(code, 0)
        self.assertNotIn('conclusion', lines, 'the shape of a search that found something does not change')

    def test_the_state_of_each_shape(self):
        rows = gwt_read.collection_rows(COLLECTION_LIST)
        alabama = [r for r in rows if r['id'] == '1743384'][0]
        self.assertEqual(gwt_read.coverage_state(alabama, [1851], 2), 'covered')
        self.assertEqual(gwt_read.coverage_state(alabama, [1600], 2), 'outside')
        self.assertEqual(gwt_read.coverage_state(alabama, [1712, 1700], 2), 'partial')
        self.assertEqual(gwt_read.coverage_state(None, [1851], 2), 'unknown')
        self.assertEqual(gwt_read.coverage_state({'years': ''}, [1851], 2), 'unknown')
        self.assertEqual(gwt_read.coverage_state(alabama, [], 2), 'not-asked')

    def test_a_lone_year_is_its_own_span(self):
        self.assertEqual(gwt_read.years_span('1850'), (1850, 1850))
        self.assertEqual(gwt_read.years_span('1700-1950'), (1700, 1950))
        lone = {'years': '1850'}
        self.assertEqual(gwt_read.coverage_gap(lone, [1850], 0), [], 'the year itself is covered')
        self.assertEqual(gwt_read.coverage_state(lone, [1850], 0), 'covered')
        self.assertEqual(gwt_read.coverage_gap(lone, [1850], 2), ['1848-1849', '1851-1852'],
                         'the window around a lone year is not covered by it')
        self.assertEqual(gwt_read.coverage_state(lone, [1850], 2), 'partial')
        self.assertEqual(gwt_read.coverage_state(lone, [1900], 2), 'outside')


class SessionAuth(Base):
    TOKEN2 = 'tok-ZZ9-invented-session-abcdef0123456789'

    def net_401_then(self, gate, rewrite, *after):
        """A transport whose first answer is a 401; `rewrite` (when given) rewrites the token file before
        the 401 reaches the reader, as a sign-in under the run would. Later answers come from `after`."""
        calls = []

        def net(req, timeout=None):
            calls.append(req)
            assert len(gate.waits) == len(calls), 'network call without a gate slot'
            if len(calls) == 1:
                if rewrite is not None:
                    self.write_token(rewrite)
                raise urllib.error.HTTPError(req.full_url, 401, 'x', {'content-type': 'text/html'},
                                             io.BytesIO(b'{"error":"unauthorized"}'))
            status, body = after[len(calls) - 2]
            if status >= 400:
                raise urllib.error.HTTPError(req.full_url, status, 'x', {'content-type': 'text/html'},
                                             io.BytesIO(body))
            return Resp(status, body, 'application/json')
        net.calls = calls
        return net

    def test_401_retries_once_with_a_renewed_token(self):
        gate = FakeGate()
        net = self.net_401_then(gate, self.TOKEN2, (200, json.dumps(SEARCH).encode()))
        code, lines, text = self.search(net, gate)
        self.assertEqual(code, 0, text)
        self.assertEqual(len(net.calls), 2, 'exactly one retry with the new token')
        self.assertEqual(net.calls[0].get_header('Authorization'), 'Bearer ' + TOKEN)
        self.assertEqual(net.calls[1].get_header('Authorization'), 'Bearer ' + self.TOKEN2)
        self.assertEqual(gate.auth_expiries, [], 'a renewed session is no expiry')
        self.assertNotIn(TOKEN, text)
        self.assertNotIn(self.TOKEN2, text, 'the new token never reaches the output or the log')

    def test_401_without_a_renewal_parks_only_this_account(self):
        gate = FakeGate()
        net = self.net_401_then(gate, None)
        code, _, text = self.search(net, gate)
        self.assertEqual(code, gwt_reader.EXIT_DEAD, text)
        self.assertEqual(len(net.calls), 1, 'no renewal, no retry')
        self.assertEqual(len(gate.auth_expiries), 1)
        account, session, _ = gate.auth_expiries[0]
        self.assertEqual(account, 'default')
        self.assertEqual(session, self.tokfile)
        self.assertEqual(gate.deads, [], 'a named account parks its own lanes, never a global dead')

    def test_second_401_is_dead_without_looping(self):
        gate = FakeGate()
        net = self.net_401_then(gate, self.TOKEN2, (401, b'{"error":"unauthorized"}'))
        code, _, text = self.search(net, gate)
        self.assertEqual(code, gwt_reader.EXIT_DEAD, text)
        self.assertEqual(len(net.calls), 2, 'a second 401 retried nothing: one retry per run, never a loop')
        self.assertEqual(len(gate.auth_expiries), 1)

    def test_one_retry_per_run_even_across_pages(self):
        gate = FakeGate()
        one = dict(SEARCH, entries=SEARCH['entries'][:1])
        net = self.net_401_then(gate, self.TOKEN2, (200, json.dumps(one).encode()),
                                (401, b'{"error":"unauthorized"}'), (401, b'{"error":"unauthorized"}'))
        code, _, text = self.search(net, gate, '--pages', '2', '--count', '1')
        self.assertEqual(code, gwt_reader.EXIT_DEAD, text)
        self.assertEqual(len(net.calls), 3, 'page 1 retries once; the same renewal retries nothing on page 2')
        self.assertEqual(net.calls[0].get_header('Authorization'), 'Bearer ' + TOKEN)
        self.assertEqual(net.calls[1].get_header('Authorization'), 'Bearer ' + self.TOKEN2)
        self.assertEqual(net.calls[2].get_header('Authorization'), 'Bearer ' + self.TOKEN2)

    def test_an_invalid_renewal_is_no_renewal(self):
        gate = FakeGate()
        net = self.net_401_then(gate, 'two tokens\nin one file')
        code, _, text = self.search(net, gate)
        self.assertEqual(code, gwt_reader.EXIT_DEAD, text)
        self.assertEqual(len(net.calls), 1, 'a token file that fails the strict re-read gives no retry')
        self.assertEqual(len(gate.auth_expiries), 1)


class ParentsOnly(Base):
    def test_parents_only_keeps_the_exact_father_and_marks_the_rest(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate, '--father', 'Luis Zorvalo', '--parents-only')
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
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, text = self.search(net, gate, '--parents-only')
        self.assertEqual(code, gwt_read.EXIT_USAGE)
        self.assertIn('--parents-only needs --father or --mother', text)
        self.assertEqual(net.requests, [], 'a usage error still asked the index')

    def test_parents_only_without_any_match_exits_empty(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate, '--father', 'Nobody Here', '--parents-only')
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
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(doc).encode()))
        code, lines, _ = self.search(net, gate, '--father', 'Luis Zorvalo', '--parents-only')
        self.assertEqual(code, 0)
        self.assertEqual(lines['parents-only'], '1 of 1 records kept')

    def test_the_match_is_exact_after_normalization_not_a_substring(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, _ = self.search(net, gate, '--father', 'LUIS  ZORVALO ', '--parents-only')
        self.assertEqual(code, 0, 'case and extra spaces are the same name')
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate, '--mother', 'Rosa Quir\xe9ll', '--parents-only')
        self.assertEqual(code, 0, 'accents are the same name')
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, _ = self.search(net, gate, '--father', 'Luis Zorvalo Quirell', '--parents-only')
        self.assertEqual(code, gwt_reader.EXIT_EMPTY, 'a longer name is not the father')

    def test_the_replay_filters_without_a_request(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        self.assertEqual(self.search(net, gate, '--father', 'Luis Zorvalo')[0], 0)
        code, lines, _ = self.search(net, gate, '--father', 'Luis Zorvalo', '--parents-only')
        self.assertEqual(code, 0)
        self.assertEqual(len(net.requests), 1, 'the --parents-only search asked the index again')
        self.assertEqual(lines['parents-only'], '1 of 2 records kept')
        persons = open(lines['persons'], encoding='utf-8').read()
        self.assertNotIn('Zorvalo Brin', persons)

    def test_all_pages_are_filtered_in_the_merged_files(self):
        page1 = {'results': 2, 'entries': [SEARCH['entries'][0]]}
        page2 = {'results': 2, 'entries': [SEARCH['entries'][1]]}
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(page1).encode()), (200, json.dumps(page2).encode()))
        code, lines, _ = self.search(net, gate, '--father', 'Luis Zorvalo', '--parents-only',
                                     '--count', '1', '--pages', '2')
        self.assertEqual(code, 0)
        cands = json.load(open(lines['candidates_all']))['candidates']
        self.assertEqual(len(cands), 2)
        self.assertEqual([c.get('parents_only') for c in cands], [None, 'out'])
        persons = open(lines['persons'], encoding='utf-8').read()
        self.assertIn('Ana Zorvalo Quirell', persons)
        self.assertNotIn('Zorvalo Brin', persons)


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

    def stop_with_headers(self, status, headers):
        gate = FakeGate()

        class HeaderNet(FakeNet):
            def __call__(self, req, timeout=None):
                self.requests.append(req)
                assert len(self.gate.waits) == len(self.requests), 'network call without a gate slot'
                st, body = self.answers.pop(0)
                raise urllib.error.HTTPError(req.full_url, st, 'x', headers, io.BytesIO(body))

        net = HeaderNet(gate, (status, b'slow down'))
        code, _, text = self.search(net, gate)
        return code, gate

    def test_a_429_passes_its_retry_after_and_date_to_the_gate(self):
        code, gate = self.stop_with_headers(429, {'Retry-After': '7200', 'Date': 'Wed, 09 Dec 2026 10:00:00 GMT'})
        self.assertEqual(code, gwt_reader.EXIT_WALL)
        self.assertEqual(gate.asked, [('7200', 'Wed, 09 Dec 2026 10:00:00 GMT')])

    def test_the_retry_after_header_is_found_in_any_case(self):
        code, gate = self.stop_with_headers(429, {'retry-AFTER': '90'})
        self.assertEqual(gate.asked, [('90', None)])

    def test_a_429_without_a_retry_after_hits_the_gate_as_before(self):
        code, gate = self.stop_with_headers(429, {'content-type': 'text/html'})
        self.assertEqual((code, len(gate.hits), gate.asked), (gwt_reader.EXIT_WALL, 1, [(None, None)]))

    def test_a_retry_after_on_a_captcha_page_that_is_not_a_429_is_not_passed(self):
        gate = FakeGate()

        class PageNet(FakeNet):
            def __call__(self, req, timeout=None):
                self.requests.append(req)
                r = Resp(200, CAPTCHA, 'text/html', req.full_url)
                r.headers['Retry-After'] = '7200'
                return r

        code, _, _ = self.search(PageNet(gate), gate)
        self.assertEqual((code, len(gate.hits), gate.asked), (gwt_reader.EXIT_WALL, 1, [(None, None)]))

    def test_a_5xx_is_transient_exit_8_without_a_gate_hit_or_a_retry(self):
        for status in (500, 502, 503, 504):
            gate = FakeGate()
            net = FakeNet(gate, (status, b'maintenance'), (200, json.dumps(SEARCH).encode()))
            code, lines, text = self.search(net, gate)
            self.assertEqual(code, gwt_reader.EXIT_TRANSIENT, text)
            self.assertEqual((gate.hits, gate.blocks, len(net.requests), self.out_files()), ([], [], 1, []))

    def test_other_5xx_and_4xx_stay_an_error_exit_1(self):
        for status in (501, 505, 404, 418):
            gate = FakeGate()
            code, _, text = self.search(FakeNet(gate, (status, b'x')), gate)
            self.assertEqual((code, gate.hits), (gwt_reader.EXIT_ERROR, []), '%s %s' % (status, text))

    def test_no_connection_is_transient_and_is_not_retried(self):
        gate = FakeGate()
        net = FakeNet(gate, (0, b'timed out'), (200, json.dumps(SEARCH).encode()))
        code, _, text = self.search(net, gate)
        self.assertEqual((code, len(net.requests), gate.hits), (gwt_reader.EXIT_TRANSIENT, 1, []), text)

    def test_a_transient_answer_is_never_cached(self):
        gate = FakeGate()
        net = FakeNet(gate, (503, b'x'), (503, b'x'))
        self.search(net, gate)
        self.search(net, gate)
        self.assertEqual(len(net.requests), 2)

    def test_the_programs_own_refusal_is_not_transient(self):
        self.assertEqual(gwt_reader.classify_answer(0, {}, b'refused: the answer came from another host'), 'http')
        self.assertEqual(gwt_reader.classify_answer(0, {}, b'timed out'), 'transient')

    def test_403_stops_and_blocks_the_account_for_a_day(self):
        gate = FakeGate()
        code, _, text = self.search(FakeNet(gate, (403, b'forbidden')), gate)
        self.assertEqual((code, gate.blocks, len(gate.hits), self.out_files()), (gwt_reader.EXIT_WALL, [24], 1, []))
        self.assertIn('24 h', text)
        self.assert_stop(403, b'forbidden', gwt_reader.EXIT_WALL, 'hits')

    def test_200_captcha_page_is_a_stop(self):
        self.assert_stop(200, CAPTCHA, gwt_reader.EXIT_WALL, 'hits')

    def test_200_login_page_is_a_stop(self):
        self.assert_stop(200, LOGIN, gwt_reader.EXIT_DEAD, 'auth_expiries')

    def test_200_empty_frame_is_a_stop(self):
        self.assert_stop(200, b'<html><body><iframe src="/x"></iframe></body></html>', gwt_reader.EXIT_WALL, 'hits')

    def test_401_is_dead(self):
        self.assert_stop(401, b'{"error":"unauthorized"}', gwt_reader.EXIT_DEAD, 'auth_expiries')

    def test_unexpected_json_is_not_saved_or_cached(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, b'{"error": "odd"}'), (200, b'{"error": "odd"}'))
        self.assertEqual(self.search(net, gate)[0], 1)
        self.assertEqual(self.search(net, gate)[0], 1)
        self.assertEqual((len(net.requests), self.out_files(), gate.hits), (2, [], []))


def _page(total, *arks):
    ents = [entry(k, persona('c' + k[-3:], k, 'Ana', 'Zorvalo ' + k[-3:], 'Female',
                             [('Christening', '1851', 'Villazul, Nortia')], True),
                  persona('f' + k[-3:], k + 'F', 'Luis', 'Zorvalo', 'Male'),
                  persona('m' + k[-3:], k + 'M', 'Rosa', 'Quirell', 'Female')) for k in arks]
    return json.dumps({'results': total, 'entries': ents}).encode()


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


class Persons(Base):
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
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate)
        self.assertEqual(code, 0)
        self.assertTrue(lines['persons'].endswith('.persons.tsv'))
        self.assertEqual(lines['people'], '2 in 2 records')
        with open(lines['persons'], encoding='utf-8') as f:
            got = [l.rstrip('\n').split('\t') for l in f]
        self.assertEqual(got[0], list(gwt_read.PERSON_COLUMNS))
        self.assertEqual([len(r) for r in got], [9, 9, 9])
        self.assertEqual(got[1][0], 'Ana Zorvalo Quirell')

    def test_tabs_and_line_breaks_in_a_value_cannot_split_a_line(self):
        path = gwt_read.write_persons(os.path.join(self.dir, 'p'), gwt_read.person_rows(
            [_c('QZZ1-AAA', 'Ana\tZorvalo\nX', 1851, place='Vil\tla')]))
        lines = open(path, encoding='utf-8').read().splitlines()
        self.assertEqual((len(lines), len(lines[1].split('\t'))), (2, 9))

    def test_pages_write_one_merged_persons_file(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, _page(4, 'QZZ1-AAA', 'QZZ1-AAB')), (200, _page(4, 'QZZ1-AAB', 'QZZ1-AAC')))
        code, lines, _ = self.search(net, gate, '--count', '2', '--pages', '2')
        self.assertEqual(code, 0)
        self.assertTrue(lines['persons'].endswith('.persons.tsv'))
        self.assertIn('-all.persons.tsv', lines['persons'])      # the last printed line is the merged one


class AccountLock(Base):
    """One command at a time per account, across processes: a second one asks nothing and exits 6."""

    def lock_free(self, folder=None):
        r = gwt_read.take_account_lock(folder or self.gatedir)
        if not isinstance(r, int):
            r.close()
        return not isinstance(r, int)

    def test_a_second_command_on_the_account_asks_nothing_and_exits_6(self):
        held = gwt_read.take_account_lock(self.gatedir)
        self.addCleanup(held.close)
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        signal.alarm(5)         # a command that waits for the lock fails here instead of hanging
        self.addCleanup(signal.alarm, 0)
        old = signal.signal(signal.SIGALRM, lambda *_: (_ for _ in ()).throw(AssertionError('waited for the lock')))
        self.addCleanup(signal.signal, signal.SIGALRM, old)
        code, _, text = self.search(net, gate)
        self.assertEqual(code, gwt_reader.EXIT_PAUSED)
        self.assertEqual((net.requests, gate.waits, self.out_files()), ([], [], []))
        self.assertIn('another command is using this account', text)

    def test_the_lock_is_held_while_the_command_runs(self):
        seen = []
        gate = FakeGate()
        inner = FakeNet(gate, (200, json.dumps(SEARCH).encode()))

        def net(req, timeout=None):
            seen.append(self.lock_free())
            return inner(req, timeout)
        code, _, _ = self.search(net, gate)
        self.assertEqual((code, seen), (0, [False]))

    def test_the_lock_is_free_after_a_normal_run_and_after_a_stop(self):
        gate = FakeGate()
        self.assertEqual(self.search(FakeNet(gate, (200, json.dumps(SEARCH).encode())), gate)[0], 0)
        self.assertTrue(self.lock_free())
        gate = FakeGate()
        self.assertEqual(self.run_fs(['search', '--given', 'Eva', '--surname', 'Brin'], FakeNet(gate, (429, b'slow down')), gate)[0], gwt_reader.EXIT_WALL)
        self.assertTrue(self.lock_free())

    def test_another_account_has_its_own_lock(self):
        held = gwt_read.take_account_lock(self.gatedir)
        self.addCleanup(held.close)
        self.assertTrue(self.lock_free(self.gatedir + '-other'))

    def test_a_symlinked_lock_file_is_refused_before_any_request(self):
        os.makedirs(self.gatedir)
        os.symlink(os.path.join(self.dir, 'elsewhere'), os.path.join(self.gatedir, 'search.lock'))
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, text = self.search(net, gate)
        self.assertEqual((code, net.requests), (gwt_reader.EXIT_ERROR, []))
        self.assertIn('cannot open the account lock', text)
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'elsewhere')))

    def test_the_lock_file_is_private(self):
        r = gwt_read.take_account_lock(self.gatedir)
        self.addCleanup(r.close)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.gatedir, 'search.lock')).st_mode), 0o600)


class Ledger(Base):
    """<out>/queries.tsv: a search read once is answered from its saved files the next time, with who read it."""

    def ledger(self):
        with open(os.path.join(self.out, 'queries.tsv'), encoding='utf-8') as fh:
            return [l.split('\t') for l in fh.read().splitlines()]

    def one(self, *extra, answers=None, front=()):
        gate = FakeGate()
        net = FakeNet(gate, *(answers or [(200, json.dumps(SEARCH).encode())]))
        code, lines, text = self.ask(net, gate, front, *extra)
        return code, lines, text, net, gate

    def ask(self, net, gate, front=(), *extra):
        if front[:1] == ('--account',):
            os.environ['GWT_FS_TOKEN_FILE_' + front[1].upper()] = self.write_token(TOKEN, front[1])
        return self.run_fs([*front, 'search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1851', *extra], net, gate)

    def test_a_search_writes_one_row_with_the_day_the_account_and_the_counts(self):
        self.one(front=('--account', 'second'))
        rows = self.ledger()
        self.assertEqual(rows[0], ['day', 'account', 'lane', 'key', 'total', 'read', 'person'])
        self.assertEqual(rows[1][6], '')
        self.assertEqual(len(rows), 2)
        today = gwt_read.datetime.date.today().isoformat()
        self.assertEqual((rows[1][0], rows[1][1], rows[1][2], rows[1][4], rows[1][5]), (today, 'second', 't', '2', '2'))
        self.assertTrue(os.path.exists(os.path.join(self.out, rows[1][3] + '.candidates.json')))

    def test_the_same_search_again_makes_no_request_and_says_who_read_it(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        self.ask(net, gate, ('--account', 'first'))
        code, lines, text = self.ask(net, gate, ('--account', 'second'))
        self.assertEqual(code, 0)
        self.assertEqual((len(net.requests), len(gate.waits)), (1, 1))
        today = gwt_read.datetime.date.today().isoformat()
        self.assertIn(f'done\t{today}\tfirst\tt\talready read', text)
        self.assertEqual(len(json.load(open(lines['candidates']))['candidates']), 2)
        self.assertIn('novelty', lines)
        self.assertIn('persons', lines)
        self.assertEqual(len(self.ledger()), 2)      # a replay adds no row

    def test_refresh_asks_again_and_adds_a_row(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (200, json.dumps(SEARCH).encode()))
        self.search(net, gate)
        code, lines, text = self.ask(net, gate, ('--refresh',))
        self.assertNotIn('done\t', text)
        self.assertEqual((len(net.requests), len(self.ledger())), (2, 3))

    def test_a_search_whose_files_are_gone_is_asked_again(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate)
        os.remove(lines['candidates'])
        code, lines, text = self.search(net, gate)
        self.assertNotIn('done\t', text)
        self.assertEqual((len(net.requests), len(self.ledger())), (1, 3))   # the cache answered; the row says so

    def test_another_search_is_not_taken_for_the_first(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (200, json.dumps(SEARCH).encode()))
        self.ask(net, gate, ('--account', 'first'))
        os.environ['GWT_FS_TOKEN_FILE_SECOND'] = self.write_token(TOKEN, 'second')
        code, lines, text = self.run_fs(['--account', 'second', 'search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1852'],
                                        net, gate)
        self.assertNotIn('done\t', text)
        self.assertEqual(len(net.requests), 2)
        code, lines, text = self.ask(net, gate, ('--account', 'first'))     # the first again: its own row, not the newest
        self.assertEqual(len(net.requests), 2)
        self.assertIn('\tfirst\tt\talready read', text)

    def test_the_last_row_of_a_search_is_the_one_named(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate)
        key = self.ledger()[1][3]
        with open(os.path.join(self.out, 'queries.tsv'), 'a', encoding='utf-8') as fh:
            fh.write(f'2020-01-01\told\tx\t{key}\t2\t2\n')
            fh.write('short\trow\n')
            fh.write(f'2021-02-02\tnewer\ty\t{key}\t2\t2\n')
        code, lines, text = self.search(net, gate)
        self.assertIn('done\t2021-02-02\tnewer\ty\t', text)

    def test_a_row_with_the_wrong_number_of_columns_names_nothing(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()), (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate)
        key = self.ledger()[1][3]
        with open(os.path.join(self.out, 'queries.tsv'), 'w', encoding='utf-8') as fh:
            fh.write('day\taccount\tlane\tkey\ttotal\tread\n' + f'2020-01-01\tx\t{key}\t2\n')
        code, lines, text = self.search(net, gate)
        self.assertNotIn('done\t', text)

    def test_an_empty_answer_is_replayed_as_empty(self):
        empty = json.dumps({'results': 0, 'entries': []}).encode()
        gate = FakeGate()
        net = FakeNet(gate, (200, empty))
        first = self.search(net, gate)[0]
        code, lines, text = self.search(net, gate)
        self.assertIn('done\t', text)
        self.assertEqual((code, len(net.requests)), (first, 1))

    def test_pages_are_replayed_without_requests(self):
        code, lines, text, net, gate = self.one('--count', '2', '--pages', '3', answers=[
            (200, _page(5, 'QZZ1-AAA', 'QZZ1-AAB')), (200, _page(5, 'QZZ1-AAC', 'QZZ1-AAD')), (200, _page(5, 'QZZ1-AAE'))])
        self.assertEqual(len(net.requests), 3)
        code, lines, text = self.search(net, gate, '--count', '2', '--pages', '3')
        self.assertEqual((code, len(net.requests)), (0, 3))
        self.assertEqual(text.count('done\t'), 3)
        self.assertEqual(len(json.load(open(lines['candidates_all']))['candidates']), 5)

    def test_a_block_writes_no_row(self):
        code, lines, text, net, gate = self.one(answers=[(429, b'slow down')])
        self.assertEqual(code, 3)
        self.assertFalse(os.path.exists(os.path.join(self.out, 'queries.tsv')))

    def test_a_tab_or_line_break_in_a_value_stays_one_column(self):
        self.assertEqual(gwt_read._clean('a\tb\r\nc'), 'a b c')

    def test_the_ledger_is_private(self):
        old = os.umask(0)
        try:
            self.one()
        finally:
            os.umask(old)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.out, 'queries.tsv')).st_mode), 0o600)

    def test_a_ledger_that_is_a_symlink_is_not_written_through(self):
        os.makedirs(self.out)
        target = os.path.join(self.dir, 'elsewhere.txt')
        open(target, 'w').write('keep')
        os.symlink(target, os.path.join(self.out, 'queries.tsv'))
        code, lines, text, net, gate = self.one()
        self.assertEqual(code, 0)
        self.assertEqual(open(target).read(), 'keep')
        self.assertIn('queries.tsv not written', text)


class LedgerPerson(Base):
    """--person on search and the ledger command: the searches already made for a tree id."""

    def one(self, *extra):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, text = self.run_fs(['search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1851', *extra], net, gate)
        return code, lines, text, net

    def ledger(self, *extra):
        return self.run_fs(['ledger', *extra], FakeNet(FakeGate()), FakeGate())

    def test_a_search_with_person_writes_it_in_its_row(self):
        self.one('--person', 'I4849')
        with open(os.path.join(self.out, 'queries.tsv'), encoding='utf-8') as fh:
            rows = [l.split('\t') for l in fh.read().splitlines()]
        self.assertEqual(rows[1][6], 'I4849')

    def test_the_ledger_command_lists_the_rows_of_one_person(self):
        self.one('--person', 'I4849')
        os.environ['GWT_FS_TOKEN_FILE_SECOND'] = self.write_token(TOKEN, 'second')
        gate2 = FakeGate()
        self.run_fs(['--account', 'second', 'search', '--given', 'Ana', '--surname', 'Zorvalo', '--by', '1852',
                     '--person', 'I990'], FakeNet(gate2, (200, json.dumps(SEARCH).encode())), gate2)
        code, lines, text = self.ledger('--out', self.out, '--person', 'I4849')
        self.assertEqual(code, 0)
        body = [l for l in text.splitlines() if '\t' in l]
        self.assertEqual(len(body), 2)          # the header and the one row of I4849
        self.assertTrue(body[1].endswith('\tI4849'))
        self.assertIn('1 rows for I4849', text)
        code, lines, text = self.ledger('--out', self.out)
        self.assertEqual(len([l for l in text.splitlines() if '\t' in l]), 3)

    def test_a_row_without_the_person_column_still_reads(self):
        self.one('--person', 'I4849')
        path = os.path.join(self.out, 'queries.tsv')
        with open(path, encoding='utf-8') as fh:
            head = fh.readline()
        with open(path, 'a', encoding='utf-8') as fh:
            fh.write('2020-01-01\told\tx\tQZZ9-OLD\t2\t2\n')
        code, lines, text = self.ledger('--out', self.out)
        self.assertIn('QZZ9-OLD', text)
        code, lines, text = self.ledger('--out', self.out, '--person', 'I4849')
        self.assertNotIn('QZZ9-OLD', text)

    def test_the_ledger_command_needs_no_token_and_takes_no_lock(self):
        self.one('--person', 'I4849')
        os.environ.pop('GWT_FS_TOKEN_FILE')
        held = gwt_read.take_account_lock(self.gatedir)
        self.addCleanup(held.close)
        code, lines, text = self.ledger('--out', self.out, '--person', 'I4849')
        self.assertEqual(code, 0)
        self.assertIn('I4849', text)
        self.assertNotIn('token', text.lower())
        self.assertNotIn('another command is using', text)

    def test_a_folder_without_ledger_says_so_and_exits_0(self):
        code, lines, text = self.ledger('--out', os.path.join(self.dir, 'nothing'))
        self.assertEqual(code, 0)
        self.assertIn('no queries.tsv', text)


class Pages(Base):
    def run_pages(self, answers, *extra, pages='3'):
        gate = FakeGate()
        net = FakeNet(gate, *answers)
        code, lines, text = self.search(net, gate, '--count', '2', '--pages', pages, *extra)
        return code, lines, text, net, gate

    def test_pages_are_read_one_request_at_a_time_with_the_offset(self):
        code, lines, text, net, gate = self.run_pages([(200, _page(5, 'QZZ1-AAA', 'QZZ1-AAB')),
                                                       (200, _page(5, 'QZZ1-AAC', 'QZZ1-AAD')),
                                                       (200, _page(5, 'QZZ1-AAE'))])
        self.assertEqual(code, 0)
        self.assertEqual(len(net.requests), 3)
        self.assertEqual(len(gate.waits), 3)         # a slot of the gate for every page
        offsets = [gwt_read.urllib.parse.parse_qs(gwt_read.urllib.parse.urlsplit(r.full_url).query)['offset'][0]
                   for r in net.requests]
        self.assertEqual(offsets, ['0', '2', '4'])
        self.assertIn('page\t3 of 3 (offset 4)', text)

    def test_the_merged_files_hold_every_record_once(self):
        code, lines, text, net, gate = self.run_pages([(200, _page(4, 'QZZ1-AAA', 'QZZ1-AAB')),
                                                       (200, _page(4, 'QZZ1-AAB', 'QZZ1-AAC'))])
        self.assertEqual(len(net.requests), 2)       # offset 2 + 2 reaches the 4 the index counted: no third request
        merged = json.load(open(lines['candidates_all']))['candidates']
        self.assertEqual([c['id'] for c in merged], ['QZZ1-AAA', 'QZZ1-AAB', 'QZZ1-AAC'])
        rows = [json.loads(l) for l in open(lines['novelty_all'], encoding='ascii')]
        self.assertEqual([r['ark'] for r in rows], ['QZZ1-AAA', 'QZZ1-AAB', 'QZZ1-AAC'])

    def test_a_short_page_stops_the_loop(self):
        code, lines, text, net, gate = self.run_pages([(200, _page(9, 'QZZ1-AAA'))])
        self.assertEqual((code, len(net.requests)), (0, 1))

    def test_an_empty_second_page_keeps_the_first(self):
        code, lines, text, net, gate = self.run_pages([(200, _page(9, 'QZZ1-AAA', 'QZZ1-AAB')),
                                                       (200, _page(9))])
        self.assertEqual((code, len(net.requests)), (0, 2))
        self.assertEqual(len(json.load(open(lines['candidates_all']))['candidates']), 2)

    def test_a_block_on_page_two_stops_and_keeps_page_one(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, _page(9, 'QZZ1-AAA', 'QZZ1-AAB')), (429, b'slow down'), (200, _page(9, 'QZZ1-AAC')))
        code, lines, text = self.search(net, gate, '--count', '2', '--pages', '3')
        self.assertEqual(code, 3)
        self.assertEqual(len(net.requests), 2)       # no third request after a 429
        self.assertTrue(any(n.endswith('.candidates.json') for n in self.out_files()))

    def test_one_page_is_as_before(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, text = self.search(net, gate)
        self.assertNotIn('candidates_all', lines)
        self.assertNotIn('page\t', text)

    def test_pages_must_be_one_to_five(self):
        for bad in ('0', '6', 'x'):
            with self.subTest(bad), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit):
                    self.run_fs(['search', '--surname', 'Zorvalo', '--pages', bad], FakeNet(FakeGate()), FakeGate())


class Novelty(Base):
    """The search also writes a JSON Lines file in the fields gwt-novelty reads."""

    def rows(self, *extra):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, lines, _ = self.search(net, gate, *extra)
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

    def test_the_file_is_ascii_and_holds_no_token(self):
        rows, lines = self.rows()
        raw = open(lines['novelty'], 'rb').read()
        raw.decode('ascii')
        self.assertNotIn(TOKEN.encode(), raw)
        self.assertEqual(gwt_read.novelty_rows([]), [])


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

    def test_no_token_file_no_request(self):
        os.environ.pop('GWT_FS_TOKEN_FILE')
        os.environ['GWT_FS_TOKEN'] = TOKEN          # the old variable is not read any more
        gate = FakeGate()
        net = FakeNet(gate)
        code, _, text = self.search(net, gate)
        self.assertEqual((code, net.requests, gate.waits), (64, [], []))
        self.assertIn('GWT_FS_TOKEN_FILE', text)
        self.assertNotIn(TOKEN, text)

    def test_a_token_file_other_users_can_read_is_refused(self):
        os.environ['GWT_FS_TOKEN_FILE'] = self.write_token(TOKEN, 'open', 0o644)
        gate = FakeGate()
        net = FakeNet(gate)
        code, _, text = self.search(net, gate)
        self.assertEqual((code, net.requests), (64, []))
        self.assertIn('chmod 600', text)
        self.assertNotIn(TOKEN, text)

    def test_a_fifo_does_not_hang_and_a_symlink_says_so(self):
        fifo = os.path.join(self.dir, 'fifo')
        os.mkfifo(fifo, 0o600)
        flags = []
        real_open = os.open

        def spy(path, fl, *a, **k):
            flags.append(fl)
            return real_open(path, fl, *a, **k)
        # A writer on the other end keeps the open from waiting for ever even if the flag were missing.
        threading.Thread(target=lambda: os.close(real_open(fifo, os.O_WRONLY)), daemon=True).start()
        with unittest.mock.patch.object(os, 'open', spy):
            tok, problem = gwt_read.token_from_file(fifo)
        self.assertEqual(tok, '')
        self.assertIn('not a regular file', problem)
        self.assertTrue(flags and flags[0] & os.O_NONBLOCK, 'the open must not wait for a writer')
        real = self.write_token(TOKEN, 'real2')
        link = os.path.join(self.dir, 'link2')
        os.symlink(real, link)
        self.assertIn('symlink', gwt_read.token_from_file(link)[1])
        self.assertNotIn('symlink', gwt_read.token_from_file(self.dir)[1])

    def test_a_symlink_or_a_directory_is_refused(self):
        real = self.write_token(TOKEN, 'real')
        link = os.path.join(self.dir, 'link')
        os.symlink(real, link)
        for bad in (link, self.dir):
            with self.subTest(os.path.basename(bad)):
                tok, problem = gwt_read.token_from_file(bad)
                self.assertEqual(tok, '')
                self.assertTrue(problem)
                self.assertNotIn(TOKEN, problem)
        self.assertEqual(gwt_read.token_from_file(real), (TOKEN, ''))

    def test_a_token_that_is_not_one_clean_line_is_refused(self):
        for bad in ('', '  \n', 'two words', 'line1\nline2', 'x' * (gwt_read.TOKEN_MAX + 1), 'tab\there'):
            with self.subTest(bad[:12]):
                tok, problem = gwt_read.token_from_file(self.write_token(bad, 'bad'))
                self.assertEqual(tok, '')
                self.assertTrue(problem)
                self.assertNotIn('line2', problem)
        self.assertEqual(gwt_read.token_from_file(self.write_token(TOKEN + '\n', 'ok')), (TOKEN, ''))
        self.assertEqual(gwt_read.token_from_file(os.path.join(self.dir, 'missing'))[0], '')

    def test_each_account_has_its_own_token_file(self):
        other = self.write_token('tok-ZZ9-other-account-0123456789', 'other')
        os.environ['GWT_FS_TOKEN_FILE_PREMIUM'] = other
        self.assertEqual(gwt_read.token_path('default'), self.tokfile)
        self.assertEqual(gwt_read.token_path('premium'), other)
        self.assertEqual(gwt_read.token_path('nobody'), '', 'a named account never borrows the default token')
        self.assertEqual(gwt_read.token_path('premium', '/x/y'), '/x/y')
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(SEARCH).encode()))
        code, _, _ = self.run_fs(['--account', 'premium', 'search', '--given', 'Ana', '--surname', 'Zorvalo'], net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(net.requests[0].get_header('Authorization'), 'Bearer tok-ZZ9-other-account-0123456789')


class Host(unittest.TestCase):
    """The token goes to https://www.familysearch.org and nowhere else."""

    def fetcher(self, calls, final=None):
        def urlopen(req, timeout=None):
            calls.append(req)
            return Resp(200, b'{}', 'application/json', final or req.full_url)
        return gwt_read.fs_fetcher(TOKEN, 'ua', urlopen)

    def test_the_default_opener_ignores_proxy_variables(self):
        for var in ('HTTPS_PROXY', 'https_proxy', 'ALL_PROXY'):
            os.environ[var] = 'http://proxy.invalid:3128'
        self.addCleanup(lambda: [os.environ.pop(v, None) for v in ('HTTPS_PROXY', 'https_proxy', 'ALL_PROXY')])
        seen = []

        class Stop(Exception):
            pass

        def fake_build(*handlers):
            seen.extend(handlers)
            raise Stop
        with unittest.mock.patch.object(gwt_read.urllib.request, 'build_opener', fake_build):
            with self.assertRaises(Stop):
                gwt_read.fs_fetcher(TOKEN, 'ua')
        proxies = [h.proxies for h in seen if isinstance(h, gwt_read.urllib.request.ProxyHandler)]
        self.assertEqual(proxies, [{}])

    def test_the_token_is_sent_to_the_site_and_only_there(self):
        calls = []
        status, _, _ = self.fetcher(calls)('GET', 'https://www.familysearch.org/ark:/61903/1:1:QZZ1-AAA', {}, None)
        self.assertEqual((status, len(calls)), (200, 1))
        self.assertEqual(calls[0].get_header('Authorization'), 'Bearer ' + TOKEN)

    def test_every_other_url_is_refused_before_any_request(self):
        for url in ('https://example.org/x', 'http://www.familysearch.org/x',
                    'https://www.familysearch.org@example.org/x', 'https://www.familysearch.org.example.org/x',
                    'https://example.org/www.familysearch.org', 'https://www.familysearch.org:8443/x',
                    'https://ident.familysearch.org/x', 'https://evilwww.familysearch.org/x', 'https://www.familysearch.org/x'.replace('www.', 'x.www.'), 'ftp://www.familysearch.org/x', '', 'not a url'):
            with self.subTest(url):
                calls = []
                status, _, body = self.fetcher(calls)('GET', url, {}, None)
                self.assertEqual((status, calls), (0, []))
                self.assertNotIn(TOKEN.encode(), body)

    def test_an_answer_that_ended_on_another_host_is_dropped(self):
        calls = []
        status, _, body = self.fetcher(calls, 'https://example.org/landed')('GET', 'https://www.familysearch.org/x', {}, None)
        self.assertEqual(status, 0)
        self.assertNotIn(b'{}', body)

    def test_a_redirect_to_another_host_is_not_followed(self):
        h = gwt_read._SameHostRedirect()
        req = urllib.request.Request('https://www.familysearch.org/a', headers={'authorization': 'Bearer ' + TOKEN})
        for new in ('https://example.org/b', 'http://www.familysearch.org/b', 'https://www.familysearch.org@example.org/b',
                    'https://www.familysearch.org.example.org/b'):
            with self.subTest(new):
                self.assertIsNone(h.redirect_request(req, None, 302, 'Found', {}, new))
        same = h.redirect_request(req, None, 302, 'Found', {}, 'https://www.familysearch.org/b')
        self.assertEqual(same.full_url, 'https://www.familysearch.org/b')

    def test_no_other_code_attaches_the_familysearch_token(self):
        # the FamilySearch reader builds its fetcher with fs_fetcher only; and no module outside read/gwt_read.py
        # names familysearch.org next to an authorization header
        src = open(os.path.join(HERE, 'gwt_read.py'), encoding='utf-8').read()
        self.assertNotIn('urllib_fetcher(token, a.user_agent', src)
        self.assertEqual(src.count('fs_fetcher(token, a.user_agent'), 1)
        root = os.path.abspath(os.path.join(HERE, '..'))
        offenders = []
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__', 'fixtures', 'node_modules')]
            for name in files:
                path = os.path.join(folder, name)
                rel = os.path.relpath(path, root)
                if not name.endswith('.py') or rel.startswith('read' + os.sep + 'test_') or rel == os.path.join('read', 'gwt_read.py'):
                    continue
                text = open(path, encoding='utf-8', errors='replace').read().lower()
                if 'familysearch.org' in text and re.search(r'''['"]authorization['"]\s*(\]\s*=|:)|'bearer '|"bearer "''', text):
                    offenders.append(rel)
        self.assertEqual(offenders, [])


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


DZI = (b'<?xml version="1.0" encoding="UTF-8"?>'
       b'<Image TileSize="256" Overlap="0" Format="jpg" xmlns="http://schemas.microsoft.com/deepzoom/2008">'
       b'<Size Width="5000" Height="4000"/></Image>')
IMG_RECORD = dict(RECORD, sourceDescriptions=[
    {'about': 'https://www.familysearch.org/ark:/61903/3:1:939K-2GST-6W'}])


class DenyGate(FakeGate):
    def denied(self, lane, what):
        self.denials = getattr(self, 'denials', []) + [what]


class RecordPersons(Base):
    def rows(self, lines):
        with open(lines['record-persons'], encoding='utf-8') as fh:
            return [l.split('\t') for l in fh.read().splitlines()]

    def test_record_writes_one_row_per_person_of_the_record(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(RECORD).encode()))
        code, lines, _ = self.run_fs(['record', '1:1:QZZ1-AAA'], net, gate)
        self.assertEqual(code, 0)
        rows = self.rows(lines)
        self.assertEqual(rows[0], ['role', 'name', 'birth', 'death', 'image_ark', 'image'])
        self.assertEqual([r[:3] for r in rows[1:]], [['Principal', 'Ana Zorvalo Quirell', '1851'],
                                                     ['father', 'Luis Zorvalo', ''],
                                                     ['mother', 'Rosa Quirell', '']])
        self.assertTrue(all(r[5] == 'unchecked' and r[4] == '' for r in rows[1:]))

    def test_probe_image_open_marks_the_rows(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (200, DZI))
        code, lines, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image'], net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(lines['image'], 'open\t3:1:939K-2GST-6W')
        self.assertEqual(net.requests[1].full_url,
                         'https://www.familysearch.org/service/records/storage/deepzoomcloud/dz/v1/'
                         '3:1:939K-2GST-6W/image.xml')
        self.assertTrue(all(r[4:] == ['3:1:939K-2GST-6W', 'open'] for r in self.rows(lines)[1:]))

    def test_a_probe_403_without_a_control_is_a_block(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (403, b''))
        code, lines, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image'], net, gate)
        self.assertEqual((code, gate.blocks, len(gate.hits)), (gwt_reader.EXIT_WALL, [24], 1))
        self.assertEqual([r.full_url for r in net.requests],
                         ['https://www.familysearch.org/ark:/61903/1:1:QZZ1-AAA',
                          'https://www.familysearch.org/service/records/storage/deepzoomcloud/dz/v1/'
                          '3:1:939K-2GST-6W/image.xml'])
        self.assertNotIn('record-persons', lines)
        tsv = open(os.path.join(self.out, 'fs-record-1-1-QZZ1-AAA.record-persons.tsv'), encoding='utf-8').read()
        self.assertIn('mother\tRosa Quirell\t\t\t3:1:939K-2GST-6W\tunchecked', tsv)

    def test_a_probe_403_whose_control_answers_is_a_restricted_image(self):
        gate = DenyGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (403, b''), (200, DZI))
        code, lines, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image',
                                      '--control-image-ark', '3:1:939K-2GST-OK'], net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(lines['image'], 'restricted\t3:1:939K-2GST-6W')
        self.assertEqual(net.requests[2].full_url,
                         'https://www.familysearch.org/service/records/storage/deepzoomcloud/dz/v1/'
                         '3:1:939K-2GST-OK/image.xml')
        self.assertEqual((len(gate.denials), gate.blocks), (1, []))
        self.assertTrue(all(r[5] == 'restricted' for r in self.rows(lines)[1:]))

    def test_a_probe_403_whose_control_is_refused_too_is_a_block(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (403, b''), (403, b''))
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image',
                                  '--control-image-ark', '3:1:939K-2GST-OK'], net, gate)
        self.assertEqual((code, gate.blocks, len(gate.hits)), (gwt_reader.EXIT_WALL, [24], 1))

    def test_a_probe_403_whose_control_fails_with_a_500_is_a_block(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (403, b''), (500, b''))
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image',
                                  '--control-image-ark', '3:1:939K-2GST-OK'], net, gate)
        self.assertEqual((code, gate.blocks, len(gate.hits)), (gwt_reader.EXIT_WALL, [24], 1))

    def test_a_probe_403_whose_control_meets_a_429_is_a_block(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (403, b''), (429, b'slow down'))
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image',
                                  '--control-image-ark', '3:1:939K-2GST-OK'], net, gate)
        self.assertEqual((code, gate.blocks, len(gate.hits)), (gwt_reader.EXIT_WALL, [24], 2))   # the 429 is a hit and a pause; the image 403 is the second hit and the block

    def test_a_probe_answer_without_tilesize_is_not_a_descriptor(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(IMG_RECORD).encode()), (200, b'<Image></Image>'))
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image'], net, gate)
        self.assertEqual((code, gate.blocks, len(gate.hits)), (gwt_reader.EXIT_WALL, [], 1))

    def test_probe_with_no_image_ark_in_the_record_probes_nothing(self):
        gate = FakeGate()
        net = FakeNet(gate, (200, json.dumps(RECORD).encode()))
        code, lines, text = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image'], net, gate)
        self.assertEqual(code, 0)
        self.assertEqual(len(net.requests), 1)
        self.assertIn('nothing to probe', text)
        self.assertTrue(all(r[5] == 'unchecked' for r in self.rows(lines)[1:]))

    def test_control_image_ark_without_probe_is_a_usage_error(self):
        gate = FakeGate()
        net = FakeNet(gate)
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--control-image-ark', '3:1:939K-2GST-OK'], net, gate)
        self.assertEqual((code, net.requests), (64, []))

    def test_a_bad_control_image_ark_is_refused_without_a_request(self):
        gate = FakeGate()
        net = FakeNet(gate)
        code, _, _ = self.run_fs(['record', '1:1:QZZ1-AAA', '--probe-image',
                                  '--control-image-ark', 'garbage'], net, gate)
        self.assertEqual((code, net.requests), (64, []))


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

    def test_classify_answer_keeps_a_parser_error_apart_from_an_empty_page(self):
        """A 2xx page that fails the expected markup is a parser error (exit 1, no gate hit) when `parse_error`
        holds for it, and an empty page (a block) when it does not. The whole genae refusal rests on that split:
        a site that moves its page behind a script must not pause every lane."""
        c = gwt_reader.classify_answer
        page = b'<html><body><div id="app"></div><script src="/app.js"></script></body></html>'
        self.assertEqual(c(200, {}, page, parse_error=True), 'parse')
        self.assertEqual(c(200, {}, page, parse_error=lambda html: '<script' in html), 'parse')
        self.assertEqual(c(200, {}, page, parse_error=False), 'empty')
        self.assertEqual(c(200, {}, page, parse_error=lambda html: '<form' in html), 'empty')
        self.assertEqual(c(200, {}, page), 'empty')
        # a wall or a login page is classified before the predicate, whatever it says
        self.assertEqual(c(200, {}, b'<div id="_Incapsula_Resource"></div>', parse_error=True), 'wall')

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
