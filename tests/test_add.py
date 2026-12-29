import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from febiotest.add import add_cases
from febiotest.cl import _build_parser
from febiotest.errors import FEBioTestError


class AddTests(unittest.TestCase):
    def test_parser_requires_options(self):
        parser = _build_parser()
        args = parser.parse_args(['add', 'suite.toml', '--glob', '*.feb', '--category', 'plasticity'])
        self.assertEqual((args.config, args.glob, args.category), (Path('suite.toml'), '*.feb', 'plasticity'))
        with self.assertRaises(SystemExit):
            parser.parse_args(['add', 'suite.toml'])

    def test_add_preserves_content_and_skips_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            (root / 'two.feb').touch()
            (root / 'configs').mkdir()
            suite = root / 'configs' / 'suite.toml'
            suite.write_text('# keep\n[[cases]]\ncategory = "plasticity"\nfiles = [{ input = "../one.feb" }]\n', encoding='utf-8')
            with patch('pathlib.Path.cwd', return_value=root):
                add_cases(suite, '*.feb', 'plasticity')
                add_cases(suite, '*.feb', 'plasticity')
            text = suite.read_text(encoding='utf-8')
            self.assertIn('# keep', text)
            self.assertIn('files = [\n    { input = "../one.feb" },\n    { input = "../two.feb" },\n]', text)
            self.assertEqual([x['input'] for x in tomllib.loads(text)['cases'][0]['files']], ['../one.feb', '../two.feb'])

    def test_new_category_and_errors_leave_suite_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            suite = root / 'suite.toml'
            suite.write_text('[[cases]]\ncategory = "old"\nfiles = []\n', encoding='utf-8')
            with patch('pathlib.Path.cwd', return_value=root):
                add_cases(suite, '*.feb', 'new')
                before = suite.read_text(encoding='utf-8')
                self.assertEqual(tomllib.loads(before)['cases'][1]['category'], 'new')
                for pattern, category in [('*.missing', 'new'), ('*.feb', ''), ('*.feb', 'old')]:
                    with self.assertRaises(FEBioTestError):
                        add_cases(suite, pattern, category)
                    self.assertEqual(suite.read_text(encoding='utf-8'), before)
                suite.write_text('invalid = [', encoding='utf-8')
                with self.assertRaises(FEBioTestError):
                    add_cases(suite, '*.feb', 'new')
                self.assertEqual(suite.read_text(encoding='utf-8'), 'invalid = [')
