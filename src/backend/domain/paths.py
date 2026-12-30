from pathlib import Path


def safe_resolve(root: Path, *parts: str) -> Path:
    base = root.resolve()
    for part in parts:
        if not part or part in (".", "..") or "/" in part or "\\" in part or "\x00" in part:
            raise ValueError(f"invalid path component: {part!r}")
    resolved = base.joinpath(*parts).resolve()
    if not resolved.is_relative_to(base):
        raise ValueError(f"path escapes root: {parts!r}")
    return resolved
