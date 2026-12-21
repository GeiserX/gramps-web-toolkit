import contextlib
import hashlib
import io
import json
import struct
import zlib
from pathlib import Path
import tempfile
import unittest

import gwt_act_packet as packet


def png(color):
    """A valid 1x1 grayscale PNG drawn entirely from synthetic bytes."""
    def chunk(kind, data):
        return (struct.pack('>I', len(data)) + kind + data
                + struct.pack('>I', zlib.crc32(kind + data)))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', 1, 1, 8, 0, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(bytes((0, color)))) + chunk(b'IEND', b''))


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'evidence'
        self.root.mkdir()
        self.original = self.root / 'original.png'
        self.crop = self.root / 'crop.png'
        self.original.write_bytes(png(28))
        self.crop.write_bytes(png(110))
        self.manifest = self.base / 'packet.json'
        self.report = self.base / 'receiver.json'
        self.fields = dict(person='Exemple1', date='1850', type='baptism', image='original.png', crop='crop.png',
                           reading_1='No actual names', reader_1='invented-1', reading_2='No actual names',
                           reader_2='invented-2', folio='004v')
        self.make_manifest()

    def make_manifest(self):
        existing_tsv = self.base / 'input.tsv'
        existing_tsv.write_text('\t'.join(self.fields) + '\n' + '\t'.join(self.fields.values()) + '\n',
                                encoding='utf-8')
        records, errors = packet.build(existing_tsv, self.root)
        self.assertFalse(errors)
        self.manifest.write_text(packet.render_json(records), encoding='utf-8')

    def declare(self, **overrides):
        observed = dict(packet_sha256=hashlib.sha256(self.manifest.read_bytes()).hexdigest(), act_index=1,
                        observed_folio='004v', opened_original=True, opened_crop=True, crop_checked=True)
        self.report.write_text(json.dumps({**observed, **overrides}), encoding='utf-8')

    def run_cli(self, *extra):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            try:
                rc = packet.main(['verify-handoff', str(self.manifest), '--root', str(self.root),
                                  '--receiver', str(self.report), *extra])
            except SystemExit as error:
                rc = error.code
        return rc, out.getvalue().strip(), err.getvalue().strip()

    def test_same_bytes_and_exact_observed_folio_confirm_reopen_only(self):
        self.declare()
        before = {p: p.read_bytes() for p in (self.manifest, self.report, self.original, self.crop)}
        self.assertEqual(self.run_cli(), (0, 'reopen_confirmed', ''))
        self.assertEqual({p: p.read_bytes() for p in before}, before)
        doc = json.loads(before[self.manifest])
        self.assertEqual(doc['acts'][0]['status'], 'pending_review')
        self.assertEqual(doc['auto_verified'], 0)

    def test_both_opened_and_literal_folio_are_required(self):
        for key in ('opened_original', 'opened_crop', 'crop_checked'):
            with self.subTest(key=key):
                self.declare(**{key: False})
                self.assertEqual(self.run_cli(), (1, 'reopen_unconfirmed', ''))
                self.declare(**{key: 1})
                self.assertEqual(self.run_cli(), (2, '', 'handoff: invalid or unreadable input'))
        self.declare(observed_folio='4v')
        self.assertEqual(self.run_cli(), (1, 'folio_mismatch', ''))
        self.fields.pop('folio')
        self.make_manifest()
        self.declare()
        self.assertEqual(self.run_cli(), (1, 'folio_unrecorded', ''))

    def test_each_byte_stream_is_checked_and_missing_stays_pending(self):
        self.declare()
        for path in (self.original, self.crop):
            with self.subTest(path=path.name):
                data = path.read_bytes()
                path.write_bytes(data + b' synthetic change')
                self.assertEqual(self.run_cli(), (1, 'evidence_changed', ''))
                path.unlink()
                self.assertEqual(self.run_cli(), (1, 'evidence_unavailable', ''))
                path.write_bytes(data)

    def test_exact_packet_and_explicit_act_must_be_selected(self):
        self.declare(act_index=2)
        self.assertEqual(self.run_cli(), (1, 'act_missing', ''))
        self.declare()
        self.manifest.write_bytes(self.manifest.read_bytes() + b' ')
        self.assertEqual(self.run_cli(), (1, 'packet_changed', ''))

    def test_repeated_or_ambiguous_receiver_input_is_refused_without_echo(self):
        self.declare()
        before = self.report.read_text(encoding='utf-8')
        payloads = [before[:-1] + ', "observed_folio": "invented-other-label"}', '[1]',
                    '{"foo":NaN}', ' ' * 5000]
        for payload in payloads:
            with self.subTest(payload=payload[:80]):
                self.report.write_text(payload, encoding='utf-8')
                self.assertEqual(self.run_cli(), (2, '', 'handoff: invalid or unreadable input'))

    def test_wrong_format_or_incompatible_signature_stays_pending(self):
        for path in (self.original, self.crop):
            with self.subTest(path=path.name):
                old = path.read_bytes()
                path.write_bytes(b'invented plain text, not an image')
                self.make_manifest()
                self.declare()
                self.assertEqual(self.run_cli(), (1, 'evidence_format_unconfirmed', ''))
                path.write_bytes(old)
        jpg_name = self.root / 'wrong-extension.jpg'
        jpg_name.write_bytes(self.crop.read_bytes())
        self.fields['crop'] = jpg_name.name
        self.make_manifest()
        self.declare()
        self.assertEqual(self.run_cli(), (1, 'evidence_format_unconfirmed', ''))

    def test_argument_error_does_not_echo_supplied_text(self):
        self.declare()
        self.assertEqual(self.run_cli('--invented-flag-local-label'), (2, '', 'handoff: invalid arguments'))

    def test_the_same_bytes_do_not_count_as_a_crop(self):
        self.crop.write_bytes(self.original.read_bytes())
        self.make_manifest()
        self.declare()
        self.assertEqual(self.run_cli(), (1, 'evidence_not_distinct', ''))
