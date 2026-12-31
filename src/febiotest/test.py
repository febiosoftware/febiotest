import sys
import time
from pathlib import Path
from subprocess import TimeoutExpired
from .baseline import compare_case, compare_results, load_gold_standard
from .errors import FEBioTestError
from .run import start_case
from .output import write_test_results
from .statistics import _collect_results, _snapshot_files, _source_path
from .recovery import RecoveryJournal
from .render import make_table_printer, _format_table_row, _table_colors

def _comparison_path(results_path):
    """Derive the companion report name from the suite results name."""
    name = results_path.name
    stem = name.removesuffix(".results.json") if name.endswith(".results.json") else results_path.stem
    return results_path.with_name(stem + ".comparison.txt")


def write_comparison_report(differences, report_path):
    """Write and display the failure-criterion comparison report."""
    report = [f"DIFFERENCE: {message}" for failing, message in differences if failing]
    if report:
        print("Differences from gold standard:")
        for line in report:
            print(f"  {line}")
    else:
        print("No failure-criterion differences.")
    report_path.write_text("\n".join(report or ["No failure-criterion differences."]) + "\n", encoding="utf-8")
    print(f"Comparison report written to: {report_path}")


def run_test_suite(settings, parallel=None, recover=False, force_color=False):
    """Run the test suite and report elapsed time."""
    start = time.monotonic()
    try:
        results_path = (getattr(settings, "output", None) or Path.cwd() / f"{settings.config_path.stem}.results.json").resolve()
        recovery_path = Path.cwd() / f"{settings.config_path.stem}.recovery.jsonl"
        if results_path == settings.config_path.resolve():
            raise FEBioTestError("Results file and configuration must have different paths")
        gold_path = settings.gold_standard.resolve() if settings.gold_standard is not None else None
        if gold_path is not None:
            if results_path == gold_path:
                raise FEBioTestError("Results file and gold standard must have different paths")
            if _comparison_path(results_path).resolve() == gold_path:
                raise FEBioTestError("Comparison report and gold standard must have different paths")
            if recovery_path.resolve() == gold_path:
                raise FEBioTestError("Recovery file and gold standard must have different paths")
        if results_path == recovery_path.resolve() or _comparison_path(results_path).resolve() == recovery_path.resolve():
            raise FEBioTestError("Results and comparison paths must differ from the recovery file")

        # Load the gold standard baseline if available and not in record mode.
        baseline = load_gold_standard(gold_path, settings.config_dir, settings.statistics) if gold_path is not None and not settings.record else None

        # Initialize the recovery journal for this test suite run.
        journal = RecoveryJournal(recovery_path, settings, recover)

        # Run all test cases and collect their results.
        try:
            failed_cases, cases_results = run_all_cases(settings, results_path, baseline, parallel, journal, force_color)
            status = finalize_results(settings, failed_cases, cases_results, baseline, results_path)
        finally:
            journal.close()
        recovery_path.unlink()
        return status
    finally:
        elapsed = time.monotonic() - start
        print(f"Test suite complete in {elapsed:.2f} seconds")

def run_all_cases(settings, results_path, baseline, parallel=None, journal=None, force_color=False) -> tuple[set, list]:
    """Run all test cases and collect their results."""
    table_printer = make_table_printer(settings.statistics, settings.cases, force_color)

    return _run_parallel(settings, results_path, baseline, table_printer,
                         1 if parallel is None else parallel, journal)


