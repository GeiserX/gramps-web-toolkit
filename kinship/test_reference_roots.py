import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

import gwt_independent as independent


def mention(item, role, *root_ids):
    return dict(item_id=item, role=role, root_ids=list(root_ids))


def assertion(key, typ, *mentions):
    return dict(id=key, type=typ, mentions=list(mentions))


def summarize(*assertions):
    return independent.reference_roots({'schema_version': 1, 'assertions': list(assertions)})


class ReferenceRootsTest(unittest.TestCase):
    def test_three_references_to_one_original_are_not_three_direct_readings(self):
        row = assertion('fixture-identity', 'identity', mention('A', 'refers-to', 'original-z'),
                        mention('B', 'refers-to', 'ORIGINAL-Z'), mention('C', 'refers-to', 'original-z'))
        report = summarize(row)
        self.assertEqual(report['assertions'], [{'index': 1, 'type': 'identity', 'mentions': 3, 'references': 3,
                                               'index_only': 0, 'uncertain': 0, 'linked_roots': 1, 'direct_roots': 0}])
        self.assertTrue(report['review_only'])
        self.assertIsNone(report['genealogical_verdict'])

    def test_originals_and_references_remain_separate_by_assertion(self):
        identity = assertion('identity-review', 'identity', mention('A', 'original-states', 'A'),
                             mention('B', 'original-states', 'B'), mention('C', 'refers-to', 'a', 'B'))
        parentage = assertion('parentage-review', 'parentage', mention('A', 'refers-to', 'B'),
                              mention('C', 'index-only'), mention('D', 'unverified'))
        spelling = assertion('spelling-review', 'spelling', mention('A', 'original-states', 'A'))
        report = summarize(identity, parentage, spelling)
        self.assertEqual([(x['mentions'], x['linked_roots'], x['direct_roots']) for x in report['assertions']],
                         [(3, 2, 2), (3, 1, 0), (1, 1, 1)])
        self.assertEqual(report['assertions'][1]['index_only'], 1)
        self.assertEqual(report['assertions'][1]['uncertain'], 1)
        self.assertIsNone(report['genealogical_verdict'])

    def test_referencing_item_cannot_substitute_for_the_original(self):
        for row in (mention('A', 'original-states', 'B'), mention('A', 'original-states'),
                    mention('A', 'refers-to', 'A'), mention('A', 'refers-to'),
                    mention('A', 'index-only', 'B'), mention('A', 'unverified', 'B'),
                    mention('A', 'refers-to', 'unknown'), mention('A', 'refers-to', 'B', 'b')):
            with self.subTest(row=row), self.assertRaises(ValueError):
                summarize(assertion('h1', 'parentage', row))

    def test_conflicting_assertion_ids_or_duplicate_source_roles_fail(self):
        a = assertion('h1', 'identity', mention('A', 'original-states', 'A'))
        with self.assertRaises(ValueError):
            summarize(a, assertion('H1', 'parentage', mention('B', 'original-states', 'B')))
        with self.assertRaises(ValueError):
            summarize(assertion('h2', 'identity', mention('A', 'original-states', 'A'),
                                mention('a', 'refers-to', 'B')))

    def test_a_reference_chain_or_index_is_not_the_original_root(self):
        for b in (mention('B', 'refers-to', 'C'), mention('B', 'refers-to', 'A'),
                  mention('B', 'index-only'), mention('B', 'unverified')):
            with self.subTest(mention=b), self.assertRaises(ValueError):
                summarize(assertion('h1', 'identity', mention('A', 'refers-to', 'B'), b))

    def test_cli_does_not_expose_keys_or_write_new_file(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'fictional-private-source.json'
            data = {'schema_version': 1, 'assertions': [assertion('fictional-claim', 'identity',
                                                                   mention('fictional-act', 'refers-to', 'fictional-root'))]}
            source.write_text(json.dumps(data), encoding='utf-8')
            before = source.read_bytes(), source.stat().st_ino
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(independent.main(['reference-roots', str(source)]), 0)
            result = json.loads(out.getvalue())
            self.assertEqual(result['assertions'][0]['linked_roots'], 1)
            self.assertNotIn('fictional', out.getvalue() + err.getvalue())
            self.assertEqual((source.read_bytes(), source.stat().st_ino), before)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ['fictional-private-source.json'])

    def test_bad_arguments_and_duplicate_json_have_fixed_diagnostics(self):
        marker = '--fictional-private-marker'
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            with self.assertRaises(SystemExit) as status:
                independent.main(['reference-roots', 'temporary.json', marker])
        self.assertEqual(status.exception.code, 2)
        self.assertEqual(out.getvalue(), '')
        self.assertEqual(err.getvalue(), 'gwt-independent reference-roots: invalid arguments\n')
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'fixture.json'
            p.write_text('{"schema_version": 1, "schema_version": 2, "assertions": []}', encoding='utf-8')
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(independent.main(['reference-roots', str(p)]), 2)
            self.assertEqual(out.getvalue(), '')
            self.assertEqual(err.getvalue(), 'gwt-independent reference-roots: invalid or unreadable input\n')
