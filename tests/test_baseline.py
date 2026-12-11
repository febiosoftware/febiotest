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
                "cases": [{"input": "model.feb", "results": {"iterations": 5}}],
            }), encoding="utf-8")
            baseline = load_gold_standard(baseline_path, config_dir)
            case = Case((config_dir / "model.feb").resolve(), "model.feb")
            settings = SimpleNamespace(statistics=[{"name": "iterations"}],
                                       filename_filter=None, category_filter=None)

            self.assertEqual(compare_results(settings, [(case, {"iterations": 5})], baseline), [])
            self.assertEqual(compare_results(settings, [(case, {"iterations": 6})], baseline),
                             [(True, "model.feb: iterations: expected 5; actual 6")])
