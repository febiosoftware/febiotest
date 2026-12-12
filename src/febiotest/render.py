"""Render saved results without running FEBio."""
from pathlib import Path

from .baseline import load_results, validate_statistic_coverage
from .errors import FEBioTestError
from .test import _format_table_row, _table_colors, make_table_printer
from .types import Case


def print_results(results_path, baseline_path=None):
    """Print the saved cases and, optionally, their baseline differences."""
    try:
        rules, entries = load_results(results_path)
        baseline_entries = None
        if baseline_path is not None:
            baseline_rules, baseline_entries = load_results(baseline_path)
            validate_statistic_coverage(rules, baseline_rules)
    except (FEBioTestError, ValueError) as error:
        raise FEBioTestError(f"Unable to read results: {error}") from error

    cases = [Case(Path(identifier), identifier, entry.get("category"))
             for identifier, entry in entries.items()]
    # The saved identifiers, not the files' locations, identify matching cases.
    table = make_table_printer(rules, cases)
    for case, entry in zip(cases, entries.values()):
        baseline = (None if baseline_entries is None else
                    {case.path: baseline_entries[case.identifier]} if case.identifier in baseline_entries else {})
        table.print_row(_format_table_row(rules, case, entry["results"], baseline),
                        _table_colors(rules, case, entry["results"], baseline))
    return 0
