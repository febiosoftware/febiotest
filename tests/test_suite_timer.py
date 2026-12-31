import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.test import run_test_suite
from febiotest.errors import FEBioTestError


@patch("pathlib.Path.unlink")
@patch("febiotest.test.RecoveryJournal")
class SuiteTimerTests(unittest.TestCase):
    def setUp(self):
        self.settings = SimpleNamespace(record=True, gold_standard=Path.cwd() / "baseline.json", config_path=Path("suite.toml"))

    @patch("febiotest.test.time.monotonic", side_effect=[10.0, 12.345])
    @patch("febiotest.test.run_all_cases", return_value=(set(), []))
    @patch("febiotest.test.finalize_results", return_value=1)
    def test_elapsed_time_is_printed_and_status_preserved(self, finalize, run, clock, journal, unlink):
        output = StringIO()
        with redirect_stdout(output):
            status = run_test_suite(self.settings)
        self.assertEqual(status, 1)
        results_path = Path.cwd() / "suite.results.json"
        run.assert_called_once_with(self.settings, results_path, None, None, journal.return_value, False)
        finalize.assert_called_once_with(self.settings, set(), [], None, results_path)
        self.assertEqual(output.getvalue(), "Test suite complete in 2.35 seconds\n")

    @patch("febiotest.test.time.monotonic", side_effect=[10.0, 11.0])
    @patch("febiotest.test.run_all_cases", side_effect=ValueError("failure"))
    def test_timer_prints_when_suite_raises(self, run, clock, journal, unlink):
        output = StringIO()
        with redirect_stdout(output), self.assertRaisesRegex(ValueError, "failure"):
            run_test_suite(self.settings)
        run.assert_called_once_with(self.settings, Path.cwd() / "suite.results.json", None, None, journal.return_value, False)
        unlink.assert_not_called()
        self.assertEqual(output.getvalue(), "Test suite complete in 1.00 seconds\n")

    @patch("febiotest.test.run_all_cases")
    def test_collision_is_rejected_before_running_cases(self, run, journal, unlink):
        for name in ("suite.results.json", "suite.comparison.txt"):
            self.settings.gold_standard = Path.cwd() / name
            with self.subTest(name=name), redirect_stdout(StringIO()), self.assertRaisesRegex((ValueError, FEBioTestError), "different paths"):
                run_test_suite(self.settings)
        run.assert_not_called()

    @patch("febiotest.test.load_gold_standard")
    @patch("febiotest.test.run_all_cases", return_value=(set(), []))
    @patch("febiotest.test.finalize_results", return_value=0)
    def test_no_baseline_and_custom_output(self, finalize, run, load, journal, unlink):
        self.settings.record = False
        self.settings.gold_standard = None
        self.settings.output = Path("custom.json")
        with redirect_stdout(StringIO()):
            self.assertEqual(run_test_suite(self.settings), 0)
        load.assert_not_called()
        run.assert_called_once_with(self.settings, Path.cwd() / "custom.json", None, None, journal.return_value, False)

    @patch("febiotest.test.run_all_cases")
    def test_custom_output_cannot_overwrite_inputs(self, run, journal, unlink):
        for path in (self.settings.gold_standard, self.settings.config_path, Path.cwd() / "suite.recovery.jsonl"):
            self.settings.output = path
            with self.subTest(path=path), redirect_stdout(StringIO()), self.assertRaises(FEBioTestError):
                run_test_suite(self.settings)
        run.assert_not_called()

    @patch("febiotest.test.load_gold_standard", return_value={"baseline": "data"})
    @patch("febiotest.test.run_all_cases", return_value=(set(), []))
    @patch("febiotest.test.finalize_results", return_value=0)
    def test_baseline_is_loaded_before_cases(self, finalize, run, load, journal, unlink):
        self.settings.record = False
        self.settings.config_dir = Path.cwd()
        self.settings.statistics = []
        with redirect_stdout(StringIO()):
            self.assertEqual(run_test_suite(self.settings), 0)
        load.assert_called_once_with(self.settings.gold_standard, self.settings.config_dir, self.settings.statistics)
        run.assert_called_once_with(self.settings, Path.cwd() / "suite.results.json", load.return_value, None, journal.return_value, False)
        finalize.assert_called_once_with(self.settings, set(), [], load.return_value, Path.cwd() / "suite.results.json")
