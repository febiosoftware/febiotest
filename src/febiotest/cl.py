import argparse
import re
from pathlib import Path
from .errors import FEBioTestError

def _build_parser():
    """Build the command-line argument parser for febiotest."""

    parser = argparse.ArgumentParser(description="Run FEBio test suites.")
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create a draft suite configuration")
    create.add_argument("output", type=Path, help="path to the TOML file to create")
    create.add_argument("--glob", default="*.feb", help="file search pattern (default: *.feb)")
    create.add_argument("--template", help="built-in template name or path to a TOML template")
    create.add_argument("--overwrite", action="store_true", help="replace an existing output file")
    add_cases = commands.add_parser("add", help="add files to a suite configuration")
    add_cases.add_argument("config", type=Path, help="path to the existing TOML suite")
    add_cases.add_argument("--glob", required=True, help="file search pattern")
    add_cases.add_argument("--category", required=True, help="category for the added files")
    run = commands.add_parser("run", help="run a test suite", description="Run a FEBio test suite.")
    run.add_argument("config", type=Path, help="path to the configuration file")
    run.add_argument("--febio", help="named FEBio configuration, executable path, or command")
    reference = run.add_mutually_exclusive_group()
    reference.add_argument("--baseline", type=Path, help="compare against a baseline JSON file")
    reference.add_argument("--record", type=Path, metavar="PATH", help="record a gold standard")
    run.add_argument("--output", type=Path, help="path to the results JSON file")
    run.add_argument("--filter", help="select filenames matching this regular expression")
    run.add_argument("--category", help="select cases that match a specific category")
    run.add_argument("--overwrite", action="store_true", help="replace an existing gold standard (requires --record)")
    run.add_argument("--parallel", type=int, metavar="N", help="run up to N FEBio processes concurrently")
    run.add_argument("--force-color", action="store_true", help="emit ANSI colors even when output is not a terminal")
    run.add_argument("--recover", action="store_true", help="resume an interrupted suite")
    render = commands.add_parser("print", help="print saved results as a table")
    render.add_argument("results", type=Path, help="path to the results JSON file")
    render.add_argument("--baseline", type=Path, help="path to a baseline JSON file")
    render.add_argument("--force-color", action="store_true", help="emit ANSI colors even when output is not a terminal")
    render.add_argument("--filter", help="select filenames matching this regular expression")
    compare = commands.add_parser("compare", help="recreate a comparison report from saved results")
    compare.add_argument("results", type=Path, help="path to the results JSON file")
    compare.add_argument("--baseline", type=Path, required=True, help="path to the baseline JSON file")
    merge = commands.add_parser("merge", help="merge saved results into a gold standard")
    merge.add_argument("results", type=Path)
    merge.add_argument("--baseline", type=Path, required=True)
    destination = merge.add_mutually_exclusive_group(required=True)
    destination.add_argument("--output", type=Path, help="write a new gold standard")
    destination.add_argument("--overwrite", action="store_true", help="replace the baseline")
    config = commands.add_parser("config", help="manage user FEBio configurations")
    actions = config.add_subparsers(dest="config_action", required=True)
    add = actions.add_parser("add", help="add or update a named executable")
    add.add_argument("name")
    add.add_argument("executable")
    default = actions.add_parser("default", help="select the default configuration")
    default.add_argument("name")
    actions.add_parser("list", help="list configurations")
    actions.add_parser("path", help="show the configuration file path")
    remove = actions.add_parser("remove", help="remove a configuration")
    remove.add_argument("name")
    return parser

def _validate_args(args):
    """Validate the command-line arguments for febiotest."""

    if args.command == "print" and args.filter is not None:
        try:
            re.compile(args.filter)
        except re.error as error:
            raise FEBioTestError(f"invalid --filter regular expression: {error}") from error
    if args.command != "run":
        return
    if args.parallel is not None and args.parallel < 1:
        raise FEBioTestError("--parallel requires a positive process count")
    if args.overwrite and not args.record:
        raise FEBioTestError("--overwrite requires --record")
    if args.record and args.filter is not None:
        raise FEBioTestError("--filter cannot be used with --record")
    if args.record and args.category is not None:
        raise FEBioTestError("--category cannot be used with --record")

def process_cl_args():
    """Process command-line arguments and return them."""

    # Build the febiotest argument parser
    parser = _build_parser()

    # Parse the command-line arguments
    args = parser.parse_args()

    # Validate the parsed arguments
    _validate_args(args)

    return args
