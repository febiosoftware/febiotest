import os
import tempfile
import tomllib
from pathlib import Path
from types import SimpleNamespace

import tomlkit
from tomlkit.exceptions import TOMLKitError

from .config import _extract_cases, _validate_config
from .create import file_entry
from .errors import FEBioTestError


def add_cases(config_path, pattern, category):
    """Add matching files to a category in an existing suite."""
    config_path = Path(config_path)
    if not category.strip():
        raise FEBioTestError("category must be a nonempty string")
    try:
        paths = sorted(path for path in Path.cwd().glob(pattern) if path.is_file())
        if not paths:
            raise FEBioTestError(f"No files matched glob: {pattern}")
        content = config_path.read_text(encoding="utf-8")
        parsed = tomllib.loads(content)
        _validate_config(parsed)
        existing = _extract_cases(parsed, config_path, SimpleNamespace(category=None))
        document = tomlkit.parse(content)
        groups = [group for group in document['cases'] if group['category'] == category]
        if len(groups) > 1:
            raise FEBioTestError(f"Multiple groups have category {category!r}")
        existing_paths = {case.path: case.category for case in existing}
        additions = []
        skipped = 0
        for path in paths:
            resolved = path.resolve()
            if resolved in existing_paths:
                if existing_paths[resolved] != category:
                    raise FEBioTestError(f"File already exists in another category: {path}")
                skipped += 1
                continue
            existing_paths[resolved] = category
            additions.append(os.path.relpath(resolved, config_path.resolve().parent).replace(os.sep, "/"))
        if additions:
            if groups:
                group = groups[0]
                group['files'].multiline(True)
            else:
                group = tomlkit.table()
                group.add('category', category)
                group.add('files', tomlkit.array().multiline(True))
                document['cases'].append(group)
            for relative in additions:
                group['files'].append(file_entry(relative))
            temporary = None
            try:
                with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n",
                                                 dir=config_path.resolve().parent, delete=False) as stream:
                    temporary = Path(stream.name)
                    stream.write(tomlkit.dumps(document))
                os.replace(temporary, config_path)
            finally:
                if temporary is not None and temporary.exists():
                    temporary.unlink()
    except (OSError, ValueError, TypeError, KeyError, NotImplementedError, TOMLKitError, tomllib.TOMLDecodeError) as error:
        raise FEBioTestError(f"Unable to update configuration: {error}") from error
    print(f"Added {len(additions)} file(s); skipped {skipped} already in category {category!r}.")
    return 0
