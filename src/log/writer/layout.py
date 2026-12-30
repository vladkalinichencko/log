import os
from datetime import datetime
from pathlib import Path


def default_runs_root() -> Path:
    return Path(os.environ.get("LOG_RUNS_ROOT", "./runs"))


def safe_resolve(root: Path, *parts: str) -> Path:
    base = root.resolve()
    for part in parts:
        if not part or part in (".", "..") or "/" in part or "\\" in part or "\x00" in part:
            raise ValueError(f"invalid path component: {part!r}")
    resolved = base.joinpath(*parts).resolve()
    if not resolved.is_relative_to(base):
        raise ValueError(f"path escapes root: {parts!r}")
    return resolved


def resolve_run_dir(
    project: str,
    name: str | None,
    runs_root: str | None,
) -> Path:
    base = Path(runs_root) if runs_root is not None else default_runs_root()
    root = safe_resolve(base, project)

    if name is None:
        timestamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"{timestamp}-{os.urandom(4).hex()}"

    run_dir = safe_resolve(root, name)
    while run_dir.exists():
        run_dir = safe_resolve(root, f"{name}-{os.urandom(4).hex()}")
    return run_dir