def _validate_case_outputs(settings, results_path, parallel):
    """Protect runner files and reject shared outputs when cases can overlap."""
    reserved = {
        results_path.resolve(): "results file",
        _comparison_path(results_path).resolve(): "comparison report",
        (Path.cwd() / f"{getattr(settings, 'config_path', results_path).stem}.recovery.jsonl").resolve(): "recovery file",
    }
    gold_standard = getattr(settings, "gold_standard", None)
    if gold_standard is not None:
        reserved[gold_standard.resolve()] = "gold standard"
    owners = {}
    for index, case in enumerate(settings.cases):
        paths = [_source_path(settings, case, rule) for rule in settings.statistics
                 if rule.get("rule") in ("file_size", "file_pattern", "file_hash")]
        if case.log is not None:
            paths.append(case.log.resolve())
        for path in paths:
            if path in reserved:
                raise FEBioTestError(
                    f"Case {case.identifier!r} uses the runner's {reserved[path]} as output: {path}"
                )
            if not parallel:
                continue
            owner_index, owner = owners.setdefault(path, (index, case))
            if owner_index != index:
                raise FEBioTestError(
                    f"Parallel cases {owner.identifier!r} and {case.identifier!r} share an output path: "
                    f"{path}. Use distinct paths or run one case at a time."
                )


def _run_parallel(settings, results_path, baseline, table_printer, limit, journal=None):
    """Run a bounded set of processes and publish each completed case."""
    if type(limit) is not int or limit < 1:
        raise ValueError("parallel process limit must be a positive integer")
    _validate_case_outputs(settings, results_path, parallel=limit > 1)
    recovered = journal.completed if journal else {}
    pending = iter((i, case) for i, case in enumerate(settings.cases) if i not in recovered)
    active = {}
    completed = {i: (settings.cases[i], results) for i, (results, _) in recovered.items()}
    failed = {settings.cases[i].path for i, (_, success) in recovered.items() if not success}

    for index, (results, _) in recovered.items():
        case = settings.cases[index]
        table_printer.print_row(_format_table_row(settings.statistics, case, results, baseline),
                                _table_colors(settings.statistics, case, results, baseline))

    def publish(index, case, results, success):
        if journal:
            journal.append(index, results, success)
        if not success:
            failed.add(case.path)
        completed[index] = (case, results)
        table_printer.print_row(_format_table_row(settings.statistics, case, results, baseline),
                                _table_colors(settings.statistics, case, results, baseline))

    def fill_slots():
        while len(active) < limit:
            entry = next(pending, None)
            if entry is None:
                return
            index, case = entry
            try:
                previous = _snapshot_files(settings, case)
                process, start = start_case(settings, case)
            except OSError as error:
                print(f"Unable to run {case.identifier}: {error}", file=sys.stderr)
                publish(index, case, {"febio_exit_code": None, "launch_error": str(error)}, False)
                continue
            active[index] = (case, process, start, previous)

    try:
        fill_slots()
        while active:
            finished = []
            # Timestamp all observed exits before collecting any results.
            for index, (case, process, start, previous) in list(active.items()):
                returncode = process.poll()
                if returncode is not None:
                    finished.append((index, case, previous, returncode, time.monotonic() - start))
                    del active[index]
            if not finished:
                time.sleep(0.05)
                continue

            if limit > 1:
                fill_slots()

            for index, case, previous, returncode, elapsed in finished:
                results, collected = _collect_results(settings, case, returncode, elapsed, previous)
                if returncode != 0:
                    print(f"FEBio exited with status {returncode}: {case.identifier}", file=sys.stderr)
                publish(index, case, results, returncode == 0 and collected)
            if limit == 1:
                # Serial cases can reuse outputs, so collect before starting the next case.
                fill_slots()
    finally:
        for case, process, _, _ in active.values():
            try:
                process.kill()
                process.wait(timeout=1)
            except (OSError, TimeoutExpired) as error:
                print(f"Unable to clean up {case.identifier}: {error}", file=sys.stderr)
    ordered = [completed[i] for i in sorted(completed)]
    write_test_results(settings, ordered, results_path, overwrite=True)
    return failed, ordered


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
    elif baseline is None:
        return 1 if failed_cases else 0
    else:
        # collect the differences between the current results and the baseline
        differences = compare_results(settings, cases_results, baseline)

        failed = bool(failed_cases) or any(failing for failing, _ in differences)
        report_path = _comparison_path(results_path)
        write_comparison_report(differences, report_path)

        # return appropriate exit code based on whether any test failed
        return 1 if failed else 0
