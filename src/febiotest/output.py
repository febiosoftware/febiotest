from pathlib import Path
import tempfile
import os
import json
from datetime import datetime, timezone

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
                json.dump(content, file, indent=2)
                file.write("\n")

            # Replace the existing file with the new one atomically.
            os.replace(temp_path, filepath)
        finally:
            # Clean up the temporary file if it still exists for any reason.
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
    else:
        with filepath.open("x", encoding="utf-8") as file:
            json.dump(content, file, indent=2)
            file.write("\n")


def write_test_results(settings, test_results, filepath, overwrite: bool = False):
    """Write the test results JSON file to the specified path.

    Args:
        settings (object): The test settings containing gold standard path and overwrite flag.
        test_results (list): The list of test cases and their results to write to the file.
        filepath (Path): The path to the output JSON file.
        overwrite (bool): Whether to overwrite the file if it exists.
    """
    # Prepare the output structure for the JSON file.
    output = {
        "format_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "febio_executable": str(settings.executable),
        "febio_arguments": settings.arguments,
        "cases": [{"input": case.identifier, "category": case.category, "results": result}
                    for case, result in test_results],
    }
    # Write the new gold standard.
    write_json(filepath, output, overwrite)