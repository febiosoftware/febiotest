import json

from .errors import FEBioTestError


def load_gold_standard(path, config_dir, required_statistics=None):
    """Read and validate the baseline, indexing cases by resolved input path."""
    statistics, cases = load_results(path, config_dir)
    if required_statistics is not None:
        validate_statistic_coverage(required_statistics, statistics)
    return cases


def load_results(path, config_dir=None):
    """Read a results file, indexing by identifier or by resolved input path."""
    try:
        with path.open(encoding="utf-8") as file:
            baseline = json.load(file)
    except Exception as e:
        raise FEBioTestError(f"Failed to load results file {path}: {e}") from e
    
    if not isinstance(baseline, dict) or baseline.get("format_version") != 1 or not isinstance(baseline.get("cases"), list):
        raise ValueError("Invalid or unsupported gold standard format")
    statistics = baseline.get("statistics")
    if (not isinstance(statistics, list) or any(
            not isinstance(rule, dict) or not isinstance(rule.get("name"), str)
            or not rule["name"].strip() or not isinstance(rule.get("rule"), str)
            or not rule["rule"].strip() or type(rule.get("fail_on_difference")) is not bool
            or (rule["rule"] == "file_hash" and type(rule.get("normalize")) is not bool)
            for rule in statistics)):
        raise ValueError("Invalid statistics in gold standard")
    names = [rule["name"] for rule in statistics]
    if (any(not name.strip() for name in names)
            or len(set(names)) != len(names)
            or any(name in {"febio_exit_code", "collection_error", "launch_error"} for name in names)):
        raise ValueError("Invalid statistics in gold standard")
    cases = {}
    for entry in baseline["cases"]:
        if (not isinstance(entry, dict) or not isinstance(entry.get("input"), str)
                or not isinstance(entry.get("results"), list) or len(entry["results"]) != len(names)):
            raise ValueError("Invalid case in gold standard")
        case_path = (config_dir / entry["input"]).resolve() if config_dir is not None else entry["input"]
        if case_path in cases:
            raise ValueError(f"Duplicate case in gold standard: {entry['input']}")
        results = {name: value for name, value in zip(names, entry["results"]) if value is not None}
        for key in ("febio_exit_code", "collection_error", "launch_error"):
            if key in entry:
                results[key] = entry[key]
        cases[case_path] = {**entry, "results": results, "_statistics": {rule["name"]: rule for rule in statistics}}
    return statistics, cases


def validate_statistic_coverage(statistics, baseline_statistics):
    """Require the baseline to define every statistic in the current results."""
    baseline_names = {rule["name"] for rule in baseline_statistics}
    missing = [rule["name"] for rule in statistics if rule["name"] not in baseline_names]
    if missing:
        raise FEBioTestError("Baseline is missing statistics: " + ", ".join(repr(name) for name in missing))


def hash_normalization_differs(rule, expected_case):
    """Check the saved baseline rule when comparing a file hash."""
    if rule.get("rule") != "file_hash" or "_statistics" not in expected_case:
        return False
    expected_rule = expected_case["_statistics"].get(rule["name"])
    return (expected_rule is not None and expected_rule.get("rule") == "file_hash"
            and rule["normalize"] != expected_rule["normalize"])


def compare_case(settings, case, actual, baseline):
    """Report baseline differences for one case."""
    policies = {rule["name"]: rule.get("fail_on_difference", True) for rule in settings.statistics}
    rules = {rule["name"]: rule for rule in settings.statistics}
    differences = []
    expected_case = baseline.get(case.path)
    if expected_case is None:
        differences.append((True, f"{case.identifier}: no gold standard case"))
        return differences
    expected = expected_case["results"]
    # Diagnostic fields are reported separately, not treated as statistics.
    keys = (expected.keys() | actual.keys()) & (rules.keys() | {"febio_exit_code"})
    for key in sorted(keys):
        failing = policies.get(key, True)
        if key not in expected:
            message = f"{case.identifier}: {key}: missing from gold standard; actual {actual[key]!r}"
        elif key not in actual:
            message = f"{case.identifier}: {key}: expected {expected[key]!r}; missing from run"
        elif key in rules and hash_normalization_differs(rules[key], expected_case):
            expected_normalize = expected_case["_statistics"][key]["normalize"]
            message = (f"{case.identifier}: {key}: expected {expected[key]!r} (normalize={expected_normalize}); "
                       f"actual {actual[key]!r} (normalize={rules[key]['normalize']})")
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
