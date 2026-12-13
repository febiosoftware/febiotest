"""Append-only journal for resuming an interrupted suite."""
import hashlib
import json

from .errors import FEBioTestError


def _header(settings):
    config = settings.config_path.resolve()
    try:
        config_hash = hashlib.sha256(config.read_bytes()).hexdigest()
    except OSError as error:
        raise FEBioTestError(f"Cannot read configuration for recovery: {error}") from error
    return {"config": config.name, "config_sha256": config_hash, "febio_executable": str(settings.executable),
            "febio_configuration": getattr(settings, "febio_configuration", None)}


class RecoveryJournal:
    def __init__(self, path, settings, recover):
        self.path = path
        self.completed = {}
        self.names = [rule["name"] for rule in settings.statistics]
        header = _header(settings)
        if not recover:
            try:
                self.file = path.open("x+b")
            except FileExistsError as error:
                raise FEBioTestError(f"Recovery file already exists: {path}. Use --recover or remove it to start over.") from error
            try:
                self._write(header)
            except BaseException:
                self.file.close()
                raise
            return
        try:
            self.file = path.open("r+b")
            data = self.file.read()
        except OSError as error:
            raise FEBioTestError(f"Cannot read recovery file {path}: {error}") from error
        lines = data.splitlines(keepends=True)
        if lines and not lines[-1].endswith(b'\n'):
            lines.pop()  # An incomplete final record was never committed.
        try:
            records = [json.loads(line) for line in lines]
            if not records or records[0] != header:
                raise ValueError("run configuration does not match")
            for record in records[1:]:
                if (not isinstance(record, dict) or record.get("type") != "case"
                        or type(record.get("index")) is not int or not 0 <= record["index"] < len(settings.cases)
                        or not isinstance(record.get("results"), list) or len(record["results"]) != len(self.names)
                        or type(record.get("success")) is not bool
                        or record["index"] in self.completed):
                    raise ValueError("invalid or duplicate case record")
                results = {name: value for name, value in zip(self.names, record["results"]) if value is not None}
                for key in ("febio_exit_code", "collection_error", "launch_error"):
                    if key in record:
                        results[key] = record[key]
                self.completed[record["index"]] = (results, record["success"])
        except (ValueError, UnicodeDecodeError) as error:
            self.file.close()
            raise FEBioTestError(f"Invalid recovery file {path}: {error}") from error
        self.file.truncate(sum(len(line) for line in lines))
        self.file.seek(0, 2)

    def _write(self, record):
        line = json.dumps(record, separators=(",", ":")) + "\n"
        if "b" in self.file.mode:
            self.file.write(line.encode("utf-8"))
        else:
            self.file.write(line)
        self.file.flush()

    def append(self, index, results, success):
        record = {"type": "case", "index": index,
                  "results": [results.get(name) for name in self.names], "success": success}
        for key in ("febio_exit_code", "collection_error", "launch_error"):
            if key in results:
                record[key] = results[key]
        self._write(record)

    def close(self):
        self.file.close()
