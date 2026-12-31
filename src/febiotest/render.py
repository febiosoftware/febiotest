"""Render saved results without running FEBio."""
import re
from pathlib import Path
from .baseline import load_results, validate_statistic_coverage
from .errors import FEBioTestError
from .types import Case
from .TablePrinter import TablePrinter
from .baseline import hash_normalization_differs

def _status(results):
    exit_code = results.get("febio_exit_code")
    return ("fail" if "launch_error" in results else
            "N/A" if exit_code is None else "normal" if exit_code == 0 else "error")

def _table_colors(rules, case, results, baseline):
    """Choose colors from the same per-statistic comparison policies as the report."""
    status_color = "32" if _status(results) == "normal" else "31"
    if baseline is None:
        return [None, status_color] + [None] * len(rules)
    expected_case = baseline.get(case.path, {})
    expected = expected_case.get("results", {})
    colors = [None, status_color]
    for rule in rules:
        name = rule["name"]
        matches = (name in results and name in expected and results[name] == expected[name]
                   and not hash_normalization_differs(rule, expected_case))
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

    def display_value(rule, results, expected, expected_case):
        name = rule["name"]
        value = results.get(name)
        if rule.get("rule") == "file_hash":
            if value is None or (expected is not None and expected.get(name) is None):
                return "N/A"
            if expected is not None:
                return "pass" if value == expected[name] and not hash_normalization_differs(rule, expected_case) else "fail"
            header = name + ("" if rule.get("fail_on_difference", True) else "*")
            return str(value)[:max(4, len(header) + 2)]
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

    expected_case = {} if baseline is None else baseline.get(case.path, {})
    expected = None if baseline is None else expected_case.get("results", {})
    row = [case.path.stem, _status(results), *(display_value(rule, results, expected, expected_case) for rule in rules)]

    return row

def make_table_printer(statistics, cases, force_color=False):
    """Create the table shared by live runs and saved results."""
    table_printer = TablePrinter(num_columns=len(statistics) + 2)
    table_printer.set_color_enabled(True, force=force_color)
    table_printer.set_alignments(["left", "right"] + ["right"] * len(statistics))
    headers = ["File", "Status", *(rule["name"] + ("" if rule.get("fail_on_difference", True) else "*") for rule in statistics)]
    table_printer.set_headers(headers)
    for index, rule in enumerate(statistics, 2):
        if rule.get("rule") == "file_hash":
            table_printer.set_column_width(index, max(4, table_printer.widths[index]))

    # Determine the width of the file column for displaying results by finding the longest case filename stem.
    file_width = max((len(case.path.stem) for case in cases), default=len("File"))
    table_printer.set_column_width(0, file_width)

    # Print and flush the heading before the first FEBio process starts.
    table_printer.print_headers()
    return table_printer

def print_results(results_path, baseline_path=None, filter=None, force_color=False):
    """Print the saved cases and, optionally, their baseline differences."""
    try:
        filename_filter = None if filter is None else re.compile(filter)
    except re.error as error:
        raise FEBioTestError(f"invalid --filter regular expression: {error}") from error
    try:
        rules, entries = load_results(results_path)
        baseline_entries = None
        if baseline_path is not None:
            baseline_rules, baseline_entries = load_results(baseline_path)
            validate_statistic_coverage(rules, baseline_rules)
    except (FEBioTestError, ValueError) as error:
        raise FEBioTestError(f"Unable to read results: {error}") from error

    selected_entries = ((identifier, entry) for identifier, entry in entries.items()
                        if filename_filter is None or filename_filter.search(Path(identifier).name))
    selected_entries = dict(selected_entries)
    cases = [Case(Path(identifier), identifier, entry.get("category"))
             for identifier, entry in selected_entries.items()]
    # The saved identifiers, not the files' locations, identify matching cases.
    table = make_table_printer(rules, cases, force_color)
    for case, entry in zip(cases, selected_entries.values()):
        baseline = (None if baseline_entries is None else
                    {case.path: baseline_entries[case.identifier]} if case.identifier in baseline_entries else {})
        table.print_row(_format_table_row(rules, case, entry["results"], baseline),
                        _table_colors(rules, case, entry["results"], baseline))
    return 0
