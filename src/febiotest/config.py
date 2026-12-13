import re
import tomllib
from .errors import FEBioTestError
from .types import Case, Settings
from .user_config import select_executable

def _compile_filter(filter_str):
    """Compile the filter regular expression."""
    if filter_str is None:
        return None
    try:
        return re.compile(filter_str)
    except re.error as error:
        raise FEBioTestError(f"invalid --filter regular expression: {error}")

def _read_config(config_path):
    """Read the TOML configuration file."""
    try:
        with config_path.open("rb") as config_file:
            return tomllib.load(config_file)
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise FEBioTestError(f"Failed to load config file: {error}")


def _check_options(table, allowed, location):
    if isinstance(table, dict):
        unknown = sorted(set(table) - allowed)
        if unknown:
            raise FEBioTestError(f"Unrecognized option(s) in {location}: " + ", ".join(repr(key) for key in unknown))


def _check_suite_options(config):
    """Check all suite entries, including cases excluded by filters."""
    _check_options(config, {"febio", "cases", "statistics", "environment"}, "suite")
    _check_options(config.get("febio"), {"args", "task"}, "[febio]")
    cases = config.get("cases")
    if isinstance(cases, list):
        for group_index, group in enumerate(cases, 1):
            location = f"[[cases]] entry {group_index}"
            _check_options(group, {"category", "files"}, location)
            if isinstance(group, dict) and isinstance(group.get("files"), list):
                for file_index, entry in enumerate(group["files"], 1):
                    _check_options(entry, {"input", "options"}, f"{location}, files entry {file_index}")
    statistics = config.get("statistics")
    if isinstance(statistics, list):
        fields = {
            "process_runtime": set(),
            "file_size": {"source"},
            "file_hash": {"source", "normalize"},
            "file_pattern": {"source", "pattern", "type", "occurrence"},
        }
        for index, rule in enumerate(statistics, 1):
            if isinstance(rule, dict):
                kind = rule.get("rule")
                specific = fields.get(kind, set().union(*fields.values())) if isinstance(kind, str) else set().union(*fields.values())
                _check_options(rule, {"name", "rule", "fail_on_difference"} | specific,
                               f"[[statistics]] entry {index} ({rule.get('name', '<unnamed>')!r})")


def _validate_config(config):
    """Validate the structure and contents of the configuration."""
    if "cases" not in config:
        raise FEBioTestError("Missing 'cases' section in configuration")
    _check_suite_options(config)
    # Validate the rule for each statistic
    names = set()
    for rule in config.get("statistics", []):
        name = rule.get("name")
        if not isinstance(name, str) or not name.strip() or name in names or name in {"febio_exit_code", "collection_error", "launch_error"}:
            raise FEBioTestError("Statistic names must be nonempty, unique, and not reserved diagnostic names")
        names.add(name)
        if not isinstance(rule.get("rule"), str) or not rule["rule"].strip():
            raise FEBioTestError(f"Statistic {rule.get('name', '<unnamed>')!r}: rule must be a nonempty string")
        if rule["rule"] in ("file_size", "file_pattern", "file_hash") and (not isinstance(rule.get("source"), str) or not rule["source"].strip()):
            raise FEBioTestError(f"Statistic {rule.get('name', '<unnamed>')!r}: {rule['rule']} source must be a nonempty path")
        if rule["rule"] == "file_hash" and type(rule.get("normalize")) is not bool:
            raise FEBioTestError(f"Statistic {name!r}: file_hash normalize must be true or false")
        if not isinstance(rule.get("fail_on_difference", True), bool):
            raise FEBioTestError(f"Statistic {rule.get('name', '<unnamed>')!r}: fail_on_difference must be true or false")
    # validate that the FEBio arguments are a list of strings
    febio_config = config.get("febio", {})
    if not isinstance(febio_config, dict):
        raise FEBioTestError("febio must be a table")
    arguments = febio_config.get("args", [])
    if not isinstance(arguments, list) or not all(isinstance(arg, str) for arg in arguments):
        raise FEBioTestError("febio.args must be a list of strings")    

    # Validate the environment section if present.
    environment = config.get("environment", {})
    if not isinstance(environment, dict) or not all(
        isinstance(name, str) and name.strip() and "=" not in name and "\0" not in name
        and ((isinstance(value, str) and "\0" not in value) or type(value) is int)
        for name, value in environment.items()
    ):
        raise FEBioTestError("environment must be a table of valid variable names and string or integer values")

