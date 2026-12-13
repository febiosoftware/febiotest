import tempfile
import unittest
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from febiotest.errors import FEBioTestError
from febiotest.run import start_case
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

    @patch("febiotest.run.subprocess.Popen")
    def test_task_command_with_options_and_isolated_arguments(self, run):
        run.return_value.returncode = 0
        start_case(self.settings, self.case)
        other = Case(self.directory / "other.feb", "other.feb", "optimization", None,
                     self.directory / "other.log")
        start_case(self.settings, other)
        self.assertEqual(run.call_args_list[0].args[0],
                         ["febio4", "-silent", "-i", str(self.model), "-task=optimize", str(self.options)])
        self.assertEqual(run.call_args_list[1].args[0],
                         ["febio4", "-silent", "-i", str(other.path), "-task=optimize"])
        self.assertEqual(self.settings.arguments, ["-silent"])

    @patch("febiotest.run.subprocess.Popen")
    def test_environment_overrides_inherited_values(self, run):
        self.settings.environment = {"OMP_NUM_THREADS": "8"}
        with patch.dict(os.environ, {"OMP_NUM_THREADS": "2", "FEBIOTEST_INHERITED": "yes"}):
            start_case(self.settings, self.case)
            environment = run.call_args.kwargs["env"]
            self.assertEqual(environment["OMP_NUM_THREADS"], "8")
            self.assertEqual(environment["FEBIOTEST_INHERITED"], "yes")
            self.assertEqual(os.environ["OMP_NUM_THREADS"], "2")

    @patch("febiotest.run.subprocess.Popen")
    def test_no_task_command(self, run):
        run.return_value.returncode = 0
        self.settings.task = None
        self.case.options = None
        start_case(self.settings, self.case)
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
    @patch("febiotest.run.subprocess.Popen")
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
            return SimpleNamespace(poll=lambda: 0)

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

    def test_multiline_data_record_occurrences(self):
        self.log.write_bytes(
            b"Data = solution_norm\r\n0 1.25\r\n"
            b"Data = other\r\n0 99\r\n"
            b"Data = solution_norm\r\n0 3.14954513336\r\n"
        )
        rule = {"name": "norm", "pattern": r"^Data = solution_norm\n0 (?VALUE)$",
                "type": "float"}
        with self.assertRaisesRegex(ValueError, "expected one match, found 2"):
            _apply_file_pattern(self.log, rule)
        for occurrence, expected in (("first", 1.25), ("last", 3.14954513336)):
            with self.subTest(occurrence=occurrence):
                self.assertEqual(_apply_file_pattern(self.log, {**rule, "occurrence": occurrence}),
                                 {"norm": expected})
        with self.assertRaisesRegex(ValueError, "occurrence must"):
            _apply_file_pattern(self.log, {**rule, "occurrence": "invalid"})
        with self.assertRaisesRegex(ValueError, "found 0"):
            _apply_file_pattern(self.log, {**rule, "pattern": r"missing (?VALUE)", "occurrence": "last"})

    def test_only_occurrence_accepts_single_match(self):
        self.log.write_text("value: 7\n", encoding="utf-8")
        rule = {"name": "value", "pattern": r"^value: (?VALUE)$", "type": "integer",
                "occurrence": "only"}
        self.assertEqual(_apply_file_pattern(self.log, rule), {"value": 7})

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
                         ["model", "N/A", "105(+3)", "101(-1)", "10", "42(-8)"])

    def test_table_preserves_missing_float_and_record_displays(self):
        rules = [{"name": "missing", "type": "integer"}, {"name": "new", "type": "integer"},
                 {"name": "float", "type": "float"}]
        results = {"new": 2, "float": 1.5}
        baseline = {self.case.path: {"results": {"missing": 3, "float": 1.0}}}
        self.assertEqual(_format_table_row(rules, self.case, results, baseline),
                         ["model", "N/A", "N/A (3)", "2 (N/A)", "1.5 (1.0)"])
        self.assertEqual(_format_table_row(rules, self.case, results), ["model", "N/A", "N/A", "2", "1.5"])

    def test_table_colors_follow_comparison_policy(self):
        rules = [{"name": "match"}, {"name": "failure"},
                 {"name": "warning", "fail_on_difference": False},
                 {"name": "missing"}, {"name": "optional_missing", "fail_on_difference": False}]
        results = {"match": 1, "failure": 2, "warning": 3}
        baseline = {self.case.path: {"results": {"match": 1, "failure": 1, "warning": 1,
                                                 "missing": 1, "optional_missing": 1}}}
        self.assertEqual(_table_colors(rules, self.case, results, baseline),
                         [None, "31", "32", "31", "33", "31", "33"])
        self.assertEqual(_table_colors(rules, self.case, results, None), [None, "31"] + [None] * 5)
        self.assertEqual(_table_colors(rules, self.case, results, {}),
                         [None, "31", "31", "31", "33", "31", "33"])

    def test_hash_table_display(self):
        rule = {'name': 'h', 'rule': 'file_hash'}
        digest = 'a' * 64
        results = {'h': digest}
        self.assertEqual(_format_table_row([rule], self.case, results), ['model', 'N/A', 'aaaa'])
        for expected, display in ((digest, 'pass'), ('b' * 64, 'fail')):
            baseline = {self.case.path: {'results': {'h': expected}}}
            self.assertEqual(_format_table_row([rule], self.case, results, baseline), ['model', 'N/A', display])
        self.assertEqual(_format_table_row([rule], self.case, results, {}), ['model', 'N/A', 'N/A'])
        self.assertEqual(_format_table_row([rule], self.case, {}, {self.case.path: {'results': results}}), ['model', 'N/A', 'N/A'])

    def test_termination_column(self):
        for code, expected in ((0, 'normal'), (1, 'error'), (2, 'error'), (None, 'N/A')):
            with self.subTest(code=code):
                self.assertEqual(_format_table_row([], self.case, {'febio_exit_code': code}), ['model', expected])
                self.assertEqual(_table_colors([], self.case, {'febio_exit_code': code}, None),
                                 [None, '32' if code == 0 else '31'])
        self.assertEqual(_format_table_row([], self.case, {'febio_exit_code': None, 'launch_error': 'failed'}),
                         ['model', 'fail'])
        self.assertEqual(_format_table_row([], self.case, {}), ['model', 'N/A'])
        self.assertEqual(_table_colors([], self.case, {'launch_error': 'failed'}, None), [None, '31'])



