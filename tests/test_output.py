import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.output import write_json, write_test_results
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
            settings = SimpleNamespace(executable='febio', arguments=['-silent'])
            write_test_results(settings, [(case, {'value': 3})], path, True)
            data = json.loads(path.read_text())
            self.assertEqual(data['format_version'], 1)
            self.assertTrue(data['created_at'])
            self.assertEqual(data['febio_executable'], 'febio')
            self.assertEqual(data['febio_arguments'], ['-silent'])
            self.assertEqual(data['cases'], [{'input': 'a.feb', 'category': 'mechanics', 'results': {'value': 3}}])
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

