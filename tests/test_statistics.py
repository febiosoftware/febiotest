import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.statistics import _collect_results, _snapshot_files
from febiotest.types import Case


class StatisticsTests(unittest.TestCase):
    def test_runtime_and_independent_invalid_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'out.txt'
            path.write_text('value: 1', encoding='utf-8')
            case = Case(root / 'a.feb', 'a.feb', log=root / 'a.log')
            settings = SimpleNamespace(config_dir=root, statistics=[
                {'name': 'runtime', 'rule': 'process_runtime'},
                {'name': 'unknown', 'rule': 'unknown'},
                {'name': 'badtype', 'rule': 'file_pattern', 'source': 'out.txt',
                 'pattern': 'value: (?VALUE)', 'type': 'unsupported'},
            ])
            with redirect_stderr(StringIO()):
                results, success = _collect_results(settings, case, 0, 1.236, {path: None})
            self.assertFalse(success)
            self.assertEqual(results['runtime'], 1.24)
            self.assertIn('Unsupported statistic rule', results['collection_error'])
            self.assertIn('unsupported type', results['collection_error'])

    def test_missing_and_inaccessible_snapshot_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            case = Case(root / 'a.feb', 'a.feb', log=root / 'a.log')
            settings = SimpleNamespace(config_dir=root, statistics=[{'name': 'size', 'rule': 'file_size', 'source': 'out.txt'}])
            path = root / 'out.txt'
            with patch.object(Path, 'stat', side_effect=PermissionError('denied')):
                snapshot = _snapshot_files(settings, case)
            self.assertIsInstance(snapshot[path], PermissionError)
            for previous, message in (({}, 'No prior file metadata'), (snapshot, 'Unable to inspect file before run')):
                with self.subTest(message=message), redirect_stderr(StringIO()):
                    results, success = _collect_results(settings, case, 0, 0, previous)
                self.assertFalse(success)
                self.assertIn(message, results['collection_error'])
