"""gwt-hipotesis on a dump whose event types are objects, not plain text. Every name here is invented."""
import copy, json, os, tempfile, unittest
from test_gwt_hipotesis import DUMP, run


class ObjectShapedEventType(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def listar(self, dump):
        path = os.path.join(self.dir, 'dump.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump(dump, fh)
        return run(['listar', '--dump', path])

    def test_the_year_of_an_event_whose_type_is_an_object_is_still_listed(self):
        dump = copy.deepcopy(DUMP)
        dump['objects']['events'][0]['type'] = {'_class': 'EventType', 'string': 'Birth'}
        code, out, _ = self.listar(dump)
        self.assertEqual(code, 0)
        self.assertIn('I9001\tTibo Arnal (1704)', out)
        self.assertEqual(out, self.listar(DUMP)[1])

    def test_an_event_of_another_type_gives_no_year_in_either_shape(self):
        for kind in ('Census', {'string': 'Census'}, {'string': None}, None):
            with self.subTest(kind=kind):
                dump = copy.deepcopy(DUMP)
                dump['objects']['events'][0]['type'] = kind
                out = self.listar(dump)[1]
                self.assertIn('I9001\tTibo Arnal', out)
                self.assertNotIn('1704)', out)


if __name__ == '__main__':
    unittest.main()
