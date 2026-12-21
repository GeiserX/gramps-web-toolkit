from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from gwt_fetch import iiif

MANIFEST = 'https://archive.example.invalid/book/manifest'
IMAGE = 'https://archive.example.invalid/public.jpg'


class SyntheticClient:
    def __init__(self, doc, url=MANIFEST, permitted=()):
        self.doc, self.url, self.permitted, self.calls, self.delay = doc, url, permitted, [], 1

    def json(self, url, **kwargs):
        raise AssertionError('unexpected secondary metadata request')

    def get(self, url, **kwargs):
        self.calls.append(url)
        if url == self.url:
            if kwargs.get('headers', {}).get('Accept') != 'application/json, application/ld+json':
                raise AssertionError('unexpected manifest Accept header')
            content = self.doc if isinstance(self.doc, bytes) else json.dumps(self.doc).encode()
            return SimpleNamespace(content=content, raise_for_status=lambda: None)
        if url not in self.permitted:
            raise AssertionError('unexpected image request')
        return SimpleNamespace(ok=True, headers={'Content-Type': 'image/jpeg'}, iter_content=lambda size: [b'fixture'])


def card(index, **fields):
    return {'@id': f'fixture-{index}', 'label': f'View {index}',
            'images': [{'resource': {'@id': fields.pop('image', IMAGE)}}], **fields}


def v2(*views, **fields):
    return {'sequences': [{'canvases': list(views)}], **fields}


class LigeoTest(unittest.TestCase):
    def run_cli(self, manifest, folder, url=MANIFEST, permit=(), **overrides):
        args = {'url': url, 'list': False, 'locators': False, 'native': False, 'region': None,
                'out': folder, 'pages': None, 'labels': None, **overrides}
        client = SyntheticClient(manifest, url=url, permitted=permit)
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = iiif.run(SimpleNamespace(**args), client)
        return code, out.getvalue(), err.getvalue(), client.calls

    def test_either_missing_or_nonliteral_permission_refuses_before_native_or_crop_requests(self):
        for terms, flag in ((None, False), ({'manifestDownloadable': 'true'}, False),
                            ({'manifestDownloadable': 1}, False), ({'manifestDownloadable': False}, False),
                            ({'manifestDownloadable': True}, True), ({'manifestDownloadable': True}, 'false'),
                            ({'manifestDownloadable': True}, 0), ({'manifestDownloadable': True}, None)):
            with self.subTest(terms=terms, flag=flag), TemporaryDirectory() as tmp:
                folder = Path(tmp) / 'output'
                doc = v2(card(1, ligeoRestrictedAccess=flag), ligeoReUseProfil=terms)
                code, _, messages, calls = self.run_cli(doc, folder, native=True, region='1,1,2,2')
                self.assertEqual((code, calls), (1, [MANIFEST]))
                self.assertIn('not fetched', messages)
                self.assertFalse(folder.exists())

    def test_refuses_ambiguous_or_invalid_json_before_any_output(self):
        for content in (b'{"label":"one","label":"two"}',
                        b'{"metadata":[{"value":"one","value":"two"}]}',
                        b'{"metadata":[{"value":NaN}]}', b'[]'):
            for mode in ({}, {'list': True}, {'list': True, 'locators': True}):
                with self.subTest(content=content, mode=mode), TemporaryDirectory() as tmp:
                    folder = Path(tmp) / 'output'
                    code, output, messages, calls = self.run_cli(content, folder, **mode)
                    self.assertEqual((code, output, calls), (1, '', [MANIFEST]))
                    self.assertIn('invalid or ambiguous JSON', messages)
                    self.assertFalse(folder.exists())

    def test_repeated_labels_in_separate_objects_are_valid(self):
        doc = v2(card(1), card(1))
        with TemporaryDirectory() as tmp:
            code, output, _, calls = self.run_cli(doc, tmp, list=True, locators=True)
            self.assertEqual((code, calls), (0, [MANIFEST]))
            self.assertEqual([row['label'] for row in json.loads(output)], ['View 1', 'View 1'])

    def test_mixed_v2_fetches_only_attested_public_canvas(self):
        restricted = 'https://archive.example.invalid/never-fetch.jpg'
        doc = v2(card(1, image=restricted, ligeoRestrictedAccess=True), card(2, ligeoRestrictedAccess=False),
                 ligeoReUseProfil={'manifestDownloadable': True})
        with TemporaryDirectory() as tmp:
            code, _, _, calls = self.run_cli(doc, tmp, permit=(IMAGE,))
            self.assertEqual((code, calls), (1, [MANIFEST, IMAGE]))
            self.assertEqual(sorted(x.name for x in Path(tmp).iterdir()), ['0002_view-2.jpg', 'manifest.tsv'])

    def test_v3_metadata_safe_call_number_no_download_urls_on_refused_lists(self):
        direct = 'https://archive.example.invalid/never-print.jpg'
        doc = {'ligeoReUseProfil': {'manifestDownloadable': True},
               'items': [{'id': 'view-a', 'label': 'A', 'ligeoRestrictedAccess': True,
                          'ligeoClasseur': {'unitid': '  Série B 45  '},
                          'items': [{'items': [{'body': {'id': direct}}]}]},
                         {'id': 'view-b', 'label': 'B', 'ligeoRestrictedAccess': False,
                          'ligeoClasseur': {'unitid': '\tmalformed'}}]}
        with TemporaryDirectory() as tmp:
            target = Path(tmp) / 'output'
            code, out, err, calls = self.run_cli(doc, target, list=True, native=True)
            self.assertEqual((code, calls), (0, [MANIFEST]))
            self.assertIn('1\tA\t\n', out)
            self.assertNotIn(direct, out + err)
            code, out, _, calls = self.run_cli(doc, target, list=True, locators=True)
            a, b = json.loads(out)
            self.assertEqual(a['call_number'], 'Série B 45')
            self.assertNotIn('call_number', b)
            self.assertEqual((code, calls), (0, [MANIFEST]))
            self.assertFalse(target.exists())

    def test_marker_in_later_sequence_holds_first_and_known_archive_needs_terms(self):
        doc = v2(card(1))
        with TemporaryDirectory() as tmp:
            code, _, _, calls = self.run_cli(doc, tmp, permit=(IMAGE,))
            self.assertEqual((code, calls), (0, [MANIFEST, IMAGE]))
        doc['sequences'].append({'canvases': [card(2, ligeoRestrictedAccess=False)]})
        with TemporaryDirectory() as tmp:
            code, _, _, calls = self.run_cli(doc, tmp)
            self.assertEqual((code, calls), (1, [MANIFEST]))
            ad41 = 'https://www.archives41.fr/synthetic/manifest'
            code, _, _, calls = self.run_cli(v2(card(1)), tmp, url=ad41)
            self.assertEqual((code, calls), (1, [ad41]))
