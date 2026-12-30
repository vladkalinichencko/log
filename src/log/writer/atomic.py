import json
import os
import tempfile
from pathlib import Path


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    file_obj = None
    try:
        file_obj = os.fdopen(fd, "wb")
        with file_obj:
            file_obj.write(data)
            file_obj.flush()
            os.fsync(file_obj.fileno())
        os.replace(tmp_path, path)
    except BaseException:
        if file_obj is None:
            os.close(fd)
        Path(tmp_path).unlink(missing_ok=True)
        raise


def update_json(path: Path, fields: dict) -> None:
    document = json.loads(path.read_text())
    document.update(fields)
    atomic_write_bytes(path, json.dumps(document, indent=2).encode())


def append_jsonl(path: Path, row: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
        f.flush()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
