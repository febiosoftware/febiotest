"""Per-user named FEBio executable settings."""
import json
import os
from pathlib import Path
import shutil
import tempfile
import tomllib

from platformdirs import user_config_path

from .errors import FEBioTestError


def config_path():
    return user_config_path("febiotest", appauthor=False) / "config.toml"


def read_user_config():
    path = config_path()
    try:
        with path.open("rb") as stream:
            data = tomllib.load(stream)
    except FileNotFoundError:
        return {}, None
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise FEBioTestError(f"Cannot read user configuration {path}: {error}") from error
    section = data.get("febio", {})
    if not isinstance(section, dict) or set(data) - {"febio"} or set(section) - {"default", "installations"}:
        raise FEBioTestError(f"Invalid user configuration: {path}")
    entries = section.get("installations", {})
    default = section.get("default")
    if (not isinstance(entries, dict) or any(not isinstance(k, str) or not k.strip() or not isinstance(v, str) or not v.strip() for k, v in entries.items())
            or (default is not None and (not isinstance(default, str) or default not in entries))):
        raise FEBioTestError(f"Invalid FEBio configurations or default in {path}")
    return entries, default


def write_user_config(entries, default):
    path = config_path()
    lines = ["[febio]\n"]
    if default is not None:
        lines.append(f"default = {json.dumps(default, ensure_ascii=False)}\n")
    lines.append("\n[febio.installations]\n")
    lines.extend(f"{json.dumps(name, ensure_ascii=False)} = {json.dumps(value, ensure_ascii=False)}\n" for name, value in sorted(entries.items()))
    temp_path = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as stream:
            temp_path = Path(stream.name)
            stream.writelines(lines)
        os.replace(temp_path, path)
    except OSError as error:
        raise FEBioTestError(f"Cannot write user configuration {path}: {error}") from error
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def config_command(args):
    if args.config_action == "path":
        print(config_path())
        return 0
    entries, default = read_user_config()
    if args.config_action == "list":
        for name, executable in sorted(entries.items()):
            print(f"{name}{' (default)' if name == default else ''}: {executable}")
        if not entries:
            print("No FEBio configurations. Use 'febiotest config add NAME PATH'.")
        elif default is None:
            print("No default configuration selected.")
        return 0
    name = args.name
    if not name.strip():
        raise FEBioTestError("Configuration name must be nonempty")
    if args.config_action == "add":
        if not args.executable.strip():
            raise FEBioTestError("Executable must be nonempty")
        executable = args.executable
        if os.path.dirname(executable):
            executable = str(Path(executable).expanduser().resolve())
        entries[name] = executable
        if default is None:
            default = name
    elif args.config_action == "default":
        if name not in entries:
            raise FEBioTestError(f"Unknown FEBio configuration: {name}")
        default = name
    elif args.config_action == "remove":
        if name not in entries:
            raise FEBioTestError(f"Unknown FEBio configuration: {name}")
        del entries[name]
        if default == name:
            default = None
    write_user_config(entries, default)
    print(f"Updated FEBio configurations: {config_path()}")
    return 0


def select_executable(selection):
    entries, default = read_user_config()
    name = None
    if selection is not None:
        if selection in entries:
            name = selection
            executable = entries[name]
        else:
            executable = selection
    elif default is not None:
        name = default
        executable = entries[name]
    else:
        executable = None
    if not isinstance(executable, str) or not executable.strip():
        raise FEBioTestError("No FEBio executable selected; use --febio or 'febiotest config add' and 'config default'")
    resolved = shutil.which(executable)
    if resolved:
        executable = str(Path(resolved).resolve())
    elif os.path.dirname(executable):
        executable = str(Path(executable).expanduser().resolve())
    return executable, name