def _extract_cases(config, config_path, args):
    """Extract and validate test cases from the configuration."""
    cases = []
    identifiers = set()
    # see if we have a task
    task = config.get("febio", {}).get("task")
    if task is not None and (not isinstance(task, str) or not task.strip()):
        raise FEBioTestError("febio.task must be a nonempty string if specified")

    # Iterate over each group of test cases in the configuration.
    for group in config.get("cases", []):

        # Validate the category field for the current group.
        category = group["category"]
        if not isinstance(category, str) or not category.strip():
            raise FEBioTestError("case category must be a nonempty string")
        
        # Apply the category filter if specified.
        if args.category is not None and category != args.category:
            continue

        # Validate the files field for the current group.
        files = group["files"]
        if not isinstance(files, list):
            raise FEBioTestError(f"case files for {category!r} must be a list of case entries")

        # Iterate over each file in the current group and create a Case object.
        for entry in files:
            if not isinstance(entry, dict) or "input" not in entry:
                raise FEBioTestError(f"case entry for {category!r} must be a table with an input path")
            filename = entry["input"]
            if not isinstance(filename, str) or not filename.strip():
                raise FEBioTestError(f"case input for {category!r} must be a nonempty path")
            path = (config_path.parent / filename).resolve()
            # Reject duplicate paths so a case cannot silently overwrite another.
            if path in identifiers:
                raise FEBioTestError(f"Duplicate case path: {filename}")
            identifiers.add(path)

            # read and validate the options field for the current case entry
            options = entry.get("options")
            if options is not None and task is None:
                raise FEBioTestError(f"case options for {category!r} require a task to be specified")
            if options is not None and (not isinstance(options, str) or not options.strip()):
                raise FEBioTestError(f"case options for {category!r} must be a nonempty path if specified")
            options = (config_path.parent / options).resolve() if options is not None else None

            # Determine the log file path based on the task and options file.
            # If an options file is present, FEBio uses the options file name to determine the log file name.
            # Otherwise, the log file is based on the FEBio input file name.
            log_path = None
            if task is not None and options is not None:
                log_path = (config_path.parent / options).resolve().with_suffix(".log")
            else:
                log_path = path.with_suffix(".log")

            cases.append(Case(path, filename, category, options, log_path))

    return cases

def load_config(args):
    """Process project configuration file."""

    # First, check the command line filter argument for validity. 
    # We do this first so any invalid filter is caught before processing the configuration file.
    filename_filter = _compile_filter(args.filter)

    # Resolve configuration paths from the caller's working directory and read the TOML config file.
    config_path = args.config.resolve()
    print(f"Using config file: {config_path}")
    config = _read_config(config_path)

    # Now that we've read in the configuration, let's do some validation
    _validate_config(config)
    if not config.get("statistics") and (args.record or args.baseline):
        raise FEBioTestError("Recording or comparing a baseline requires at least one statistic")
 
    executable, configuration = select_executable(args.febio)
    if configuration:
        print(f"Using FEBio configuration: {configuration}")
    print(f"Using FEBio executable: {executable}")

    # See if the task is specified in the configuration.
    task = config.get("febio", {}).get("task")
    if task is not None and (not isinstance(task, str) or not task.strip()):
        raise FEBioTestError("febio.task must be a nonempty string if specified")

    # Extract and validate the test cases from the configuration.
    cases = _extract_cases(config, config_path, args)

    # Ensure that at least one test case has been configured.
    if not cases:
        raise FEBioTestError("No cases configured for the suite")

    # Apply the filename filter if specified.
    if filename_filter is not None:
        cases = [case for case in cases if filename_filter.search(case.path.name)]
        if not cases:
            raise FEBioTestError(f"No cases match filter {args.filter!r}")
        
    # Command-line paths are relative to the caller's working directory.
    gold_standard = args.record or args.baseline
    if gold_standard is not None:
        gold_standard = gold_standard.resolve()
        print(f"Using gold standard: {gold_standard}")
    if args.record and gold_standard.exists() and not args.overwrite:
        raise FEBioTestError(f"Gold standard already exists: {gold_standard}; use --overwrite to replace it")

    # Return the fully constructed settings object.
    arguments = config.get("febio", {}).get("args", [])
    return Settings(executable, arguments, task, cases, config.get("statistics", []),
                    args.record, gold_standard, args.overwrite, config_path.parent, filename_filter, args.category, config_path,
                    {name: str(value) for name, value in config.get("environment", {}).items()}, args.output, configuration)
