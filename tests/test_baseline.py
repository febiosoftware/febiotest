import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from febiotest.baseline import compare_results, load_gold_standard
from febiotest.types import Case


class BaselineTests(unittest.TestCase):
    def test_load_and_compare_baseline(self):
        with tempfile.TemporaryDirectory() as directory:
            config_dir = Path(directory)
            baseline_path = config_dir / "baseline.json"
            baseline_path.write_text(json.dumps({
                "format_version": 1,
                "statistics": [{"name": "iterations", "fail_on_difference": True}, {"name": "missing", "fail_on_difference": False}],
                "cases": [{"input": "model.feb", "results": [5, None]}],
            }), encoding="utf-8")
            baseline = load_gold_standard(baseline_path, config_dir)
            case = Case((config_dir / "model.feb").resolve(), "model.feb")
            settings = SimpleNamespace(statistics=[{"name": "iterations"}],
                                       filename_filter=None, category_filter=None)

            self.assertEqual(compare_results(settings, [(case, {"iterations": 5})], baseline), [])
            self.assertEqual(compare_results(settings, [(case, {"iterations": 6})], baseline),
                             [(True, "model.feb: iterations: expected 5; actual 6")])


import re
from febiotest.errors import FEBioTestError


class AdditionalBaselineTests(unittest.TestCase):
    def test_baseline_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'gold.json'
            with self.assertRaises(FEBioTestError):
                load_gold_standard(path, root)
            path.write_text('{')
            with self.assertRaises(FEBioTestError):
                load_gold_standard(path, root)
            for data in ({'format_version': 2, 'cases': []}, {'format_version': 1, 'cases': []},
                         {'format_version': 1, 'statistics': ['x', 'x'], 'cases': []},
                         {'format_version': 1, 'statistics': [{'name': 'x'}], 'cases': []},
                         {'format_version': 1, 'statistics': [{'name': 'x', 'fail_on_difference': 1}], 'cases': []},
                         {'format_version': 1, 'statistics': [{'name': 'x', 'fail_on_difference': True}, {'name': 'x', 'fail_on_difference': False}], 'cases': []},
                         {'format_version': 1, 'statistics': [{'name': 'x', 'fail_on_difference': True}], 'cases': [{'input': 'a', 'results': []}]},
                         {'format_version': 1, 'statistics': [], 'cases': [{}]},
                         {'format_version': 1, 'statistics': [], 'cases': [{'input': 'a', 'results': []}, {'input': './a', 'results': []}]}):
                path.write_text(json.dumps(data))
                with self.subTest(data=data), self.assertRaises(ValueError):
                    load_gold_standard(path, root)

    def test_baseline_missing_cases_keys_and_filters(self):
        a, b = Case(Path('a.feb'), 'a.feb'), Case(Path('b.feb'), 'b.feb')
        baseline = {a.path: {'input': 'a.feb', 'category': 'one', 'results': {'old': 1}}, b.path: {'input': 'b.feb', 'category': 'two', 'results': {}}}
        settings = SimpleNamespace(statistics=[], filename_filter=None, category_filter=None)
        differences = compare_results(settings, [(a, {'new': 2})], baseline)
        self.assertEqual(len(differences), 3)
        self.assertTrue(any('missing from gold standard' in message for _, message in differences))
        self.assertTrue(any('missing from run' in message for _, message in differences))
        self.assertTrue(any('missing from current suite' in message for _, message in differences))
        self.assertIn('no gold standard case', compare_results(settings, [(Case(Path('c.feb'), 'c.feb'), {})], {})[0][1])
        settings.filename_filter = re.compile('a')
        settings.category_filter = 'one'
        self.assertEqual(compare_results(settings, [(a, {'old': 1})], baseline), [])
