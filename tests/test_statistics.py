import hashlib
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.statistics import _collect_results, _snapshot_files, _file_hash
from febiotest.output import write_test_results
from febiotest.types import Case


class StatisticsTests(unittest.TestCase):
    def test_file_hash_normalization_and_chunk_boundary(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'out.txt'
            data = b'a' * 65535 + b'\r\nb\r\nc\rd\n'
            path.write_bytes(data)
            self.assertEqual(_file_hash(path, False), hashlib.sha256(data).hexdigest())
            self.assertEqual(_file_hash(path, True), hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest())
            path.write_bytes(data.replace(b'\r\n', b'\n'))
            self.assertEqual(_file_hash(path, True), hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest())

    def test_collect_hash_and_reject_stale_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'out.txt'
            case = Case(root / 'a.feb', 'a.feb', log=root / 'a.log')
            settings = SimpleNamespace(config_dir=root, statistics=[
                {'name': 'hash', 'rule': 'file_hash', 'source': 'out.txt', 'normalize': True}])
            snapshot = _snapshot_files(settings, case)
            path.write_bytes(b'a\r\nb')
            results, success = _collect_results(settings, case, 0, 0, snapshot)
            self.assertTrue(success)
            self.assertEqual(results['hash'], hashlib.sha256(b'a\nb').hexdigest())
            settings.executable, settings.arguments = 'febio', []
            results_path = root / 'results.json'
            write_test_results(settings, [(case, results)], results_path)
            saved = json.loads(results_path.read_text(encoding='utf-8'))
            self.assertEqual(saved['cases'][0]['results'], [hashlib.sha256(b'a\nb').hexdigest()])
            self.assertTrue(saved['statistics'][0]['normalize'])
            with redirect_stderr(StringIO()):
                results, success = _collect_results(settings, case, 0, 0, _snapshot_files(settings, case))
            self.assertFalse(success)
            self.assertIn('File was not updated', results['collection_error'])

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
