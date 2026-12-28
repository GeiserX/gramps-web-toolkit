"""Two tracked paths that differ only in case leave a fresh clone modified on a case-insensitive disk."""
import subprocess
import unittest
from collections import Counter
from pathlib import Path


class CasePaths(unittest.TestCase):
    def test_no_two_tracked_paths_differ_only_in_case(self):
        root = Path(__file__).resolve().parents[1]
        listed = subprocess.run(['git', 'ls-files', '-z'], cwd=root, capture_output=True)
        if listed.returncode:
            self.skipTest('not a git checkout')
        paths = listed.stdout
        seen = Counter(p.lower() for p in paths.decode().split('\0') if p)
        self.assertEqual([p for p, n in seen.items() if n > 1], [])


if __name__ == '__main__':
    unittest.main()