class AdditionalRunTests(unittest.TestCase):
    def test_runner_paths_are_reserved_for_serial_and_parallel_cases(self):
        root = Path.cwd()
        results_path = root / 'test_results.results.json'
        gold_standard = root / 'gold.json'
        cases = [Case(root / 'other.feb', 'other.feb'),
                 Case(root / 'test_results.results.feb', 'test_results.results.feb')]
        settings = SimpleNamespace(cases=cases, config_dir=root, gold_standard=gold_standard)
        for limit in (1, 2):
            for source, reserved in (('{input.stem}.json', 'results file'),
                                     ('test_results.comparison.txt', 'comparison report'),
                                     ('gold.json', 'gold standard')):
                settings.statistics = [{'name': 'size', 'rule': 'file_size', 'source': source}]
                with (self.subTest(limit=limit, source=source),
                      patch('febiotest.test.start_case') as start, redirect_stdout(StringIO()),
                      self.assertRaisesRegex(FEBioTestError, reserved)):
                    run_all_cases(settings, results_path, None, limit)
                start.assert_not_called()

    def test_cleanup_stops_a_real_direct_child(self):
        cases = [Case(Path(name), name) for name in ('a.feb', 'b.feb')]
        settings = SimpleNamespace(executable=sys.executable,
                                   arguments=['-c', 'import time; time.sleep(10)'],
                                   task=None, environment={}, cases=cases, statistics=[])
        launched = []

        def launch(settings, case):
            process, start = start_case(settings, case)
            launched.append(process)
            return process, start

        try:
            with (patch('febiotest.test.start_case', side_effect=launch),
                  patch('febiotest.test._snapshot_files', side_effect=[{}, RuntimeError('snapshot failed')]),
                  redirect_stdout(StringIO()), self.assertRaisesRegex(RuntimeError, 'snapshot failed')):
                run_all_cases(settings, Path('results.json'), None, 2)
            self.assertEqual(len(launched), 1)
            self.assertIsNotNone(launched[0].poll())
        finally:
            for process in launched:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=3)

    def test_parallel_rejects_shared_output_paths_before_launching(self):
        root = Path.cwd()
        shared = root / 'shared.log'
        unique = root / 'unique.log'
        scenarios = [
            ('logs', (shared, shared), [], shared),
            ('sources', (shared, unique), [
                {'name': 'size', 'rule': 'file_size', 'source': 'output/../shared.dat'},
            ], root / 'shared.dat'),
            ('log and source', (shared, unique), [
                {'name': 'size', 'rule': 'file_size', 'source': '{input.stem}.log'},
            ], shared),
        ]
        for name, logs, rules, expected_path in scenarios:
            cases = [Case(root / 'first.feb', 'first.feb', log=logs[0]),
                     Case(root / 'shared.feb', 'shared.feb', log=logs[1])]
            settings = SimpleNamespace(cases=cases, statistics=rules, config_dir=root)
            with (self.subTest(name=name), patch('febiotest.test.start_case') as start,
                  patch('febiotest.test.write_test_results') as write, redirect_stdout(StringIO()),
                  self.assertRaises(FEBioTestError) as error):
                run_all_cases(settings, root / 'results.json', None, 2)
            self.assertIn('first.feb', str(error.exception))
            self.assertIn('shared.feb', str(error.exception))
            self.assertIn(str(expected_path), str(error.exception))
            start.assert_not_called()
            write.assert_not_called()

    def test_serial_cases_can_share_the_same_log(self):
        shared = Path('shared.log')
        cases = [Case(Path(name), name, log=shared) for name in ('a.feb', 'b.feb')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        with (patch('febiotest.test.start_case', return_value=(SimpleNamespace(poll=lambda: 0), 0)),
              patch('febiotest.test.write_test_results'), redirect_stdout(StringIO())):
            failed, results = run_all_cases(settings, Path('results.json'), None, 1)
        self.assertFalse(failed)
        self.assertEqual([case for case, _ in results], cases)

    def test_invalid_scheduler_limits_are_rejected(self):
        settings = SimpleNamespace(cases=[Case(Path('a.feb'), 'a.feb')], statistics=[])
        for limit in (0, -1, 1.5, True):
            with self.subTest(limit=limit), redirect_stdout(StringIO()), self.assertRaisesRegex(ValueError, 'positive integer'):
                run_all_cases(settings, Path('results.json'), None, limit)

    def test_runtime_for_each_observed_exit_is_captured_before_collection(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('a', 'b')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        elapsed_by_case = {}
        now = 10

        def start(settings, case):
            return SimpleNamespace(poll=Mock(side_effect=[None, 0])), now

        def sleep(seconds):
            nonlocal now
            now += 3

        def collect(settings, case, code, elapsed, previous):
            nonlocal now
            now += 10
            elapsed_by_case[case.identifier] = elapsed
            return {'febio_exit_code': code}, True

        with (patch('febiotest.test.start_case', side_effect=start),
              patch('febiotest.test.time.monotonic', side_effect=lambda: now),
              patch('febiotest.test.time.sleep', side_effect=sleep),
              patch('febiotest.test._collect_results', side_effect=collect),
              patch('febiotest.test.write_test_results'), redirect_stdout(StringIO())):
            run_all_cases(settings, Path('results.json'), None, 2)
        self.assertEqual(elapsed_by_case, {'a.feb': 3, 'b.feb': 3})

    def test_cleanup_attempts_all_processes_and_preserves_original_error(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('a', 'b', 'c')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        first = Mock()
        first.kill.side_effect = OSError('kill failed')
        second = Mock()
        errors = StringIO()
        with (patch('febiotest.test._snapshot_files', side_effect=[{}, {}, ValueError('original failure')]),
              patch('febiotest.test.start_case', side_effect=[(first, 0), (second, 0)]),
              redirect_stdout(StringIO()), redirect_stderr(errors),
              self.assertRaisesRegex(ValueError, 'original failure')):
            run_all_cases(settings, Path('results.json'), None, 3)
        first.kill.assert_called_once()
        second.kill.assert_called_once()
        second.wait.assert_called_once()
        self.assertIn('kill failed', errors.getvalue())

    def test_default_runs_one_case_at_a_time(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('a', 'b')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        events = []

        def start(settings, case):
            events.append(('start', case.identifier))
            return SimpleNamespace(poll=lambda: 0), 0

        def collect(settings, case, code, elapsed, previous):
            events.append(('collect', case.identifier))
            return {'febio_exit_code': code}, True

        with patch('febiotest.test._snapshot_files', return_value={}), patch('febiotest.test.start_case', side_effect=start), patch('febiotest.test._collect_results', side_effect=collect), patch('febiotest.test.write_test_results'), redirect_stdout(StringIO()):
            failed, results = run_all_cases(settings, Path('results.json'), None)
        self.assertFalse(failed)
        self.assertEqual(events, [('start', 'a.feb'), ('collect', 'a.feb'),
                                  ('start', 'b.feb'), ('collect', 'b.feb')])
        self.assertEqual([case for case, _ in results], cases)

    def test_parallel_failures_do_not_stop_queue(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('launch', 'exit', 'collection', 'ok')]
        settings = SimpleNamespace(cases=cases, statistics=[])

        class Process:
            def __init__(self, code):
                self.code = code
            def poll(self):
                return self.code

        def start(settings, case):
            if case.path.stem == 'launch':
                raise OSError('launch failed')
            return Process(2 if case.path.stem == 'exit' else 0), 0

        def collect(settings, case, code, elapsed, previous):
            return {'febio_exit_code': code}, case.path.stem != 'collection'

        with patch('febiotest.test._snapshot_files', return_value={}), patch('febiotest.test.start_case', side_effect=start), patch('febiotest.test._collect_results', side_effect=collect), patch('febiotest.test.write_test_results'), redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            failed, results = run_all_cases(settings, Path('results.json'), None, 2)
        self.assertEqual(failed, {case.path for case in cases[:3]})
        self.assertEqual([case for case, _ in results], cases)
        self.assertEqual(results[0][1]['launch_error'], 'launch failed')

    def test_parallel_refills_before_collection_and_obeys_limit(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('a', 'b', 'c')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        active = set()
        started = []
        collected = []
        started_before_first_collection = []
        saved = []
        class Process:
            def __init__(self, name):
                self.name = name
            def poll(self):
                if self.name == 'a' and 'c' not in collected:
                    return None
                active.discard(self.name)
                return 0

        def start(settings, case):
            name = case.path.stem
            active.add(name)
            self.assertLessEqual(len(active), 2)
            started.append(name)
            return Process(name), 0

        def collect(settings, case, code, elapsed, previous):
            self.assertNotIn(case.path.stem, active)
            if not collected:
                started_before_first_collection.extend(started)
            collected.append(case.path.stem)
            return {'febio_exit_code': code}, True

        with patch('febiotest.test._snapshot_files', return_value={}), patch('febiotest.test.start_case', side_effect=start), patch('febiotest.test._collect_results', side_effect=collect), patch('febiotest.test.write_test_results', side_effect=lambda settings, results, path, overwrite: saved.append(list(results))), redirect_stdout(StringIO()):
            failed, results = run_all_cases(settings, Path('results.json'), None, 2)
        self.assertFalse(failed)
        self.assertEqual(started, ['a', 'b', 'c'])
        self.assertEqual(started_before_first_collection, ['a', 'b', 'c'])
        self.assertEqual(collected, ['b', 'c', 'a'])
        self.assertEqual([case for case, _ in results], cases)
        self.assertEqual(saved, [results])

    def test_case_failures_and_final_results(self):
        cases = [Case(Path(f'{name}.feb'), f'{name}.feb') for name in ('exit', 'collection', 'launch', 'success')]
        settings = SimpleNamespace(cases=cases, statistics=[])
        outcomes = [(SimpleNamespace(poll=lambda: 2), 0), (SimpleNamespace(poll=lambda: 0), 0), OSError('launch failed'), (SimpleNamespace(poll=lambda: 0), 0)]
        collected = [({'febio_exit_code': 2}, True), ({'febio_exit_code': 0, 'collection_error': 'missing'}, False), ({'febio_exit_code': 0}, True)]
        saved = []
        with patch('febiotest.test._snapshot_files', return_value={}), patch('febiotest.test.start_case', side_effect=outcomes), patch('febiotest.test._collect_results', side_effect=collected), patch('febiotest.test.write_test_results', side_effect=lambda settings, results, path, overwrite: saved.append(list(results))) as write, redirect_stdout(StringIO()), redirect_stderr(StringIO()):
            failed, results = run_all_cases(settings, Path('results.json'), None)
        self.assertEqual(failed, {case.path for case in cases[:3]})
        self.assertEqual(results[2][1]['launch_error'], 'launch failed')
        write.assert_called_once()
        self.assertEqual(saved, [results])
        self.assertEqual(len(results), 4)

