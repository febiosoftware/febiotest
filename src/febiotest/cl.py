import argparse
from pathlib import Path
from .errors import FEBioTestError

def _build_parser():
    """Build the command-line argument parser for febiotest."""

    parser = argparse.ArgumentParser(description="Run febiotest.")
    parser.add_argument("config", type=Path, help="path to the configuration file")
    parser.add_argument("--febio", help="path to the FEBio executable")
    parser.add_argument("--record", action="store_true", help="record a gold standard")
    parser.add_argument("--filter", help="select filenames matching this regular expression")
    parser.add_argument("--category", help="select cases that match a specific category")
    parser.add_argument("--overwrite", action="store_true", help="replace an existing gold standard (requires --record)")
    parser.add_argument("--parallel", type=int, metavar="N", help="run up to N FEBio processes concurrently")
    parser.add_argument("--recover", action="store_true", help="resume an interrupted suite")
    return parser

def _validate_args(args):
    """Validate the command-line arguments for febiotest."""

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
