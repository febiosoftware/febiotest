import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.__main__ import main
from febiotest.errors import FEBioTestError
from febiotest.test import run_test_suite


class StatisticCoverageTests(unittest.TestCase):
    def test_run_rejects_missing_statistic_before_journal_or_cases(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline = root / "gold.json"
            baseline.write_text(json.dumps({"format_version": 1, "statistics": [], "cases": []}))
            settings = SimpleNamespace(config_path=root / "suite.toml", config_dir=root,
                gold_standard=baseline, record=False, statistics=[{"name": "runtime"}])
            with patch("febiotest.test.RecoveryJournal") as journal, \
                 patch("febiotest.test.run_all_cases") as run, \
                 redirect_stdout(StringIO()), self.assertRaisesRegex(FEBioTestError, "runtime"):
                run_test_suite(settings)
            journal.assert_not_called()
            run.assert_not_called()

    def test_saved_comparisons_require_coverage_and_allow_extra_baseline_statistics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            actual, baseline = root / "results.json", root / "gold.json"
            def save(path, names):
                path.write_text(json.dumps({"format_version": 1,
                    "statistics": [{"name": name, "rule": "process_runtime", "fail_on_difference": True} for name in names],
                    "cases": [{"input": "a.feb", "results": [1] * len(names)}]}))
            save(actual, ["runtime", "iterations"])
            save(baseline, ["runtime"])
            for command in ("print", "compare"):
                with self.subTest(command=command), patch("sys.argv", ["febiotest", command, str(actual), "--baseline", str(baseline)]), redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
                    self.assertEqual(main(), 1)
                    self.assertIn("iterations", err.getvalue())
                    self.assertEqual(out.getvalue(), "")
                    self.assertFalse((root / "results.comparison.txt").exists())
            save(actual, ["runtime"])
            save(baseline, ["iterations", "runtime"])
            for command in ("print", "compare"):
                with self.subTest(command=command), patch("sys.argv", ["febiotest", command, str(actual), "--baseline", str(baseline)]), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                    self.assertEqual(main(), 0)
            self.assertNotIn("iterations", (root / "results.comparison.txt").read_text())
