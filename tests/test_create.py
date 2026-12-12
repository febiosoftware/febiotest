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
        self.assertIsNone(args.febio)
        self.assertEqual(_build_parser().parse_args(['create', 'suite.toml', '--febio', 'febio4']).febio, 'febio4')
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
            self.assertEqual(config['febio']['executable'], '')
            self.assertIn('# Set the path to the FEBio executable.', (root / 'configs' / 'suite.toml').read_text(encoding='utf-8'))
            self.assertEqual(config['cases'], [{'category': 'suite', 'files': [
                {'input': '../co one.feb'}]}])

    def test_febio_executable_is_written_without_comment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'one.feb').touch()
            output = root / 'suite.toml'
            executable = r'C:\Program Files\FEBio\febio.exe'
            with patch('pathlib.Path.cwd', return_value=root):
                create_config(output, '*.feb', febio=executable)
            content = output.read_text(encoding='utf-8')
            self.assertEqual(tomllib.loads(content)['febio']['executable'], executable)
            self.assertNotIn('# Set the path', content)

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
