"""The kinship readers take a dump by plural keys (gwt-check) and by Gramps class (a gwt-apply snapshot, or what a
server filter writes from one). Invented data."""
import gzip, json, os, tempfile, unittest
import gwt_collapse as C
import gwt_siblings as S

PEOPLE = [{'handle': 'h1', 'gramps_id': 'I1', 'event_ref_list': [], 'family_list': [], 'parent_family_list': []}]
FAMILIES = [{'handle': 'f1', 'child_ref_list': []}]
EVENTS = [{'handle': 'e1', 'type': 'Birth'}]

def write(objects, gz=False, wrapper=True):
    data = {'objects': objects} if wrapper else objects
    raw = json.dumps(data).encode()
    fh = tempfile.NamedTemporaryFile(suffix='.json.gz' if gz else '.json', delete=False)
    fh.write(gzip.compress(raw) if gz else raw)
    fh.close()
    return fh.name

PLURAL = {'people': PEOPLE, 'families': FAMILIES, 'events': EVENTS}
CLASSES = {'Person': PEOPLE, 'Family': FAMILIES, 'Event': EVENTS}

class Formats(unittest.TestCase):
    def check(self, fn):
        for objects in (PLURAL, CLASSES):
            for gz in (False, True):
                path = write(objects, gz)
                try:
                    got = fn(path)
                finally:
                    os.unlink(path)
                self.assertEqual([p['gramps_id'] for p in got['people']], ['I1'])
                self.assertEqual([e['handle'] for e in got['events']], ['e1'])

    def test_collapse_load_reads_both_formats(self):
        self.check(C.load)
    def test_siblings_load_dump_reads_both_formats(self):
        self.check(S.load_dump)
    def test_plural_keys_win_when_both_are_present(self):
        both = {'people': PEOPLE, 'Person': [{'handle': 'x', 'gramps_id': 'I9'}], 'families': FAMILIES}
        self.assertEqual(C.by_plural(both)['people'][0]['gramps_id'], 'I1')
    def test_invalid_rows_and_truncated_gzip_are_bad_dumps(self):
        for objects in ({'people': [None]}, {'people': PEOPLE, 'events': [{}]}):
            path = write(objects)
            self.addCleanup(os.unlink, path)
            with self.assertRaises(ValueError):
                S.load_dump(path)
        path = write(PLURAL, gz=True)
        self.addCleanup(os.unlink, path)
        with open(path, 'r+b') as fh:
            fh.truncate(12)
        with self.assertRaises(ValueError):
            S.load_dump(path)

    def test_a_file_with_neither_is_refused(self):
        path = write({'Place': []})
        try:
            with self.assertRaises(ValueError):
                C.load(path)
            with self.assertRaises(ValueError):
                S.load_dump(path)
        finally:
            os.unlink(path)

if __name__ == '__main__':
    unittest.main()
