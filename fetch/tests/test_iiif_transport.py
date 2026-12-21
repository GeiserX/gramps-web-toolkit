"""Shared IIIF transport behavior is fail-closed before request and bounded during read."""
from email.message import Message
from io import BytesIO
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'gate'))
from gwt_fetch import iiif_transport as tr

URL = 'https://example.invalid/iiif/manifest.json'
POLICY = tr.ManifestPolicy(lambda url: url == URL, 16, 'application/json', 'test agent', 'test', 'test challenge')


class SharedTransport(unittest.TestCase):
    def response(self, raw):
        h = Message()
        h['Content-Type'] = 'application/json'
        response = Mock(status=200, headers=h)
        response.geturl.return_value = URL
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.read.side_effect = BytesIO(raw).read
        opener = Mock(); opener.open.return_value = response
        return opener, response

    def test_outside_policy_cannot_touch_gate_or_opener(self):
        opener, _ = self.response(b'{}'); gate = Mock()
        with self.assertRaises(tr.Refused):
            tr.read_manifest(POLICY, opener, gate, 'test-lane', URL+'?q=wrong')
        self.assertEqual((opener.mock_calls, gate.mock_calls), ([], []))

    def test_bounds_and_request_headers_come_from_policy(self):
        for raw in (b'{}', b'x'*17):
            opener, response = self.response(raw)
            gate = Mock()
            if len(raw) > POLICY.limit:
                with self.assertRaises(tr.Refused):
                    tr.read_manifest(POLICY, opener, gate, 'test-lane', URL)
            else:
                self.assertEqual(tr.read_manifest(POLICY, opener, gate, 'test-lane', URL), raw)
            response.read.assert_called_once_with(17)
            opener.open.assert_called_once()
            req = opener.open.call_args.args[0]
            self.assertEqual((req.full_url, req.get_method(), req.get_header('Accept'),
                              req.get_header('User-agent')), (URL, 'GET', 'application/json', 'test agent'))
            gate.wait.assert_called_once_with('test-lane')
