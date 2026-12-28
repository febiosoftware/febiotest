import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from febiotest.cl import _build_parser, _validate_args
from febiotest.errors import FEBioTestError

class CommandLineTests(unittest.TestCase):
    def test_run_paths_and_exclusive_reference_options(self):
        parser = _build_parser()
        args = parser.parse_args(['run', 'suite.toml', '--baseline', 'gold.json', '--output', 'custom.json'])
        self.assertEqual(args.baseline, Path('gold.json'))
        self.assertEqual(args.output, Path('custom.json'))
        self.assertIsNone(args.record)
        for options in (['--record'], ['--baseline', 'a.json', '--record', 'b.json']):
            with self.subTest(options=options), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(['run', 'suite.toml', *options])

    def test_recover_option(self):
        self.assertTrue(_build_parser().parse_args(['run', 'suite.toml', '--recover']).recover)

    def test_parallel_count(self):
        parser = _build_parser()
        self.assertIsNone(parser.parse_args(["run", "suite.toml"]).parallel)
        args = parser.parse_args(["run", "suite.toml", "--parallel", "3"])
        _validate_args(args)
        self.assertEqual(args.parallel, 3)
        for value in ("0", "-1"):
            with self.subTest(value=value), self.assertRaisesRegex(FEBioTestError, "positive"):
                _validate_args(parser.parse_args(["run", "suite.toml", "--parallel", value]))
        for arguments in (["--parallel"], ["--parallel", "abc"]):
            with self.subTest(arguments=arguments), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                parser.parse_args(["run", "suite.toml", *arguments])

    def test_overwrite_requires_record(self):
        args = _build_parser().parse_args(["run", "suite.toml", "--overwrite"])

        with self.assertRaisesRegex(FEBioTestError, "--overwrite requires --record"):
            _validate_args(args)

    def test_record_cannot_be_combined_with_filter(self):
        args = _build_parser().parse_args(["run", "suite.toml", "--record", "gold.json", "--filter", "chem"])

        with self.assertRaisesRegex(FEBioTestError, "--filter cannot be used with --record"):
            _validate_args(args)

    def test_record_cannot_be_combined_with_category(self):
        args = _build_parser().parse_args(["run", "suite.toml", "--record", "gold.json", "--category", "chem"])

        with self.assertRaisesRegex(FEBioTestError, "--category cannot be used with --record"):
            _validate_args(args)

    def test_record_allows_overwrite(self):
        args = _build_parser().parse_args(["run", "suite.toml", "--record", "gold.json", "--overwrite"])

        _validate_args(args)
        self.assertTrue(args.record)
        self.assertTrue(args.overwrite)

    def test_filter_and_category_can_be_combined(self):
        args = _build_parser().parse_args(
            ["run", "suite.toml", "--febio", "febio.exe", "--filter", "chem.*", "--category", "chem"]
        )

        _validate_args(args)
        self.assertEqual(args.config, Path("suite.toml"))
        self.assertEqual(args.command, "run")
        self.assertEqual(args.febio, "febio.exe")
        self.assertEqual(args.filter, "chem.*")
        self.assertEqual(args.category, "chem")
        self.assertFalse(args.record)
        self.assertFalse(args.overwrite)

    def test_print_filter(self):
        args = _build_parser().parse_args(["print", "results.json", "--filter", "chem.*"])

        _validate_args(args)
        self.assertEqual(args.filter, "chem.*")
        invalid_args = _build_parser().parse_args(["print", "results.json", "--filter", "["])
        with self.assertRaisesRegex(FEBioTestError, "invalid --filter regular expression"):
            _validate_args(invalid_args)

    def test_config_is_required(self):
        for arguments in ([], ["run"], ["suite.toml"], ["print"], ["compare", "results.json"]):
            with self.subTest(arguments=arguments), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                _build_parser().parse_args(arguments)
            self.assertEqual(error.exception.code, 2)

    def test_compare_requires_baseline(self):
        parser = _build_parser()
        args = parser.parse_args(['compare', 'results.json', '--baseline', 'gold.json'])
        _validate_args(args)
        self.assertEqual(args.results, Path('results.json'))
        self.assertEqual(args.baseline, Path('gold.json'))
