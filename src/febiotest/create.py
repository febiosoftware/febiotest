import os
from importlib.resources import files as package_files
from pathlib import Path
import tomlkit
from tomlkit.exceptions import TOMLKitError
from .errors import FEBioTestError

def file_entry(relative):
    """Create an inline case entry with spaces inside its braces."""
    entry = tomlkit.parse('entry = { input = "" }')['entry']
    entry['input'] = relative
    return entry

def create_config(output, pattern, overwrite=False, template=None):
    """Create a draft suite configuration, optionally from a TOML template."""
    output = Path(output)
    try:
        files = sorted(path for path in Path.cwd().glob(pattern) if path.is_file())
        if not files:
            raise FEBioTestError(f"No files matched glob: {pattern}")
        if template is None:
            document = tomlkit.document()
        else:
            if '/' not in template and '\\' not in template and '.' not in template:
                source = package_files('febiotest').joinpath('templates', template + '.toml')
            else:
                source = Path(template)
            document = tomlkit.parse(source.read_text(encoding='utf-8'))
        if 'cases' in document:
            del document['cases']
        group = tomlkit.table()
        group.add('category', output.stem)
        entries = tomlkit.array().multiline(True)
        for path in files:
            relative = os.path.relpath(path, output.resolve().parent).replace(os.sep, "/")
            entries.append(file_entry(relative))
        group.add('files', entries)
        cases = tomlkit.aot()
        cases.append(group)
        document.add('cases', cases)
        content = tomlkit.dumps(document)
        with output.open('w' if overwrite else 'x', encoding='utf-8', newline='\n') as stream:
            stream.write(content)
    except (OSError, ValueError, NotImplementedError, TOMLKitError) as error:
        raise FEBioTestError(f"Unable to create configuration: {error}") from error
    print(f"Created draft configuration: {output}")
    return 0
