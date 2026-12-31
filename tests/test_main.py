import unittest
from contextlib import redirect_stderr
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from febiotest import __main__
from febiotest.errors import FEBioTestError


class MainTests(unittest.TestCase):
    def test_create_passes_options_to_generator(self):
        args = SimpleNamespace(command='create', output='suite.toml', glob='*.feb', overwrite=False, template='custom.toml')
        with patch('febiotest.__main__.process_cl_args', return_value=args), patch('febiotest.__main__.create_config', return_value=0) as create:
            self.assertEqual(__main__.main(), 0)
            create.assert_called_once_with('suite.toml', '*.feb', False, 'custom.toml')

    def test_main_success_and_expected_error(self):
        args = SimpleNamespace(command='run', parallel=3, recover=True, force_color=True)
        with patch('febiotest.__main__.process_cl_args', return_value=args), patch('febiotest.__main__.load_config', return_value='settings') as load, patch('febiotest.__main__.run_test_suite', return_value=0) as run:
            self.assertEqual(__main__.main(), 0)
            load.assert_called_once_with(args)
            run.assert_called_once_with('settings', 3, True, True)
        with patch('febiotest.__main__.process_cl_args', side_effect=FEBioTestError('bad config')), redirect_stderr(StringIO()) as error:
            self.assertEqual(__main__.main(), 1)
            self.assertIn('bad config', error.getvalue())

