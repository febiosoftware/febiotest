import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from febiotest.cl import _build_parser
from febiotest.errors import FEBioTestError
from febiotest.user_config import config_command, read_user_config, select_executable
from febiotest.output import write_test_results
from types import SimpleNamespace


class UserConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.path = self.root / 'user' / 'config.toml'
        mock = patch('febiotest.user_config.config_path', return_value=self.path)
        mock.start()
        self.addCleanup(mock.stop)

    def command(self, *args):
        with redirect_stdout(StringIO()) as output:
            config_command(_build_parser().parse_args(['config', *args]))
        return output.getvalue()

    def test_configuration_lifecycle_and_selection(self):
        exe = str(self.root / 'FEBio build' / 'febio.exe')
        self.command('add', 'release', exe)
        self.assertEqual(read_user_config()[1], 'release')
        self.command('add', 'develop', 'dev-command')
        self.assertEqual(read_user_config()[1], 'release')
        self.assertIn('release (default):', self.command('list'))
        self.assertIn(str(self.path), self.command('path'))
        self.assertEqual(select_executable(None), (exe, 'release'))
        self.assertEqual(select_executable('develop'), ('dev-command', 'develop'))
        self.assertEqual(select_executable('direct-command'), ('direct-command', None))
        self.command('remove', 'release')
        self.assertIsNone(read_user_config()[1])
        self.assertIn('No default configuration selected.', self.command('list'))
        with self.assertRaises(FEBioTestError):
            select_executable(None)
        with self.assertRaises(FEBioTestError):
            self.command('default', 'missing')
        self.command('add', 'third', 'third-command')
        self.assertEqual(read_user_config()[1], 'third')
        self.command('default', 'develop')
        self.assertIn('develop (default):', self.command('list'))

    def test_resolution_prefers_name_and_resolves_path_command(self):
        self.command('add', 'release', 'saved-command')
        with patch('febiotest.user_config.shutil.which', return_value=str(self.root / 'bin' / 'febio')):
            self.assertEqual(select_executable('release'), (str(self.root / 'bin' / 'febio'), 'release'))
            self.assertEqual(select_executable('other'), (str(self.root / 'bin' / 'febio'), None))

    def test_invalid_config_is_not_overwritten(self):
        self.path.parent.mkdir()
        self.path.write_text('[febio\n', encoding='utf-8')
        with self.assertRaises(FEBioTestError):
            self.command('add', 'new', 'febio')
        self.assertEqual(self.path.read_text(encoding='utf-8'), '[febio\n')

    def test_result_records_configuration(self):
        settings = SimpleNamespace(executable='febio', febio_configuration='release', arguments=[], statistics=[])
        output = self.root / 'results.json'
        write_test_results(settings, [], output)
        data = json.loads(output.read_text(encoding='utf-8'))
        self.assertEqual(data['febio_configuration'], 'release')
        self.assertEqual(data['febio_executable'], 'febio')
