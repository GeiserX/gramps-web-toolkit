"""Why a manifest was refused: the status, a page instead of JSON, or the JSON itself, each said in its own words."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from gwt_fetch import iiif

MANIFEST = 'https://archive.example.invalid/book/manifest'


class Refused(Exception):
    """What requests raises, with the response it carries."""

    def __init__(self, status):
        super().__init__(f'{status}')
        self.response = SimpleNamespace(status_code=status)


class Client:
    def __init__(self, content=b'', status=None):
        self.content, self.status, self.calls, self.delay = content, status, [], 1

    def json(self, url, **kwargs):
        raise AssertionError('unexpected secondary metadata request')

    def get(self, url, **kwargs):
        self.calls.append(url)

        def raise_for_status():
            if self.status:
                raise Refused(self.status)

        return SimpleNamespace(content=self.content, raise_for_status=raise_for_status)


class Refusal(unittest.TestCase):
    def run_cli(self, client):
        args = SimpleNamespace(url=MANIFEST, list=True, locators=False, native=False, region=None, out=None,
                               pages=None, labels=None)
        with TemporaryDirectory() as tmp, redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = iiif.run(args, client)
        return code, out.getvalue(), err.getvalue()

    def test_a_refused_request_says_the_status_and_that_the_archive_refused_it(self):
        code, output, messages = self.run_cli(Client(status=403))
        self.assertEqual((code, output), (1, ''))
        self.assertIn('HTTP 403', messages)
        self.assertIn('refused this request', messages)

    def test_another_status_is_named_without_the_advice(self):
        _, _, messages = self.run_cli(Client(status=404))
        self.assertIn('HTTP 404', messages)
        self.assertNotIn('refused this request', messages)

    def test_a_page_where_a_manifest_was_expected_is_not_called_bad_json(self):
        _, _, messages = self.run_cli(Client(b'<!DOCTYPE html><html><body>Consent</body></html>'))
        self.assertIn('answered with a page, not a manifest', messages)
        self.assertNotIn('invalid or ambiguous JSON', messages)

    def test_broken_json_keeps_the_old_words_and_adds_the_reason(self):
        _, _, messages = self.run_cli(Client(b'{"sequences":'))
        self.assertIn('invalid or ambiguous JSON', messages)
        self.assertIn('Expecting', messages)

    def test_a_duplicate_member_and_a_list_are_each_named(self):
        _, _, messages = self.run_cli(Client(b'{"label":"one","label":"two"}'))
        self.assertIn('duplicate JSON member', messages)
        _, _, messages = self.run_cli(Client(b'[]'))
        self.assertIn('a manifest must be a JSON object', messages)

    def test_a_good_manifest_still_gets_through(self):
        doc = {'sequences': [{'canvases': [{'@id': 'c1', 'label': 'View 1',
                                           'images': [{'resource': {'@id': 'https://archive.example.invalid/1.jpg'}}]}]}]}
        code, _, messages = self.run_cli(Client(json.dumps(doc).encode()))
        self.assertEqual(code, 0, messages)


if __name__ == '__main__':
    unittest.main()
