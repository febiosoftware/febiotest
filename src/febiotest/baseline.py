import json

from .errors import FEBioTestError


def load_gold_standard(path, config_dir):
    """Read and validate the baseline, indexing cases by resolved input path."""
    try:
        with path.open(encoding="utf-8") as file:
            baseline = json.load(file)
    except Exception as e:
        raise FEBioTestError(f"Failed to load gold standard: {e}")
    
    if not isinstance(baseline, dict) or baseline.get("format_version") != 1 or not isinstance(baseline.get("cases"), list):
        raise ValueError("Invalid or unsupported gold standard format")
    cases = {}
    for entry in baseline["cases"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("input"), str) or not isinstance(entry.get("results"), dict):
            raise ValueError("Invalid case in gold standard")
        case_path = (config_dir / entry["input"]).resolve()
        if case_path in cases:
            raise ValueError(f"Duplicate case in gold standard: {entry['input']}")
        cases[case_path] = entry
    return cases


def compare_case(settings, case, actual, baseline):
    """Report baseline differences for one case."""
    policies = {rule["name"]: rule.get("fail_on_difference", True) for rule in settings.statistics}
    differences = []
    expected_case = baseline.get(case.path)
    if expected_case is None:
        differences.append((True, f"{case.identifier}: no gold standard case"))
        return differences
    expected = expected_case["results"]
    # Diagnostic fields are reported separately, not treated as statistics.
    keys = (expected.keys() | actual.keys()) - {"collection_error", "launch_error"}
    for key in sorted(keys):
        failing = policies.get(key, True)
        if key not in expected:
            message = f"{case.identifier}: {key}: missing from gold standard; actual {actual[key]!r}"
        elif key not in actual:
            message = f"{case.identifier}: {key}: expected {expected[key]!r}; missing from run"
        elif expected[key] != actual[key]:
            message = f"{case.identifier}: {key}: expected {expected[key]!r}; actual {actual[key]!r}"
        else:
            continue
        differences.append((failing, message))
    return differences


def compare_results(settings, cases_results, baseline):
    """Report differences using each statistic's configured failure policy."""
    differences = []
    seen = set()
    for case, actual in cases_results:
        seen.add(case.path)
        differences.extend(compare_case(settings, case, actual, baseline))
    for path, entry in baseline.items():
        # Unselected baseline cases are not missing from a filtered run.
        if path not in seen and (settings.filename_filter is None or settings.filename_filter.search(path.name)) and (settings.category_filter is None or settings.category_filter == entry.get("category")):
            differences.append((True, f"{entry['input']}: missing from current suite"))
    return differences
