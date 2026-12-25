"""The access map keeps the file mode it had when gwt-access rewrites it. Invented archive names."""
import os, stat, unittest

import gwt_access as A
from test_gwt_access import AccessTest


class MapModeTest(unittest.TestCase):
    run_ = AccessTest.run_
    setUp = AccessTest.setUp
    tearDown = AccessTest.tearDown

    def mode(self):
        return stat.S_IMODE(os.stat(self.m).st_mode)

    def test_a_rewritten_map_keeps_the_mode_it_had(self):
        self.assertEqual(self.run_("set", "AD99", "--viewer", "js")[0], 0)
        for wanted in (0o664, 0o640, 0o600):
            with self.subTest(mode=oct(wanted)):
                os.chmod(self.m, wanted)
                self.assertEqual(self.run_("set", "AD98", "--captcha", "no")[0], 0)
                self.assertEqual(self.mode(), wanted)
        self.assertEqual(sorted(A.load(self.m)), ["ad98", "ad99"])

    def test_a_new_map_is_still_written(self):
        self.assertEqual(self.run_("set", "AD99", "--viewer", "js")[0], 0)
        self.assertEqual(list(A.load(self.m)), ["ad99"])
        self.assertEqual(sorted(os.listdir(self.d.name)), ["a.tsv", "a.tsv.lock"])


if __name__ == "__main__":
    unittest.main()
