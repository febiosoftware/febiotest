"""Recreate a comparison report from saved result files."""
from types import SimpleNamespace

from .baseline import compare_results, load_results, validate_statistic_coverage
from .errors import FEBioTestError
from .test import _comparison_path, write_comparison_report


def compare_saved_results(results_path, baseline_path):
    """Compare saved results against a baseline and generate a comparison report."""
    report_path = _comparison_path(results_path)
    try:
        for source in (results_path, baseline_path):
            if report_path.resolve() == source.resolve() or (report_path.exists() and source.exists() and report_path.samefile(source)):
                raise FEBioTestError(f"Comparison report would overwrite an input file: {source}")
        rules, entries = load_results(results_path)
        baseline_rules, baseline = load_results(baseline_path)
        validate_statistic_coverage(rules, baseline_rules)
        settings = SimpleNamespace(statistics=rules, filename_filter=None, category_filter=None)
        cases = [(SimpleNamespace(path=identifier, identifier=identifier), entry["results"])
                 for identifier, entry in entries.items()]
        differences = compare_results(settings, cases, baseline)
        required = [rule["name"] for rule in rules if rule["fail_on_difference"]]
        failed_run = any(
            "launch_error" in result or
            ("febio_exit_code" in result and result["febio_exit_code"] != 0) or
            ("collection_error" in result and any(name not in result for name in required))
            for _, result in cases)
        write_comparison_report(differences, report_path)
        return 1 if failed_run or any(failing for failing, _ in differences) else 0
    except (OSError, ValueError) as error:
        raise FEBioTestError(f"Unable to compare results: {error}") from error
