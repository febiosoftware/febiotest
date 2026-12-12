import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.output import write_json, write_test_results
from febiotest.baseline import load_gold_standard
from febiotest.statistics import _apply_file_pattern
from febiotest.types import Case


class OutputTests(unittest.TestCase):
    def test_saved_pattern_remains_as_configured_after_collection(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'output.txt'
            source.write_text('Iterations: 42', encoding='utf-8')
            rule = {'name': 'iterations', 'rule': 'file_pattern', 'source': 'output.txt',
                    'pattern': r'Iterations:\s*(?VALUE)', 'type': 'integer'}
            settings = SimpleNamespace(executable='febio', arguments=[], statistics=[rule])
            results = _apply_file_pattern(source, rule)
            path = root / 'results.json'
            write_test_results(settings, [(Case(root / 'a.feb', 'a.feb'), results)], path)
            saved = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(saved['statistics'][0]['pattern'], r'Iterations:\s*(?VALUE)')
            self.assertEqual(saved['cases'][0]['results'], [42])

    def test_json_create_overwrite_and_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'results.json'
            write_json(path, {'old': 1}, False)
            with self.assertRaises(FileExistsError):
                write_json(path, {'new': 2}, False)
            self.assertEqual(json.loads(path.read_text()), {'old': 1})
            case = Case(Path(directory) / 'a.feb', 'a.feb', 'mechanics')
            settings = SimpleNamespace(executable='febio', arguments=['-silent'], statistics=[
                {'name': 'value', 'rule': 'file_pattern', 'source': '{log}', 'pattern': '(?VALUE)', 'type': 'integer', 'occurrence': 'last'},
                {'name': 'missing', 'rule': 'file_size', 'source': 'output.dat', 'fail_on_difference': False}])
            write_test_results(settings, [(case, {'value': 3, 'febio_exit_code': 0, 'collection_error': 'missing'})], path, True)
            data = json.loads(path.read_text())
            self.assertIn('"results": [3, null]', path.read_text())
            self.assertEqual(data['format_version'], 1)
            self.assertTrue(data['created_at'])
            self.assertEqual(data['febio_executable'], 'febio')
            self.assertEqual(data['febio_arguments'], ['-silent'])
            self.assertEqual(data['statistics'], [
                {**settings.statistics[0], 'fail_on_difference': True}, settings.statistics[1]])
            self.assertEqual(data['cases'], [{'input': 'a.feb', 'category': 'mechanics', 'results': [3, None], 'febio_exit_code': 0, 'collection_error': 'missing'}])
            loaded = load_gold_standard(path, Path(directory))
            self.assertEqual(loaded[case.path.resolve()]['results'], {'value': 3, 'febio_exit_code': 0, 'collection_error': 'missing'})
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_failed_overwrite_preserves_original_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'results.json'
            path.write_text('original')
            for failure in ('serialize', 'replace'):
                with self.subTest(failure=failure):
                    with patch('febiotest.output.os.replace', side_effect=OSError('replace failed')):
                        with self.assertRaises((TypeError, OSError)):
                            write_json(path, {'value': object() if failure == 'serialize' else 1}, True)
                    self.assertEqual(path.read_text(), 'original')
                    self.assertEqual(list(Path(directory).iterdir()), [path])

