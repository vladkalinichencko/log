from pathlib import Path

import numpy as np

from ..domain.paths import safe_resolve


class LocalFileStorage:

    def __init__(self, root: Path):
        self.root = root

    def _resolve(self, path: str) -> Path:
        if path in ("", "."):
            return self.root.resolve()
        if path.startswith("/") or "\\" in path or "\x00" in path:
            raise ValueError(f"invalid path: {path!r}")
        parts = [part for part in path.split("/") if part and part != "."]
        if not parts:
            return self.root.resolve()
        return safe_resolve(self.root, *parts)

    def read(self, path: str) -> bytes:
        return self._resolve(path).read_bytes()

    def read_array(self, path: str) -> np.ndarray:
        return np.load(self._resolve(path), mmap_mode="r")

    def list_dir(self, path: str) -> list[str]:
        directory = self._resolve(path)
        return [p.name for p in directory.iterdir()] if directory.exists() else []

    def is_dir(self, path: str) -> bool:
        return self._resolve(path).is_dir()

    def exists(self, path: str) -> bool:
        return self._resolve(path).exists()
