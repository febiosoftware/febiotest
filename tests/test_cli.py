import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from febiotest.cl import _build_parser, _validate_args
from febiotest.errors import FEBioTestError

class CommandLineTests(unittest.TestCase):
    def test_overwrite_requires_record(self):
        args = _build_parser().parse_args(["suite.toml", "--overwrite"])

        with self.assertRaisesRegex(FEBioTestError, "--overwrite requires --record"):
            _validate_args(args)

    def test_record_cannot_be_combined_with_filter(self):
        args = _build_parser().parse_args(["suite.toml", "--record", "--filter", "chem"])

        with self.assertRaisesRegex(FEBioTestError, "--filter cannot be used with --record"):
            _validate_args(args)

    def test_record_cannot_be_combined_with_category(self):
        args = _build_parser().parse_args(["suite.toml", "--record", "--category", "chem"])

        with self.assertRaisesRegex(FEBioTestError, "--category cannot be used with --record"):
            _validate_args(args)

    def test_record_allows_overwrite(self):
        args = _build_parser().parse_args(["suite.toml", "--record", "--overwrite"])

        _validate_args(args)
        self.assertTrue(args.record)
        self.assertTrue(args.overwrite)

    def test_filter_and_category_can_be_combined(self):
        args = _build_parser().parse_args(
            ["suite.toml", "--febio", "febio.exe", "--filter", "chem.*", "--category", "chem"]
        )

        _validate_args(args)
        self.assertEqual(args.config, Path("suite.toml"))
        self.assertEqual(args.febio, "febio.exe")
        self.assertEqual(args.filter, "chem.*")
        self.assertEqual(args.category, "chem")
        self.assertFalse(args.record)
        self.assertFalse(args.overwrite)

    def test_config_is_required(self):
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            _build_parser().parse_args([])

        self.assertEqual(error.exception.code, 2)
