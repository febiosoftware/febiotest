import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest.mock import patch

from febiotest.create import create_config
from febiotest.errors import FEBioTestError
from febiotest.cl import _build_parser


class CreateTests(unittest.TestCase):
    def test_parser_requires_output_and_defaults_glob(self):
        args = _build_parser().parse_args(['create', 'suite.toml'])
        self.assertEqual(args.output, Path('suite.toml'))
        self.assertEqual(args.glob, '*.feb')
        self.assertFalse(args.overwrite)
        self.assertIsNone(args.template)
        self.assertEqual(_build_parser().parse_args(['create', 'suite.toml', '--template', 'custom.toml']).template, 'custom.toml')
        self.assertTrue(_build_parser().parse_args(['create', 'suite.toml', '--overwrite']).overwrite)

    def test_create_selects_files_and_resolves_relative_to_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'co one.feb').touch()
            (root / 'other.feb').touch()
            (root / 'configs').mkdir()
            with patch('pathlib.Path.cwd', return_value=root):
                create_config(root / 'configs' / 'suite.toml', 'co*.feb')
            with (root / 'configs' / 'suite.toml').open('rb') as stream:
                config = tomllib.load(stream)
            self.assertIn('{ input = "../co one.feb" }', (root / 'configs' / 'suite.toml').read_text(encoding='utf-8'))
            self.assertEqual(set(config), {'cases'})
            self.assertEqual(config['cases'], [{'category': 'suite', 'files': [
                {'input': '../co one.feb'}]}])

    def test_default_template_is_selected_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            output = root / 'suite.toml'
            with patch('pathlib.Path.cwd', return_value=root):
                create_config(output, '*.feb', template='default')
            with output.open('rb') as stream:
                config = tomllib.load(stream)
            self.assertTrue(config['statistics'])
            self.assertEqual(config['cases'][0]['files'], [{'input': 'one.feb'}])

    def test_custom_template_preserves_settings_and_replaces_all_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            template = root / 'custom.toml'
            template.write_text('# Keep this comment\n[environment]\nOMP_NUM_THREADS = 4\n'
                                '[[cases]]\ncategory = "old"\nfiles = []\n'
                                '[[cases]]\ncategory = "other"\nfiles = []\n'
                                '[[statistics]]\nname = "runtime"\nrule = "process_runtime"\n', encoding='utf-8')
            output = root / 'suite.toml'
            with patch('pathlib.Path.cwd', return_value=root):
                create_config(output, '*.feb', template=str(template))
            content = output.read_text(encoding='utf-8')
            config = tomllib.loads(content)
            self.assertIn('# Keep this comment', content)
            self.assertEqual(config['environment']['OMP_NUM_THREADS'], 4)
            self.assertEqual(config['statistics'][0]['rule'], 'process_runtime')
            self.assertEqual(config['cases'], [{'category': 'suite', 'files': [{'input': 'one.feb'}]}])

    def test_bad_template_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            template = root / 'bad.toml'
            template.write_text('invalid = [', encoding='utf-8')
            output = root / 'suite.toml'
            output.write_text('existing', encoding='utf-8')
            with patch('pathlib.Path.cwd', return_value=root):
                for name in (str(template), 'nonexistent_builtin'):
                    with self.subTest(name=name), self.assertRaises(FEBioTestError):
                        create_config(output, '*.feb', overwrite=True, template=name)
            self.assertEqual(output.read_text(encoding='utf-8'), 'existing')

    def test_create_rejects_febio_option(self):
        with self.assertRaises(SystemExit):
            _build_parser().parse_args(['create', 'suite.toml', '--febio', 'febio4'])

    def test_no_matches_and_existing_output_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'suite.toml'
            output.write_text('existing', encoding='utf-8')
            with patch('pathlib.Path.cwd', return_value=root):
                with self.assertRaises(FEBioTestError):
                    create_config(output, '*.feb')
                (root / 'one.feb').touch()
                with self.assertRaises(FEBioTestError):
                    create_config(output, '*.feb')
            self.assertEqual(output.read_text(encoding='utf-8'), 'existing')

    def test_overwrite_replaces_existing_output_after_matching(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output = root / 'suite.toml'
            output.write_text('existing', encoding='utf-8')
            with patch('pathlib.Path.cwd', return_value=root):
                with self.assertRaises(FEBioTestError):
                    create_config(output, '*.feb', overwrite=True)
                self.assertEqual(output.read_text(encoding='utf-8'), 'existing')
                (root / 'one.feb').touch()
                create_config(output, '*.feb', overwrite=True)
            with output.open('rb') as stream:
                self.assertEqual(tomllib.load(stream)['cases'][0]['files'], [{'input': 'one.feb'}])
