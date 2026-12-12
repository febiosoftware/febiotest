import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from febiotest import __main__


class SavedComparisonTests(unittest.TestCase):
    def test_hash_normalization_difference_with_matching_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual, baseline = root / 'results.json', root / 'gold.json'
            digest = 'a' * 64
            def save(path, normalize, failing=True):
                rule = {'name': 'hash', 'rule': 'file_hash', 'source': 'out.txt',
                        'normalize': normalize, 'fail_on_difference': failing}
                path.write_text(json.dumps({'format_version': 1, 'statistics': [rule],
                                            'cases': [{'input': 'a.feb', 'results': [digest]}]}))
            save(actual, True)
            save(baseline, False)
            with patch('sys.argv', ['febiotest', 'print', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(__main__.main(), 0)
            self.assertIn('fail', output.getvalue())
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 1)
            report = (root / 'results.comparison.txt').read_text(encoding='utf-8')
            self.assertIn('normalize=False', report)
            self.assertIn('normalize=True', report)
            self.assertEqual(report.count(digest), 2)
            save(actual, True, failing=False)
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 0)
            save(baseline, True)
            with patch('sys.argv', ['febiotest', 'print', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(__main__.main(), 0)
            self.assertIn('pass', output.getvalue())

    def test_hash_results_print_and_report_complete_digests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual, baseline = root / 'results.json', root / 'gold.json'
            rules = [{'name': 'hash', 'rule': 'file_hash', 'source': 'out.txt',
                      'normalize': True, 'fail_on_difference': True}]
            for path, digest in ((actual, 'a' * 64), (baseline, 'b' * 64)):
                path.write_text(json.dumps({'format_version': 1, 'statistics': rules,
                                            'cases': [{'input': 'a.feb', 'results': [digest]}]}))
            with patch('sys.argv', ['febiotest', 'print', str(actual)]), redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(__main__.main(), 0)
            self.assertIn('aaaaaa', output.getvalue())
            self.assertNotIn('a' * 64, output.getvalue())
            with patch('sys.argv', ['febiotest', 'print', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(__main__.main(), 0)
            self.assertIn('fail', output.getvalue())
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 1)
            report = (root / 'results.comparison.txt').read_text(encoding='utf-8')
            self.assertIn('a' * 64, report)
            self.assertIn('b' * 64, report)

    def test_report_policies_missing_cases_and_result_based_path(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual = root / 'suite.results.json'
            baseline_dir = root / 'reference'
            baseline_dir.mkdir()
            baseline = baseline_dir / 'gold.json'
            rules = [{'name': 'value', 'rule': 'file_size', 'fail_on_difference': True},
                     {'name': 'runtime', 'rule': 'process_runtime', 'fail_on_difference': False}]
            actual.write_text(json.dumps({'format_version': 1, 'statistics': rules, 'cases': [
                {'input': 'a.feb', 'results': [2, 7]}, {'input': 'new.feb', 'results': [1, 2]}]}))
            baseline.write_text(json.dumps({'format_version': 1, 'statistics': rules[::-1], 'cases': [
                {'input': 'a.feb', 'results': [3, 1]}, {'input': 'missing.feb', 'results': [2, 1]}]}))
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 1)
            report = (root / 'suite.comparison.txt').read_text(encoding='utf-8')
            self.assertIn('a.feb: value: expected 1; actual 2', report)
            self.assertIn('new.feb: no gold standard case', report)
            self.assertIn('missing.feb: missing from current suite', report)
            self.assertNotIn('runtime', report)
            self.assertEqual(list(baseline_dir.iterdir()), [baseline])

    def test_matches_nonfailing_differences_and_execution_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual, baseline = root / 'results.json', root / 'gold.json'
            rules = [{'name': 'runtime', 'rule': 'process_runtime', 'fail_on_difference': False}]
            def save(path, value, **fields):
                path.write_text(json.dumps({'format_version': 1, 'statistics': rules, 'cases': [
                    {'input': 'a.feb', 'results': [value], **fields}]}))
            save(baseline, 1, febio_exit_code=0)
            save(actual, 2, febio_exit_code=0)
            argv = ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]
            with patch('sys.argv', argv), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 0)
            report = root / 'results.comparison.txt'
            self.assertEqual(report.read_text(), 'No failure-criterion differences.\n')
            save(actual, 2, febio_exit_code=0, launch_error='failed')
            with patch('sys.argv', argv), redirect_stdout(StringIO()):
                self.assertEqual(__main__.main(), 1)

    def test_rejects_report_overwriting_input_and_bad_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual, baseline = root / 'results.json', root / 'results.comparison.txt'
            actual.write_text('{}')
            baseline.write_text('preserve')
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(baseline)]), redirect_stderr(StringIO()):
                self.assertEqual(__main__.main(), 1)
            self.assertEqual(baseline.read_text(), 'preserve')
            with patch('sys.argv', ['febiotest', 'compare', str(actual), '--baseline', str(root / 'gold.json')]), redirect_stderr(StringIO()) as error:
                self.assertEqual(__main__.main(), 1)
            self.assertNotIn('Traceback', error.getvalue())
