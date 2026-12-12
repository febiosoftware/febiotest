import hashlib
import re
import sys
from pathlib import Path


def _source_path(settings, case, rule):
    """Resolve a configured file source for a case."""
    source = re.sub(r"\{(?:input\.stem|log\.stem|log)\}",
                    lambda match: (case.path.stem if match.group() == "{input.stem}"
                                   else case.log.stem if match.group() == "{log.stem}"
                                   else str(case.log)),
                    rule["source"])
    return (settings.config_dir / Path(source)).resolve()

def _snapshot_files(settings, case):
    """Capture file state before launch, preserving errors for collection."""
    snapshots = {}
    for rule in settings.statistics:
        if rule.get("rule") in ("file_size", "file_pattern", "file_hash"):
            path = _source_path(settings, case, rule)
            if path not in snapshots:
                try:
                    snapshots[path] = path.stat()
                except FileNotFoundError:
                    snapshots[path] = None
                except OSError as error:
                    snapshots[path] = error
    return snapshots


def _apply_file_pattern(log_path, rule):
    """Apply a configured regex to a text file and convert its captured value.

    Patterns may span lines and must contain a named 'value' group or a
    (?VALUE) placeholder appropriate for their numeric type.
    """
    text = log_path.read_text(encoding="utf-8")
    results = {}
    name = rule["name"]
    pattern_text = rule["pattern"]
    placeholder_count = pattern_text.count("(?VALUE)")
    if placeholder_count:
        if placeholder_count != 1:
            raise ValueError(f"Statistic {name!r}: use only one (?VALUE) placeholder")
        # Replace the placeholder with a neutral group before checking for an
        # existing named capture; the placeholder itself is not valid regex.
        if "value" in re.compile(pattern_text.replace("(?VALUE)", "(?:)")).groupindex:
            raise ValueError(f"Statistic {name!r}: cannot combine (?VALUE) with a named 'value' group")
        value_patterns = {
            "integer": r"[-+]?\d+",
            "float": r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?",
        }
        value_pattern = value_patterns.get(rule["type"])
        if value_pattern is None:
            raise ValueError(f"Statistic {name!r}: unsupported type {rule['type']!r}")
        pattern_text = pattern_text.replace("(?VALUE)", f"(?P<value>{value_pattern})")
    pattern = re.compile(pattern_text, re.MULTILINE)
    if "value" not in pattern.groupindex:
        raise ValueError(f"Statistic {name!r} needs a named 'value' capture group")
    occurrence = rule.get("occurrence", "only")
    if occurrence not in ("only", "first", "last"):
        raise ValueError(f"Statistic {name!r}: occurrence must be 'only', 'first', or 'last'")
    matches = list(pattern.finditer(text))
    if not matches or (occurrence == "only" and len(matches) != 1):
        raise ValueError(f"Statistic {name!r}: expected one match, found {len(matches)}")
    value = matches[-1 if occurrence == "last" else 0].group("value")
    if rule["type"] == "integer":
        results[name] = int(value)
    elif rule["type"] == "float":
        results[name] = float(value)
    else:
        raise ValueError(f"Statistic {name!r}: unsupported type {rule['type']!r}")
    return results

def _file_hash(path, normalize):
    """Hash bytes, optionally converting CRLF to LF across chunk boundaries."""
    digest = hashlib.sha256()
    pending = b""
    with path.open("rb") as file:
        while chunk := file.read(65536):
            if normalize:
                chunk = pending + chunk
                pending = b"\r" if chunk.endswith(b"\r") else b""
                if pending:
                    chunk = chunk[:-1]
                chunk = chunk.replace(b"\r\n", b"\n")
            digest.update(chunk)
    digest.update(pending)
    return digest.hexdigest()


def _collect_results(settings, case, returncode, elapsed, previous_files=None):
    """Collect each configured statistic independently for one case."""
    results = {"febio_exit_code": returncode}
    errors = []
    failure_errors = False
    for rule in settings.statistics:
        name = rule.get("name", "<unnamed>")
        try:
            statistic_rule = rule["rule"]
            if statistic_rule == "process_runtime":
                # we want to only record the elapsed time to two digits after the decimal point
                results[name] = round(elapsed, 2)
            elif statistic_rule in ("file_size", "file_pattern", "file_hash"):
                path = _source_path(settings, case, rule)
                if previous_files is None or path not in previous_files:
                    raise ValueError(f"No prior file metadata for: {path}")
                previous = previous_files[path]
                if isinstance(previous, OSError):
                    raise ValueError(f"Unable to inspect file before run: {path}: {previous}")
                current = path.stat()
                if previous is not None and previous.st_mtime_ns == current.st_mtime_ns:
                    raise ValueError(f"File was not updated: {path}")
                if statistic_rule == "file_size":
                    results[name] = current.st_size
                elif statistic_rule == "file_hash":
                    results[name] = _file_hash(path, rule["normalize"])
                else:
                    results.update(_apply_file_pattern(path, rule))
            else:
                raise ValueError(f"Unsupported statistic rule: {statistic_rule!r}")
        except (OSError, KeyError, TypeError, ValueError, re.error) as error:
            errors.append(f"{name}: {error}")
            failure_errors |= rule.get("fail_on_difference", True)
    if errors:
        # Keep successful values and explain each unavailable statistic.
        results["collection_error"] = "; ".join(errors)
        print(f"Unable to collect statistics: {results['collection_error']}", file=sys.stderr)
    return results, not failure_errors
