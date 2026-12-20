from pathlib import Path
from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from check_installed_audit import exercise, selftest_passed


class InstalledAuditTest(unittest.TestCase):
    def test_exact_summary_accepts_only_one_final_success_with_exact_count(self):
        summary = 'OK: 75 planted errors, 0 problem(s)'
        self.assertTrue(selftest_passed(f'ok   clean\n\n{summary}\n', 75))
        for wrong in ('OK: 75 planted errors, 10 problem(s)', 'OK: 74 planted errors, 0 problem(s)',
                      'FAIL: 75 planted errors, 0 problem(s)', 'unrelated 0 problem(s)',
                      summary + '\n' + summary, summary + '\nother output',
                      'FAIL planted compare\n' + summary, summary + ' (partial)'):
            with self.subTest(wrong=wrong):
                self.assertFalse(selftest_passed(wrong, 75))

    def test_subprocess_exit_zero_cannot_mask_positive_problem_count(self):
        false_green = CompletedProcess([], 0, 'OK: 75 planted errors, 10 problem(s)\n', '')
        with patch('check_installed_audit.subprocess.run', return_value=false_green):
            result = exercise(Path('/fixture'), {'synthetic'}, [(None, 'synthetic', '', False)] * 75)
        self.assertEqual(result['functional_checks'][0]['outcome'], 'fail')
