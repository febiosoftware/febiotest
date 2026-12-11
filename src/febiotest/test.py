import sys
import time
from pathlib import Path
from .baseline import compare_case, compare_results, load_gold_standard
from .run import run_case
from .output import write_test_results
from .TablePrinter import TablePrinter
from .statistics import _collect_results, _snapshot_files


def run_test_suite(settings):
    """Run the test suite and report elapsed time."""
    start = time.monotonic()
    try:
        baseline = None if settings.record else load_gold_standard(settings.gold_standard, settings.config_dir)
        results_path = Path.cwd() / "test_results.json"
        if results_path.resolve() == settings.gold_standard.resolve():
            raise ValueError("Results file and gold standard must have different paths")
        failed_cases, cases_results = run_all_cases(settings, results_path, baseline)
        return finalize_results(settings, failed_cases, cases_results, baseline, results_path)
    finally:
        elapsed = time.monotonic() - start
        print(f"Test suite complete in {elapsed:.2f} seconds")


def _table_colors(rules, case, results, baseline):
    """Choose colors from the same per-statistic comparison policies as the report."""
    if baseline is None:
        return [None] * (len(rules) + 1)
    expected = baseline.get(case.path, {}).get("results", {})
    colors = [None]
    for rule in rules:
        name = rule["name"]
        matches = name in results and name in expected and results[name] == expected[name]
        colors.append("32" if matches else "31" if rule.get("fail_on_difference", True) else "33")
    return colors


def _format_table_row(rules, case, results, baseline=None):
    """Formats table rows for display, including differences from the baseline."""

    def format_value(rule, value):
        if value is None:
            return "N/A"
        # Format elapsed time for display without rounding the stored result.
        if rule.get("rule") == "process_runtime":
            return f"{value:.2f}"
        return str(value)

    def display_value(rule, results, expected):
        name = rule["name"]
        value = results.get(name)
        displayed = format_value(rule, value)
        # Record mode has no baseline; run mode marks missing values as N/A.
        if expected is not None and (name not in results or name not in expected or value != expected[name]):
            baseline_value = expected.get(name)
            if (type(value) is int and type(baseline_value) is int
                    and rule.get("type") != "float" and rule.get("rule") != "process_runtime"):
                displayed += f"({value - baseline_value:+d})"
            else:
                displayed += f" ({format_value(rule, baseline_value)})"
        return displayed

    expected = None if baseline is None else baseline.get(case.path, {}).get("results", {})
    row = [case.path.stem, *(display_value(rule, results, expected) for rule in rules)]

    return row

def run_all_cases(settings, results_path, baseline) -> tuple[set, list]:
    """Run all test cases and collect their results."""

    # Prepare to collect results for each test case.
    cases_results = []
    failed_cases = set()

    # create the table printer for displaying results
    table_printer = TablePrinter(num_columns=len(settings.statistics) + 1)  # +1 for file column
    table_printer.set_color_enabled(True)
    table_printer.set_alignments(["left"] + ["right"] * len(settings.statistics))
    headers = ["File", *(rule["name"] + ("" if rule.get("fail_on_difference", True) else "*") for rule in settings.statistics)]
    table_printer.set_headers(headers)

    # Determine the width of the file column for displaying results by finding the longest case filename stem.
    file_width = max(len(case.path.stem) for case in settings.cases)
    table_printer.set_column_width(0, file_width)

    # Print and flush the heading before the first FEBio process starts.
    table_printer.print_headers()

    # Iterate over each test case and run it, collecting results.
    for case in settings.cases:
        try:
            previous_files = _snapshot_files(settings, case)
            returncode, elapsed = run_case(settings, case)
            results, collected = _collect_results(settings, case, returncode, elapsed, previous_files)
            if returncode != 0:
                print(f"FEBio exited with status {returncode}: {case.identifier}", file=sys.stderr)
            if returncode != 0 or not collected:
                failed_cases.add(case.path)
        except OSError as error:
            # A launch error has no exit code and must not process an old log.
            print(f"Unable to run {case.identifier}: {error}", file=sys.stderr)
            results = {"febio_exit_code": None, "launch_error": str(error)}
            failed_cases.add(case.path)
        cases_results.append((case, results))

        # Save before displaying the row, so displayed results are also on disk.
        write_test_results(settings, cases_results, results_path, overwrite=True)

        # Print the results for the current test case immediately after it finishes.
        row = _format_table_row(settings.statistics, case, results, baseline)
        colors = _table_colors(settings.statistics, case, results, baseline)
        table_printer.print_row(row, colors)

    return failed_cases, cases_results


def finalize_results(settings, failed_cases, cases_results, baseline, results_path):
    """Report the completed run and write its gold standard or comparison."""
    # We have finished running all test cases; now report the overall results.
    print(f"Results written to: {results_path}")

    failed_cases = set(failed_cases)
    if baseline is not None:
        failed_cases.update(case.path for case, actual in cases_results
                            if any(failing for failing, _ in compare_case(settings, case, actual, baseline)))
    elif settings.record:
        failed_cases.update(case.path for case, actual in cases_results if "collection_error" in actual)
    total = len(cases_results)
    print(f"Test cases: {total} run, {total - len(failed_cases)} passed, {len(failed_cases)} failed")

    # If recording is enabled, handle writing the gold standard.
    if settings.record:
        # Never replace an approved baseline with failed or incomplete results.
        if failed_cases or any("collection_error" in result for _, result in cases_results):
            print("Gold standard not written because one or more cases failed.", file=sys.stderr)
            return 1

        write_test_results(settings, cases_results, settings.gold_standard, settings.overwrite)
        print(f"Gold standard written to: {settings.gold_standard}")
        return 0
    else:
        # collect the differences between the current results and the baseline
        differences = compare_results(settings, cases_results, baseline)

        # Write summary to console. Show only differences that affect the run's pass/fail status.
        report = [f"DIFFERENCE: {message}" for failing, message in differences if failing]
        if report:
            print("Differences from gold standard:")
            for line in report:
                print(f"  {line}")
        else:
            print("No failure-criterion differences.")

        # write comparison report to file
        failed = bool(failed_cases) or any(failing for failing, _ in differences)
        report_path = results_path.parent / "comparison_report.txt"
        report_path.write_text("\n".join(report or ["No failure-criterion differences."]) + "\n", encoding="utf-8")
        print(f"Comparison report written to: {report_path}")

        # return appropriate exit code based on whether any test failed
        return 1 if failed else 0
