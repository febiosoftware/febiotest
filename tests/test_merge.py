import json
import tempfile
import unittest
from pathlib import Path

from febiotest.errors import FEBioTestError
from febiotest.merge import merge_results


class MergeTests(unittest.TestCase):
    def test_merge_and_reorder(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            rules = [{'name': n, 'rule': 'test', 'fail_on_difference': True} for n in ('a', 'b')]
            def save(path, statistics, cases):
                path.write_text(json.dumps({'format_version': 1, 'statistics': statistics, 'cases': cases}), encoding='utf-8')
            baseline, results, output = (root / n for n in ('gold.json', 'results.json', 'new.json'))
            save(baseline, rules, [{'input': 'one', 'results': [1, 2]}, {'input': 'keep', 'results': [3, 4]}])
            save(results, rules[::-1], [{'input': 'one', 'results': [8, 7]}, {'input': 'new', 'results': [6, 5]}])
            merge_results(results, baseline, output)
            cases = json.loads(output.read_text(encoding='utf-8'))['cases']
            self.assertEqual([(c['input'], c['results']) for c in cases], [('one', [7, 8]), ('keep', [3, 4]), ('new', [5, 6])])
            merge_results(results, baseline, overwrite=True)
            self.assertEqual(json.loads(baseline.read_text(encoding='utf-8'))['cases'], cases)

    def test_rejects_failure_and_incompatible_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline, results = root / 'gold.json', root / 'results.json'
            rule = {'name': 'a', 'rule': 'test', 'fail_on_difference': True}
            data = {'format_version': 1, 'statistics': [rule], 'cases': [{'input': 'a', 'results': [1]}]}
            baseline.write_text(json.dumps(data), encoding='utf-8')
            data['cases'][0]['launch_error'] = 'failed'
            results.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(FEBioTestError):
                merge_results(results, baseline, overwrite=True)
            data['statistics'][0]['rule'] = 'different'
            results.write_text(json.dumps(data), encoding='utf-8')
            with self.assertRaises(FEBioTestError):
                merge_results(results, baseline, overwrite=True)
