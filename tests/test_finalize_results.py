import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.test import finalize_results


class FinalizeResultsTests(unittest.TestCase):
    def test_no_baseline_does_not_write_comparison(self):
        settings = SimpleNamespace(record=False)
        with patch('febiotest.test.write_comparison_report') as report, redirect_stdout(StringIO()):
            self.assertEqual(finalize_results(settings, set(), [], None, Path('results.json')), 0)
            self.assertEqual(finalize_results(settings, {Path('failed.feb')}, [], None, Path('results.json')), 1)
        report.assert_not_called()

    @patch("febiotest.test.write_test_results")
    def test_failed_or_incomplete_record_is_not_written(self, write):
        settings = SimpleNamespace(record=True, gold_standard=Path("baseline.json"), overwrite=True)
        for failed, results in [({Path("failed.feb")}, [(SimpleNamespace(path=Path("failed.feb")), {})]),
                                (set(), [(SimpleNamespace(path=Path("incomplete.feb")), {"collection_error": "missing"})])]:
            with self.subTest(failed=failed), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
                self.assertEqual(finalize_results(settings, failed, results, None, Path("results.json")), 1)
        write.assert_not_called()

    def test_comparison_report_and_status(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "suite.results.json"
            settings = SimpleNamespace(record=False, statistics=[{"name": "value"}], filename_filter=None, category_filter=None)
            case = SimpleNamespace(path=Path(directory) / "model.feb", identifier="model.feb")
            baseline = {case.path: {"results": {"value": 1}}}
            with redirect_stdout(StringIO()):
                status = finalize_results(settings, set(), [(case, {"value": 2})], baseline, path)
            self.assertEqual(status, 1)
            self.assertEqual((path.parent / "suite.comparison.txt").read_text(encoding="utf-8"),
                             "DIFFERENCE: model.feb: value: expected 1; actual 2\n")

    def test_counts_cases_once_and_ignores_warning_differences(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = [SimpleNamespace(path=root / f"{name}.feb", identifier=name) for name in ("pass", "diff", "error")]
            settings = SimpleNamespace(record=False, statistics=[{"name": "value"}, {"name": "warning", "fail_on_difference": False}],
                                       filename_filter=None, category_filter=None)
            baseline = {case.path: {"results": {"value": 1, "warning": 1}} for case in cases}
            results = [(cases[0], {"value": 1, "warning": 2}),
                       (cases[1], {"value": 2, "warning": 1}),
                       (cases[2], {"value": 2, "warning": 1})]
            output = StringIO()
            with redirect_stdout(output):
                status = finalize_results(settings, {cases[2].path}, results, baseline, root / "results.json")
            self.assertEqual(status, 1)
            self.assertIn("Test cases: 3 run, 1 passed, 2 failed\nDifferences from gold standard:", output.getvalue())


from febiotest.types import Case


class AdditionalFinalizeResultsTests(unittest.TestCase):
    def test_successful_record(self):
        settings = SimpleNamespace(record=True, gold_standard=Path('gold.json'), overwrite=False)
        case = Case(Path('a.feb'), 'a.feb')
        results = [(case, {'value': 1})]
        with patch('febiotest.test.write_test_results') as write, redirect_stdout(StringIO()) as output:
            self.assertEqual(finalize_results(settings, set(), results, None, Path('results.json')), 0)
        write.assert_called_once_with(settings, results, settings.gold_standard, False)
        self.assertIn('Gold standard written', output.getvalue())

