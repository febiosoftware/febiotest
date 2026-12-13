import json
import os
from pathlib import Path
from .errors import FEBioTestError

def create_config(output, pattern, overwrite=False, febio=None):
    """Create a minimal draft suite configuration."""
    output = Path(output)
    try:
        files = sorted(path for path in Path.cwd().glob(pattern) if path.is_file())
        if not files:
            raise FEBioTestError(f"No files matched glob: {pattern}")
        category = json.dumps(output.stem, ensure_ascii=False)
        entries = []
        for path in files:
            relative = os.path.relpath(path, output.resolve().parent).replace(os.sep, "/")
            entries.append(f"  {{ input = {json.dumps(relative, ensure_ascii=False)} }},\n")
        comment = '# Set the path to the FEBio executable.\n' if febio is None else ''
        executable = json.dumps(febio if febio is not None else '', ensure_ascii=False)
        content = (f'[febio]\n{comment}executable = {executable}\n\n'
                   f'[[cases]]\ncategory = {category}\nfiles = [\n'
                   + ''.join(entries) + ']\n')
        with output.open('w' if overwrite else 'x', encoding='utf-8', newline='\n') as stream:
            stream.write(content)
    except (OSError, ValueError, NotImplementedError) as error:
        raise FEBioTestError(f"Unable to create configuration: {error}") from error
    print(f"Created draft configuration: {output}")
    return 0
