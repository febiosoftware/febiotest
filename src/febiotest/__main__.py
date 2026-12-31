import sys
from .errors import FEBioTestError
from .cl import process_cl_args
from .config import load_config
from .test import run_test_suite
from .render import print_results
from .compare import compare_saved_results
from .create import create_config
from .add import add_cases
from .merge import merge_results
from .user_config import config_command

def main():
    """Main application entry point.

    Load settings, run test suite, and collect results.
    """
    try:
        # process command line
        args = process_cl_args()

        if args.command == "config":
            return config_command(args)

        if args.command == "create":
            return create_config(args.output, args.glob, args.overwrite, args.template)
        if args.command == "add":
            return add_cases(args.config, args.glob, args.category)
        if args.command == "print":
            return print_results(args.results, args.baseline, args.filter, args.force_color)
        if args.command == "compare":
            return compare_saved_results(args.results, args.baseline)
        if args.command == "merge":
            return merge_results(args.results, args.baseline, args.output, args.overwrite)
        if args.command == "run":
            # Load settings and prepare the test environment.
            settings = load_config(args)
            # run the test suite and write results
            return run_test_suite(settings, args.parallel, args.recover, args.force_color)

        # If no command matched, print usage (we shouldn't get here, but just in case)
        print("No valid command provided.", file=sys.stderr)
        return 1

    except (FEBioTestError) as error:
        print(f"Unable to run FEBio or process results: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    # Run the program only when this module is invoked as the entry point.
    sys.exit(main())
