# FEBio test suites

`febiotest` runs FEBio models, collects configured statistics, and compares
them with a recorded gold standard. A suite is described by a shareable TOML
setup file; FEBio executable locations can be configured separately per user.

## Table of contents

- [Installation](#installation)
- [Configuring FEBio executables](#configuring-febio-executables)
- [Creating a suite configuration](#creating-a-suite-configuration)
- [Running a suite](#running-a-suite)
- [Merging saved results into a gold standard](#merging-saved-results-into-a-gold-standard)
- [Printing saved results](#printing-saved-results)
- [Comparing saved results](#comparing-saved-results)
- [Recovering an interrupted run](#recovering-an-interrupted-run)
- [Suite configuration details](#suite-configuration-details)
  - [Environment variables](#environment-variables)
  - [Tasks and options](#tasks-and-options)
  - [Statistics](#statistics)
    - [file_size](#file_size)
    - [file_hash](#file_hash)
    - [file_pattern](#file_pattern)
    - [process_runtime](#process_runtime)

## Installation

Python 3.11 or newer is required. From the repository root, install the package
into your chosen Python environment:

```powershell
python -m pip install .
```

For development, install in editable mode instead. Changes to the source are
then available without reinstalling; reinstall after changing package metadata:

```powershell
python -m pip install -e .
```

The package is installed only for the Python environment used by the command.
You can use a virtual environment to keep it separate from other projects.
To uninstall it from that environment, run:

```powershell
python -m pip uninstall febiotest
```

Uninstalling an editable installation does not delete the source repository.
Pip also installs the `platformdirs` and `tomlkit` dependencies.

## Configuring FEBio executables

Register executables once for use with suites anywhere on your filesystem:

```powershell
python -m febiotest config add release "C:/FEBio/bin/febio4.exe"
python -m febiotest config add develop "C:/work/FEBio/bin/febio4.exe"
python -m febiotest config default release
python -m febiotest config list
python -m febiotest config path
```

Use paths appropriate to your machine. `add` replaces an existing entry of the
same name; paths containing a directory are made absolute relative to the
current working directory. A bare command is looked up on `PATH` when run.
The first entry added when no default is set becomes the default. Later additions
leave the default unchanged; use `config default NAME` to change it. `config list`
labels the default. `config remove NAME` removes an entry and clears the default
if necessary.
`config path` displays the per-user TOML file location, chosen using platform
conventions. The settings are shared across suites and Python environments
running under the same user and home environment.

Select an entry for one run with `--febio develop`, or provide an executable
path or command directly. An exact configuration name takes precedence over a
command with the same name; use an explicit path to select that executable.
Without `--febio`, the configured default is used. If no
executable is selected, the runner explains how to configure one. An unknown
name is treated as a path or command and will fail to launch if not found.
The selected name and executable are displayed, and results record both as
`febio_configuration` (null for direct selections) and `febio_executable`.
The executable is resolved to an absolute path when possible; a path does not
identify a build if the executable is later replaced.

## Creating a suite configuration

A draft configuration can be created from FEBio files in the current directory:

```powershell
python -m febiotest create suite.toml
python -m febiotest create suite.toml --glob "co*.feb"
python -m febiotest create suite.toml --template default
python -m febiotest create suite.toml --template ./custom.toml
```

The output file must not already exist unless `--overwrite` is supplied. The default glob is `*.feb`; the
optional glob replaces it. The command reports an error if no files match.
Without `--template`, the draft contains only a `[[cases]]` section. Select the
installed `default` template to include statistics, select another installed
template by its extensionless name, or supply a path to a TOML template. A name with an
extension or path separator is treated as a file path relative to the current
directory (unless absolute). Use `./name` for an extensionless local file.
All template cases are replaced by the discovered files; other settings and
comments are retained. Relative paths in those settings are copied unchanged
and resolve relative to the generated file. Input paths are also relative to
the output file. Configure an executable as above and review the draft before
running it.

A suite without statistics can run cases and produce FEBio output files. Recording
or comparing a baseline requires at least one configured statistic.

## Running a suite

Once a test suite configuration file is created, run the suite from your
chosen working directory, replacing `path/to/suite.toml` with your
configuration path:

```powershell
python -m febiotest run path/to/suite.toml
python -m febiotest run path/to/suite.toml --record gold_standard.json
python -m febiotest run path/to/suite.toml --baseline gold_standard.json
```

The first command runs the full suite and produces a results file. 
The second command runs the full suite as well but also records its gold standard. Review
that file before using it as the reference for later runs. The third command
compares current results against it. `--record` refuses to overwrite an existing
gold standard; use `--record gold_standard.json --overwrite` when intentionally replacing it.
Recording is refused if a case fails or any configured statistic cannot be
collected, even if that statistic is marked non-failing.

The same commands work on Linux and macOS. The config path is required. Run
`python -m febiotest --help` to list commands and `python -m febiotest run --help`
for the run command's options. Each other command also supports `--help`.

Options:

- `--febio NAME_OR_PATH` selects a saved configuration, executable path, or command.
- `--category NAME` selects a case category.
- `--filter REGEX` selects cases whose input filename matches a Python regular
  expression. It can be combined with `--category`.
- `--baseline PATH` compares results against a saved baseline.
- `--output PATH` sets the results filename.
- `--record PATH` records a gold standard; `--overwrite` permits replacing one.
  Neither filter can be used with `--record`, and `--overwrite` requires it.
- `--parallel N` runs up to N FEBio processes at once (N must be a positive
  integer). Without this option, cases run one at a time.
- `--recover` resumes an interrupted run with the same configuration and selection.

For example, `python -m febiotest run suite.toml --parallel 4` runs up to four
cases concurrently. FEBio processes may themselves use multiple threads, so
consider the combined CPU and memory demands when choosing N. The
`OMP_NUM_THREADS` environment setting described below can limit OpenMP threads
per FEBio process.

For `suite.toml`, the runner writes `suite.results.json` in the current working
directory after all cases finish, replacing any existing file. `--output PATH` changes that filename. A run without `--baseline` displays and saves results without comparing them; it records a gold standard only if `--record` is supplied. Comparison runs
also replace `suite.comparison.txt` there (or a report named after the custom output). The results file and gold standard must be
different paths. The process returns a nonzero status for a failed case,
failure-policy collection error, or failing comparison difference.

A baseline must contain every statistic named in the suite configuration or saved results being compared. Extra baseline statistics are allowed and ignored. This is checked before running the suite, printing a comparison, or writing a comparison report.

The printed table has one row per case. `File` is the input filename without
its extension. `Status` follows it and shows `normal` for exit code zero,
`error` for a nonzero exit code, `fail` if FEBio could not launch, and `N/A`
when no exit code or launch error is available.
Remaining columns are configured statistics, named by their headers. With a baseline, a different integer value shows its signed difference
in parentheses; other different values show the baseline value in parentheses.
`N/A` indicates a missing value. Hash columns show `pass` or `fail` when both
hashes are available, and a shortened digest when there is no baseline.

For example, a comparison might print:

```text
File | Status |   iterations |   runtime*
-----|--------|--------------|--------------
one  | normal |           10 |   1.30 (1.20)
two  | normal |       17(+2) |         2.00
```

Here, `one` took 1.30 seconds compared with 1.20 in the baseline, and `two`
used 17 iterations, two more than its baseline. Runtime differences do not
fail the comparison because that column is marked with an asterisk.

When color is supported, status is green for `normal` and red otherwise.
With a baseline, green marks matching statistic values, red marks differences or missing
values that count as failures, and yellow marks differences or missing values
that do not. An asterisk (`*`) in a statistic header means its
`fail_on_difference` setting is `false`, so differences in that column do not
fail the comparison. Without a baseline there are no comparison colors.

Results and gold standards use format version 1. Their `statistics` array
contains the complete configured statistic entries, including their rule-specific
fields. Each entry also includes the effective `fail_on_difference` value,
even when it defaults to `true`. Case result arrays follow that same order.
Results therefore include configured source paths and patterns. A `file_pattern`
entry retains the configured pattern, including any `(?VALUE)` placeholder;
JSON escaping is used for backslashes in the file.

## Merging saved results into a gold standard

After reviewing a filtered run, merge its results into a new gold standard:

```powershell
python -m febiotest merge suite.results.json --baseline gold.json --output gold.updated.json
python -m febiotest merge suite.results.json --baseline gold.json --overwrite
```

Matching saved input identifiers are replaced as complete case entries, new cases
are appended, and omitted baseline cases are retained. Existing case order is
preserved. Statistic definitions must match exactly by name, including rule
fields and policies, although their order may differ. Cases with a launch or
collection error, or a nonzero FEBio exit code, are rejected. The baseline's
metadata is retained, except for the updated creation timestamp; it therefore
describes a mixture of runs, not necessarily one executable or set of arguments.
The command reports updated, added, and retained counts. `--output` must name a
new file distinct from both inputs. Use `--overwrite` instead to replace the
baseline atomically; the results file must remain distinct from the baseline.

## Printing saved results

Display the table from a results file without running FEBio:

```powershell
python -m febiotest print suite.results.json
python -m febiotest print suite.results.json --baseline gold_standard.json
```

With a baseline, the table shows differences and uses the saved results'
`fail_on_difference` policies for colors and `*` column markers, as in a run.
Cases are matched by their saved input identifiers and statistics by name;
the files can be stored in different directories. Only cases and statistics
in the results file are displayed. Missing baseline values appear as `N/A`.
This command prints only the table and does not create a comparison report.
It succeeds even when values differ. Saved rule metadata supplies the same
runtime and numeric formatting used during a run.

## Comparing saved results

Recreate the failure-criterion comparison report without running FEBio:

```powershell
python -m febiotest compare suite.results.json --baseline gold_standard.json
```

The command writes `suite.comparison.txt` beside the results file, replacing
an existing report. For another JSON filename such as `results.json`, it writes
`results.comparison.txt`. Cases are matched by saved input identifier and
statistics by name. The results file's `fail_on_difference` policies control
which statistic differences appear in the report. Missing cases are reported;
saved files do not record run filters, so a filtered result compared with a
full baseline reports the omitted cases as missing.

The command exits nonzero for a failing difference or a recorded execution or
failure-policy collection failure. As with a live run, the report lists
failure-criterion differences rather than execution diagnostics.

## Recovering an interrupted run

During a run, completed cases are flushed to `suite.recovery.jsonl` in the
working directory. After interruption, rerun the same command with `--recover`
to reuse recorded cases. The file is removed after the final output is written.
To start over instead, remove the recovery file. Changes to the TOML file are
rejected, as are changes to the selected executable or configuration name.
Recovery files from older versions cannot be resumed after this update. Use the
same command-line options when recovering: other overrides and the
selected case list are not checked, and changing filters can associate saved
results with the wrong cases.
The flush does not guarantee survival of a power loss.

Press Ctrl+C during a run to stop the suite. The runner attempts to stop
active processes it launched directly. If the configured executable is a wrapper script or
launcher, any FEBio jobs it started may keep running and need to be stopped
separately.

## Suite configuration details

A minimal suite might look like this. Replace the example paths with paths to
your own models:

```toml
[febio]
args = ["-silent"] # optional; passed to every case

[[cases]]
category = "mechanics"
files = [
  { input = "models/one.feb" },
  { input = "models/two.feb" },
]

[[statistics]]
name = "iterations"
rule = "file_pattern"
source = "{log}"
pattern = 'Total number of equilibrium iterations.*:\s*(?VALUE)'
type = "integer"

[[statistics]]
name = "runtime (sec)"
rule = "process_runtime"
fail_on_difference = false
```

Input and options paths are resolved relative to the TOML file. Command-line baseline, record, and output paths are relative to the current working directory. Remove `[gold_standard]` from existing suite files and pass its path using `--baseline` or `--record`.
Entries in `febio.args` are passed as supplied. Each case must be a table with a nonempty `input`
path. A category groups cases for selection, and duplicate resolved input paths
are rejected. Unrecognized suite options are reported as errors, including
options in cases excluded by a filter and options that do not apply to a
statistic's rule. Environment variable names in `[environment]` are unrestricted
apart from the validity rules below.
The `[febio]` section is optional; omit it when no suite-wide arguments or task
are needed. Without it, FEBio receives no additional arguments or task.

### Environment variables

Use the optional top-level `[environment]` table to set environment variables
for every FEBio process. For example, set the number of OpenMP threads:

```toml
[environment]
OMP_NUM_THREADS = 8
```

Values may be strings or integers, so `OMP_NUM_THREADS = "8"` also works.
Integers are converted to strings before FEBio is launched. Configured entries
override matching inherited variables; other environment variables are
inherited as usual. Omit the table to inherit the environment without overrides.

### Tasks and options

Set `task` in `[febio]` to apply a task to every case in the suite. Each case
may also specify an options file:

```toml
[febio]
task = "optimize"

[[cases]]
category = "optimization"
files = [{ input = "models/model.feb", options = "models/control.ops" }]
```

The corresponding invocation is `febio4 -i model.feb -task=optimize
control.ops`, with resolved paths and any configured `args`. Omit `options`
for a task that does not need a file. An options file requires a configured
task. When one is supplied, statistics use its path with a `.log` extension
(for example, `control.log`); otherwise they use the input path with `.log`.
Use unique options files for task cases to avoid shared output filenames,
especially when cases run concurrently.

### Statistics

Each `[[statistics]]` entry has a `name` and `rule`. Supported rules are:

| Rule | Value collected |
| --- | --- |
| `file_size` | Size in bytes of the file specified by `source`. |
| `file_pattern` | A numeric value captured from the text file specified by `source`. Requires `pattern` and `type`. |
| `file_hash` | SHA-256 digest of the file specified by `source`. Requires boolean `normalize`. |
| `process_runtime` | Seconds from launch until the runner observes exit, rounded to two decimal places. |

Rules that collect statistics from output files will define the `source` field (e.g. `file_size`, `file_pattern`, 
and `file_hash`) that points to the path of the output file. Special macros can be used to reference files whose file name 
depends on the case. The path can contain `{input.stem}` for the input filename without its
final extension, or `{log.stem}` for the log filename without its final
extension. The log name is derived from the options file for a task with
options, and from the input file otherwise. Use `{log}` for the complete
resolved log path, including its directory and extension.

Relative source paths are resolved from the configuration file's directory;
absolute paths are also supported. For example, an input named `models/a.feb`
uses `results/a.csv` relative to the configuration directory. An explicit path
or a substituted stem does not automatically include the original file's directory;
include that directory in `source` when needed. An explicit path
without a placeholder refers to the same file for every case. Parallel cases
must use independent output paths. Before launching concurrent cases, the runner
rejects paths shared by their configured statistic sources or derived log files.
Serial and parallel runs both reject case outputs that use a runner report or
the baseline or recorded gold standard path. Check any additional outputs created by the models
and tasks for conflicts.

Each rule can decide whether the test case is considered failed if the statistic differs 
from the baseline by setting the `fail_on_difference` field. This field defaults to `true`. 
Set it to `false` for a statistic whose differences should be displayed without failing 
the comparison; those columns are marked with `*`. Values are compared exactly. A missing or
unchanged required output file causes a collection error, preventing a stale
log, plot, or configured file from being treated as current output. FEBio exit codes also affect
the run status.

#### `file_size`

`file_size` collects the size in bytes of the file specified by `source`:

```toml
[[statistics]]
name = "results size"
rule = "file_size"
source = "results/{input.stem}.csv"
```

Use `source = "{log}"` to measure the log file instead or see above for more details on how to reference FEBio output files.

#### `file_hash`

`file_hash` collects the SHA-256 digest of the file specified by `source`:

```toml
[[statistics]]
name = "output hash"
rule = "file_hash"
source = "results/{input.stem}.txt"
normalize = true
```

The required `normalize` setting controls line endings. `normalize = true`
replaces CRLF with LF before hashing, avoiding differences caused by Windows and
Unix line endings. Lone CR and LF bytes are preserved. Use `normalize = false`
to hash exact bytes, including for binary files. The full 64-character hexadecimal
digest is saved in results and gold standards. Without a baseline the table
displays the prefix that fits the column; with a baseline it displays `pass` or
`fail`, or `N/A` if either hash is missing. Failure-criterion hash differences
in the comparison report include both full digests. As with other statistics,
non-failing differences are omitted from that report. Different normalization
settings are treated as a difference even when the digests match; the report
includes both settings and full digests.

#### `file_pattern`

`file_pattern` statistics can use `(?VALUE)` for a numeric capture, with `type`
set to `integer` or `float`. For example:

```toml
[[statistics]]
name = "objective"
rule = "file_pattern"
source = "{log}"
pattern = 'Final objective value.*:\s*(?VALUE)'
type = "float"
```

Floating-point captures support signs, decimals, and scientific notation.
Patterns with an explicit `(?P<value>...)` capture are also supported. Use
exactly one `(?VALUE)` placeholder, and do not combine it with an explicit
`value` capture group. Patterns search the entire file and may span lines; `^`
and `$` also match line boundaries. By default, a pattern must match exactly
once. Set `occurrence` to `first` or `last` to select from repeated matches;
`only` explicitly selects the default. A missing match is always an error.

For example, to capture the last `solution_norm` data record from a FEBio log:

```toml
[[statistics]]
name = "solution norm"
rule = "file_pattern"
source = "{log}"
pattern = '^Data = solution_norm\n0 (?VALUE)$'
type = "float"
occurrence = "last"
```

This expects the exact `Data = solution_norm` line immediately followed by a
line starting with `0 ` and containing the value. Text file line endings are
normalized before matching.

#### `process_runtime`

`process_runtime` collects the seconds from launch until the runner observes
process exit, rounded to two decimal places. The runner polls for process exit,
so runtime includes any delay before the next check.

```toml
[[statistics]]
name = "runtime (sec)"
rule = "process_runtime"
fail_on_difference = false
```
