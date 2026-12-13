from dataclasses import dataclass, field
from pathlib import Path
import re

@dataclass
class Case:
    """A case path, its portable identifier, and its optional category."""
    path: Path
    identifier: str
    category: str | None = None
    options: Path | None = None
    log : Path | None = None


@dataclass
class Settings:
    """Values needed to run a case and interpret its log."""
    executable: str
    arguments: list[str]
    task: str | None
    cases: list[Case]
    statistics: list[dict]
    record: bool
    gold_standard: Path | None
    overwrite: bool
    config_dir: Path
    filename_filter: re.Pattern | None
    category_filter: str | None
    config_path: Path
    environment: dict[str, str] = field(default_factory=dict)
    output: Path | None = None
    febio_configuration: str | None = None
