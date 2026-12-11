import tempfile
import unittest
import os
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from febiotest.run import run_case
from febiotest.statistics import (_apply_file_pattern, _collect_results, _snapshot_files, _source_path)
from febiotest.test import _format_table_row, _table_colors, run_all_cases
from febiotest.types import Case


class TaskRunTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.directory = Path(self.temp_dir.name)
        self.model = self.directory / "model.feb"
        self.options = self.directory / "control.ops"
        self.log = self.directory / "control.optimize.log"
        self.case = Case(self.model, "model.feb", "optimization", self.options, self.log)
        self.settings = SimpleNamespace(executable="febio4", arguments=["-silent"], task="optimize", config_dir=self.directory, environment={},
                                        statistics=[{"name": "iterations", "rule": "file_pattern", "source": "{log}",
                                                     "pattern": r"Iterations: (?P<value>\d+)",
                                                     "type": "integer"}])

    @patch("febiotest.run.subprocess.run")
    def test_task_command_with_options_and_isolated_arguments(self, run):
        run.return_value.returncode = 0
        run_case(self.settings, self.case)
        other = Case(self.directory / "other.feb", "other.feb", "optimization", None,
                     self.directory / "other.log")
        run_case(self.settings, other)
        self.assertEqual(run.call_args_list[0].args[0],
                         ["febio4", "-silent", "-i", str(self.model), "-task=optimize", str(self.options)])
        self.assertEqual(run.call_args_list[1].args[0],
                         ["febio4", "-silent", "-i", str(other.path), "-task=optimize"])
        self.assertEqual(self.settings.arguments, ["-silent"])

    @patch("febiotest.run.subprocess.run")
    def test_environment_overrides_inherited_values(self, run):
        self.settings.environment = {"OMP_NUM_THREADS": "8"}
        with patch.dict(os.environ, {"OMP_NUM_THREADS": "2", "FEBIOTEST_INHERITED": "yes"}):
            run_case(self.settings, self.case)
            environment = run.call_args.kwargs["env"]
            self.assertEqual(environment["OMP_NUM_THREADS"], "8")
            self.assertEqual(environment["FEBIOTEST_INHERITED"], "yes")
            self.assertEqual(os.environ["OMP_NUM_THREADS"], "2")

    @patch("febiotest.run.subprocess.run")
    def test_no_task_command(self, run):
        run.return_value.returncode = 0
        self.settings.task = None
        self.case.options = None
        run_case(self.settings, self.case)
        self.assertEqual(run.call_args.args[0], ["febio4", "-silent", "-i", str(self.model)])

    def test_collects_from_task_log_not_input_log(self):
        self.model.with_suffix(".log").write_text("Iterations: 99\n", encoding="utf-8")
        previous = _snapshot_files(self.settings, self.case)
        self.log.write_text("Iterations: 7\n", encoding="utf-8")
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual(results["iterations"], 7)

    def test_unchanged_task_log_is_rejected(self):
        self.log.write_text("Iterations: 7\n", encoding="utf-8")
        previous = _snapshot_files(self.settings, self.case)
        with redirect_stderr(StringIO()):
            results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertFalse(success)
        self.assertNotIn("iterations", results)
        self.assertIn("File was not updated", results["collection_error"])

    def test_missing_task_log_is_reported(self):
        previous = _snapshot_files(self.settings, self.case)
        with redirect_stderr(StringIO()):
            results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertFalse(success)
        self.assertIn("collection_error", results)

    def test_file_size_collects_explicit_and_per_input_outputs(self):
        self.settings.config_dir = self.directory
        self.settings.statistics = [
            {"name": "fixed", "rule": "file_size", "source": "fixed.dat"},
            {"name": "case", "rule": "file_size", "source": "{input.stem}.dat"},
        ]
        previous = _snapshot_files(self.settings, self.case)
        (self.directory / "fixed.dat").write_bytes(b"abc")
        (self.directory / "model.dat").write_bytes(b"12345")
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual((results["fixed"], results["case"]), (3, 5))
        other = Case(self.directory / "other.feb", "other.feb", log=self.log)
        self.assertIn(self.directory / "other.dat", _snapshot_files(self.settings, other))

    def test_log_stem_for_normal_and_task_cases(self):
        self.settings.config_dir = self.directory
        normal = Case(self.model, "model.feb", log=self.directory / "model.log")
        task = Case(self.model, "model.feb", options=self.options, log=self.directory / "control.log")
        for case, stem in ((normal, "model"), (task, "control")):
            for rule_name in ("file_size", "file_pattern"):
                with self.subTest(stem=stem, rule=rule_name):
                    rule = {"rule": rule_name, "source": "logs/{log.stem}-{input.stem}.txt"}
                    self.assertEqual(_source_path(self.settings, case, rule),
                                     self.directory / "logs" / f"{stem}-model.txt")

    def test_log_stem_file_size_collects_task_log(self):
        self.settings.config_dir = self.directory
        self.settings.statistics = [{"name": "size", "rule": "file_size", "source": "{log.stem}.log"}]
        previous = _snapshot_files(self.settings, self.case)
        self.log.write_bytes(b"task log")
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual(results["size"], 8)

    def test_log_placeholder_resolves_full_path_for_both_file_rules(self):
        self.settings.config_dir = self.directory
        for log_path in (self.directory / "models" / "model.log",
                         self.directory / "controls" / "control.log"):
            case = Case(self.model, "model.feb", log=log_path)
            for rule_name in ("file_size", "file_pattern"):
                with self.subTest(log=log_path, rule=rule_name):
                    self.assertEqual(_source_path(self.settings, case, {"rule": rule_name, "source": "{log}"}),
                                     log_path)

    def test_log_placeholder_collects_size_and_pattern(self):
        self.settings.config_dir = self.directory
        self.settings.statistics = [
            {"name": "size", "rule": "file_size", "source": "{log}"},
            {"name": "iterations", "rule": "file_pattern", "source": "{log}",
             "pattern": r"Iterations: (?VALUE)", "type": "integer"},
        ]
        previous = _snapshot_files(self.settings, self.case)
        self.log.write_text("Iterations: 7\n", encoding="utf-8")
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual(results["size"], self.log.stat().st_size)
        self.assertEqual(results["iterations"], 7)

    def test_file_size_requires_fresh_output_and_respects_policy(self):
        self.settings.config_dir = self.directory
        path = self.directory / "model.dat"
        path.write_bytes(b"old")
        self.settings.statistics = [{"name": "size", "rule": "file_size", "source": "{input.stem}.dat"}]
        previous = _snapshot_files(self.settings, self.case)
        with redirect_stderr(StringIO()):
            results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertFalse(success)
        self.assertIn("not updated", results["collection_error"])
        self.settings.statistics[0]["fail_on_difference"] = False
        with redirect_stderr(StringIO()):
            results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertIn("collection_error", results)
        path.write_bytes(b"new content")
        os.utime(path, ns=(previous[path].st_atime_ns, previous[path].st_mtime_ns + 2_000_000_000))
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual(results["size"], 11)

    def test_file_size_missing_output_is_reported(self):
        self.settings.config_dir = self.directory
        self.settings.statistics = [{"name": "size", "rule": "file_size", "source": "missing.dat"}]
        previous = _snapshot_files(self.settings, self.case)
        with redirect_stderr(StringIO()):
            results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertFalse(success)
        self.assertIn("missing.dat", results["collection_error"])

    def test_file_pattern_reads_named_sources_and_shares_snapshot(self):
        self.settings.config_dir = self.directory
        self.settings.statistics = [
            {"name": "integer", "rule": "file_pattern", "source": "{input.stem}.txt",
             "pattern": r"iterations:\s*(?VALUE)", "type": "integer"},
            {"name": "float", "rule": "file_pattern", "source": str(self.directory / "model.txt"),
             "pattern": r"objective:\s*(?P<value>[-+\d.eE]+)", "type": "float"},
            {"name": "size", "rule": "file_size", "source": "model.txt"},
        ]
        previous = _snapshot_files(self.settings, self.case)
        self.assertEqual(len(previous), 1)
        path = self.directory / "model.txt"
        path.write_text("iterations: -3\nobjective: 1.25e-3\n", encoding="utf-8")
        results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
        self.assertTrue(success)
        self.assertEqual(results["integer"], -3)
        self.assertEqual(results["float"], 0.00125)
        self.assertEqual(results["size"], path.stat().st_size)

    def test_file_pattern_reports_stale_missing_and_invalid_matches(self):
        self.settings.config_dir = self.directory
        path = self.directory / "model.txt"
        rule = {"name": "metric", "rule": "file_pattern", "source": "{input.stem}.txt",
                "pattern": r"value: (?VALUE)", "type": "integer"}
        self.settings.statistics = [rule]
        for text, expected in [(None, "model.txt"), ("value: 2\n", "not updated")]:
            if text is not None:
                path.write_text(text, encoding="utf-8")
            previous = _snapshot_files(self.settings, self.case)
            with redirect_stderr(StringIO()):
                results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
            self.assertFalse(success)
            self.assertIn(expected, results["collection_error"])
        for text, count in [("no value\n", 0), ("value: 1\nvalue: 2\n", 2)]:
            previous = _snapshot_files(self.settings, self.case)
            path.write_text(text, encoding="utf-8")
            os.utime(path, ns=(previous[path].st_atime_ns, previous[path].st_mtime_ns + 2_000_000_000))
            with redirect_stderr(StringIO()):
                results, success = _collect_results(self.settings, self.case, 0, 1.0, previous)
            self.assertFalse(success)
            self.assertIn(f"expected one match, found {count}", results["collection_error"])

    @patch("febiotest.test.write_test_results")
    @patch("febiotest.run.subprocess.run")
    def test_file_size_snapshots_before_process_runs(self, run, write_results):
        self.settings.config_dir = self.directory
        self.settings.cases = [self.case]
        self.settings.statistics = [
            {"name": "size", "rule": "file_size", "source": "{input.stem}.dat"},
            {"name": "number", "rule": "file_pattern", "source": "{input.stem}.dat",
             "pattern": r"value: (?VALUE)", "type": "integer"},
        ]
        path = self.directory / "model.dat"
        path.write_bytes(b"old")
        old_time = path.stat().st_mtime_ns

        def produce_file(*args, **kwargs):
            path.write_bytes(b"value: 8")
            os.utime(path, ns=(old_time + 2_000_000_000, old_time + 2_000_000_000))
            return SimpleNamespace(returncode=0)

        run.side_effect = produce_file
        with redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            failed, results = run_all_cases(self.settings, self.directory / "results.json", None)
        self.assertFalse(failed)
        self.assertEqual(results[0][1]["size"], 8)
        self.assertEqual(results[0][1]["number"], 8)

    def test_numeric_value_placeholders(self):
        examples = [("integer", "-42", -42), ("integer", "+7", 7),
                    ("float", "0.000416645", 0.000416645),
                    ("float", "-1.25e+3", -1250.0), ("float", ".5", 0.5),
                    ("float", "2.", 2.0)]
        for value_type, text, expected in examples:
            with self.subTest(value=text):
                self.log.write_text(f"Final objective value ... :  {text}\n", encoding="utf-8")
                rule = {"name": "objective", "pattern": r"Final objective value.*:\s*(?VALUE)",
                        "type": value_type}
                self.assertEqual(_apply_file_pattern(self.log, rule), {"objective": expected})

    def test_explicit_named_float_group_remains_supported(self):
        self.log.write_text("value: 1.25\n", encoding="utf-8")
        rule = {"name": "value", "pattern": r"value: (?P<value>\d+\.\d+)", "type": "float"}
        self.assertEqual(_apply_file_pattern(self.log, rule), {"value": 1.25})

    def test_ambiguous_placeholders_are_rejected(self):
        self.log.write_text("value: 1 2\n", encoding="utf-8")
        for pattern in (r"(?VALUE) (?VALUE)", r"(?P<value>\d+) (?VALUE)"):
            with self.subTest(pattern=pattern):
                with self.assertRaisesRegex(ValueError, "placeholder|cannot combine"):
                    _apply_file_pattern(self.log, {"name": "value", "pattern": pattern, "type": "integer"})

    def test_old_placeholder_is_not_expanded(self):
        self.log.write_text("value: 7\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "named 'value' capture group"):
            _apply_file_pattern(self.log, {"name": "value", "pattern": r"value: {value}", "type": "integer"})

    def test_table_shows_signed_integer_differences(self):
        rules = [{"name": "up", "type": "integer"}, {"name": "down", "type": "integer"},
                 {"name": "same", "type": "integer"}, {"name": "size", "rule": "file_size"}]
        results = {"up": 105, "down": 101, "same": 10, "size": 42}
        baseline = {self.case.path: {"results": {"up": 102, "down": 102, "same": 10, "size": 50}}}
        self.assertEqual(_format_table_row(rules, self.case, results, baseline),
                         ["model", "105(+3)", "101(-1)", "10", "42(-8)"])

    def test_table_preserves_missing_float_and_record_displays(self):
        rules = [{"name": "missing", "type": "integer"}, {"name": "new", "type": "integer"},
                 {"name": "float", "type": "float"}]
        results = {"new": 2, "float": 1.5}
        baseline = {self.case.path: {"results": {"missing": 3, "float": 1.0}}}
        self.assertEqual(_format_table_row(rules, self.case, results, baseline),
                         ["model", "N/A (3)", "2 (N/A)", "1.5 (1.0)"])
        self.assertEqual(_format_table_row(rules, self.case, results), ["model", "N/A", "2", "1.5"])

    def test_table_colors_follow_comparison_policy(self):
        rules = [{"name": "match"}, {"name": "failure"},
                 {"name": "warning", "fail_on_difference": False},
                 {"name": "missing"}, {"name": "optional_missing", "fail_on_difference": False}]
        results = {"match": 1, "failure": 2, "warning": 3}
        baseline = {self.case.path: {"results": {"match": 1, "failure": 1, "warning": 1,
                                                 "missing": 1, "optional_missing": 1}}}
        self.assertEqual(_table_colors(rules, self.case, results, baseline),
                         [None, "32", "31", "33", "31", "33"])
        self.assertEqual(_table_colors(rules, self.case, results, None), [None] * 6)
        self.assertEqual(_table_colors(rules, self.case, results, {}),
                         [None, "31", "31", "33", "31", "33"])



class AdditionalRunTests(unittest.TestCase):
    def test_case_failures_and_incremental_results(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('exit', 'collection', 'launch', 'success')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        outcomes = [(2, 1), (0, 1), OSError('launch failed'), (0, 1)]
        collected = [({'febio_exit_code': 2}, True), ({'febio_exit_code': 0, 'collection_error': 'missing'}, False), ({'febio_exit_code': 0}, True)]
        saved = []
        with patch('febiotest.test._snapshot_files', return_value={}), patch('febiotest.test.run_case', side_effect=outcomes), patch('febiotest.test._collect_results', side_effect=collected), patch('febiotest.test.write_test_results', side_effect=lambda settings, results, path, overwrite: saved.append(list(results))) as write, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            failed, results = run_all_cases(settings, Path('results.json'), None)
        self.assertEqual(failed, {case.path for case in cases[:3]})
        self.assertEqual(results[2][1]['launch_error'], 'launch failed')
        self.assertEqual(write.call_count, 4)
        self.assertEqual([len(snapshot) for snapshot in saved], [1, 2, 3, 4])
        self.assertEqual(len(results), 4)

