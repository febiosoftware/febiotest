import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.output import write_json, write_test_results
from febiotest.baseline import load_gold_standard
from febiotest.types import Case


class OutputTests(unittest.TestCase):
    def test_json_create_overwrite_and_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'results.json'
            write_json(path, {'old': 1}, False)
            with self.assertRaises(FileExistsError):
                write_json(path, {'new': 2}, False)
            self.assertEqual(json.loads(path.read_text()), {'old': 1})
            case = Case(Path(directory) / 'a.feb', 'a.feb', 'mechanics')
            settings = SimpleNamespace(executable='febio', arguments=['-silent'], statistics=[{'name': 'value'}, {'name': 'missing', 'fail_on_difference': False}])
            write_test_results(settings, [(case, {'value': 3, 'febio_exit_code': 0, 'collection_error': 'missing'})], path, True)
            data = json.loads(path.read_text())
            self.assertIn('"results": [3, null]', path.read_text())
            self.assertEqual(data['format_version'], 1)
            self.assertTrue(data['created_at'])
            self.assertEqual(data['febio_executable'], 'febio')
            self.assertEqual(data['febio_arguments'], ['-silent'])
            self.assertEqual(data['statistics'], [{'name': 'value', 'fail_on_difference': True}, {'name': 'missing', 'fail_on_difference': False}])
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

