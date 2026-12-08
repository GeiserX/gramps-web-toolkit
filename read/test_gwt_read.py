"""Tests for gwt-read and the shared reader shape. Invented people and ids, a fake transport, a fake gate:
no request ever leaves this machine. Run: cd read && python3 -m unittest -v test_gwt_read"""
import contextlib, io, json, os, sys, tempfile, unittest, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
for sub in ('rank', 'fscache', 'gate'):
    sys.path.insert(0, os.path.join(HERE, '..', sub))
sys.path.insert(0, HERE)

import gwt_read  # noqa: E402
import gwt_reader  # noqa: E402
import gwt_rank  # noqa: E402
from gwt_gate import Paused  # noqa: E402

GX = 'http://gedcomx.org/'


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

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)
        self.tmp.cleanup()


    def out_files(self):
        return sorted(os.listdir(self.out)) if os.path.isdir(self.out) else []


class ReaderShape(unittest.TestCase):
    def test_classify_answer(self):
        c = gwt_reader.classify_answer
        self.assertEqual(c(200, {}, b'{"a": 1}'), 'ok')
        self.assertEqual(c(200, {}, b''), 'empty')
        self.assertEqual(c(200, {}, b'  \n'), 'empty')
        self.assertEqual(c(429, {}, b'{}'), 'wall')
        self.assertEqual(c(403, {}, b'{}'), 'blocked')
        self.assertEqual(c(500, {}, b'{}'), 'http')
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
