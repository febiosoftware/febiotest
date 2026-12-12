"""Merge saved results into a gold standard."""
import json
from datetime import datetime, timezone

from .baseline import load_results
from .errors import FEBioTestError
from .output import write_json


def merge_results(results_path, baseline_path, output_path=None, overwrite=False):
    try:
        rules, results = load_results(results_path)
        baseline_rules, baseline = load_results(baseline_path)
        if {r['name']: r for r in rules} != {r['name']: r for r in baseline_rules}:
            raise ValueError('Statistic definitions differ between results and baseline')
        for identifier, entry in results.items():
            values = entry['results']
            if ('launch_error' in values or 'collection_error' in values or
                    values.get('febio_exit_code', 0) != 0):
                raise ValueError(f'Cannot merge failed or incomplete case: {identifier}')
        destination = baseline_path if overwrite else output_path
        if destination is None:
            raise ValueError('Specify an output or overwrite the baseline')
        def same(a, b):
            return a.resolve() == b.resolve() or (a.exists() and b.exists() and a.samefile(b))
        if same(destination, results_path) or (not overwrite and same(destination, baseline_path)):
            raise ValueError('Output must not overwrite an input file')
        with baseline_path.open(encoding='utf-8') as file:
            merged = json.load(file)
        with results_path.open(encoding='utf-8') as file:
            incoming = json.load(file)
        order = [r['name'] for r in baseline_rules]
        source_order = [r['name'] for r in rules]
        incoming_cases = {}
        for entry in incoming['cases']:
            entry = dict(entry)
            values = dict(zip(source_order, entry['results']))
            entry['results'] = [values[name] for name in order]
            incoming_cases[entry['input']] = entry
        updated = len(baseline.keys() & results.keys())
        added = len(results) - updated
        merged['cases'] = [incoming_cases.pop(case['input'], case) for case in merged['cases']]
        merged['cases'].extend(incoming_cases.values())
        merged['created_at'] = datetime.now(timezone.utc).isoformat()
        write_json(destination, merged, overwrite)
        print(f"Merged {len(results)} cases: {updated} updated, {added} added, {len(baseline) - updated} retained.")
        return 0
    except (OSError, ValueError) as error:
        raise FEBioTestError(f'Unable to merge results: {error}') from error
