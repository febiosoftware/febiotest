from pathlib import Path
import tempfile
import os
import json
from datetime import datetime, timezone

def _format_json(value, level=0):
    """Indent JSON normally, keeping case results arrays on one line."""
    indent = "  " * level
    child_indent = "  " * (level + 1)
    if isinstance(value, dict) and value:
        parts = []
        for key, item in value.items():
            rendered = json.dumps(item) if key == "results" and isinstance(item, list) else _format_json(item, level + 1)
            parts.append(f"{child_indent}{json.dumps(key)}: {rendered}")
        return "{\n" + ",\n".join(parts) + "\n" + indent + "}"
    if isinstance(value, list) and value:
        parts = [child_indent + _format_json(item, level + 1) for item in value]
        return "[\n" + ",\n".join(parts) + "\n" + indent + "]"
    return json.dumps(value)


def write_json(filepath, content, overwrite):
    """Write JSON content to a file, optionally overwriting it.

    Args:
        filepath (Path): The path to the JSON file.
        content (dict): The JSON-serializable content to write.
        overwrite (bool): Whether to overwrite the file if it exists.
    """
    if overwrite:
        # Write a complete replacement before touching the existing baseline.
        # We do this because os.replace is atomic on most platforms, ensuring that the file is either fully updated or remains unchanged in case of an error.
        temp_path = None
        try:
            # create the temporary file for writing the new JSON content
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=filepath.parent, delete=False) as file:
                temp_path = Path(file.name)
                file.write(_format_json(content))
                file.write("\n")

            # Replace the existing file with the new one atomically.
            os.replace(temp_path, filepath)
        finally:
            # Clean up the temporary file if it still exists for any reason.
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    else:
        with filepath.open("x", encoding="utf-8") as file:
            file.write(_format_json(content))
            file.write("\n")


def write_test_results(settings, test_results, filepath, overwrite: bool = False):
    """Write the test results JSON file to the specified path.

    Args:
        settings (object): The test settings containing gold standard path and overwrite flag.
        test_results (list): The list of test cases and their results to write to the file.
        filepath (Path): The path to the output JSON file.
        overwrite (bool): Whether to overwrite the file if it exists.
    """
    names = [rule["name"] for rule in settings.statistics]
    cases = []
    for case, result in test_results:
        entry = {"input": case.identifier, "category": case.category,
                 "results": [result.get(name) for name in names]}
        for key in ("febio_exit_code", "collection_error", "launch_error"):
            if key in result:
                entry[key] = result[key]
        cases.append(entry)
    output = {
        "format_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "febio_executable": str(settings.executable),
        "febio_configuration": getattr(settings, "febio_configuration", None),
        "febio_arguments": settings.arguments,
        "statistics": [{**rule, "fail_on_difference": rule.get("fail_on_difference", True)}
                       for rule in settings.statistics],
        "cases": cases,
    }
    # Write the new gold standard.
    write_json(filepath, output, overwrite)
