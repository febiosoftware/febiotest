import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from febiotest import __main__
from febiotest.render import print_results


class PrintResultsTests(unittest.TestCase):
    def test_saved_launch_failure_and_missing_exit_code(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'results.json'
            path.write_text(json.dumps({'format_version': 1, 'statistics': [], 'cases': [
                {'input': 'failed.feb', 'results': [], 'febio_exit_code': None, 'launch_error': 'failed to launch'},
                {'input': 'missing.feb', 'results': []}]}), encoding='utf-8')
            with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(print_results(path), 0)
            rows = [line.split('|') for line in output.getvalue().splitlines() if '|' in line]
            self.assertEqual([(row[0].strip(), row[1].strip()) for row in rows[2:]],
                             [('failed', 'fail'), ('missing', 'N/A')])

    def test_print_and_baseline_by_identifier_and_statistic_name(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'other').mkdir()
            actual = root / 'results.json'
            baseline = root / 'other' / 'baseline.json'
            actual.write_text(json.dumps({'format_version': 1, 'statistics': [
                {'name': 'iterations', 'rule': 'file_size', 'fail_on_difference': True},
                {'name': 'runtime', 'rule': 'process_runtime', 'fail_on_difference': False}], 'cases': [
                {'input': 'models/a.feb', 'results': [7, 2.5]},
                {'input': 'models/b.feb', 'results': [None, 1.0]}]}), encoding='utf-8')
            baseline.write_text(json.dumps({'format_version': 1, 'statistics': [
                {'name': 'runtime', 'rule': 'process_runtime', 'fail_on_difference': False},
                {'name': 'iterations', 'rule': 'file_size', 'fail_on_difference': True}], 'cases': [
                {'input': 'models/a.feb', 'results': [1.5, 5]}]}), encoding='utf-8')
            output = StringIO()
            with redirect_stdout(output), redirect_stderr(StringIO()):
                self.assertEqual(print_results(actual), 0)
            self.assertIn('runtime*', output.getvalue())
            self.assertIn('N/A', output.getvalue())
            self.assertNotIn('7(+2)', output.getvalue())
            output = StringIO()
            with redirect_stdout(output), redirect_stderr(StringIO()):
                self.assertEqual(print_results(actual, baseline), 0)
            self.assertIn('7(+2)', output.getvalue())
            self.assertIn('2.50 (1.50)', output.getvalue())
            self.assertIn('1.00 (N/A)', output.getvalue())
            self.assertEqual(sorted(p.name for p in root.iterdir()), ['other', 'results.json'])

    def test_command_reports_invalid_file_without_traceback(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bad.json'
            path.write_text('{"format_version": 1, "statistics": [{"name": "value"}], "cases": []}', encoding='utf-8')
            error = StringIO()
            with patch('sys.argv', ['febiotest', 'print', str(path)]), redirect_stderr(error):
                self.assertEqual(__main__.main(), 1)
            self.assertIn('Invalid statistics', error.getvalue())
            self.assertNotIn('Traceback', error.getvalue())

    def test_empty_results_prints_header(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'empty.json'
            path.write_text('{"format_version": 1, "statistics": [], "cases": []}', encoding='utf-8')
            with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(print_results(path), 0)
            self.assertIn('File', output.getvalue())

    def test_filter_selects_matching_input_filenames(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'results.json'
            path.write_text(json.dumps({'format_version': 1, 'statistics': [], 'cases': [
                {'input': 'chem/first.feb', 'results': []},
                {'input': 'mechanics/second.feb', 'results': []}]}), encoding='utf-8')
            with redirect_stdout(StringIO()) as output, redirect_stderr(StringIO()):
                self.assertEqual(print_results(path, filter='first\\.feb$'), 0)
            self.assertIn('first', output.getvalue())
            self.assertNotIn('second', output.getvalue())
