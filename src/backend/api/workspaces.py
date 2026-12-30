from pathlib import Path

from fastapi import APIRouter, Depends

from ..adapters.json_store import delete_document, list_documents, save_document
from ..config import get_runs_root
from ..domain.paths import safe_resolve
from .errors import ApiError

router = APIRouter()


def _validate_workspace_id(runs_root: Path, workspace_id: str) -> None:
    try:
        workspaces_dir = runs_root / "workspaces"
        safe_resolve(workspaces_dir, workspace_id)
        safe_resolve(workspaces_dir, f"{workspace_id}.json")
    except ValueError as error:
        raise ApiError(400, "INVALID_PATH", str(error))


@router.get("/api/workspaces")
def list_workspaces(runs_root: Path = Depends(get_runs_root)) -> list[dict]:
    return list_documents(runs_root / "workspaces")


@router.put("/api/workspaces/{workspace_id}")
def save_workspace(workspace_id: str, workspace: dict, runs_root: Path = Depends(get_runs_root)) -> dict:
    _validate_workspace_id(runs_root, workspace_id)
    return save_document(runs_root / "workspaces", workspace_id, workspace)


@router.delete("/api/workspaces/{workspace_id}")
def delete_workspace(workspace_id: str, runs_root: Path = Depends(get_runs_root)) -> dict:
    _validate_workspace_id(runs_root, workspace_id)
    if not delete_document(runs_root / "workspaces", workspace_id):
        raise ApiError(404, "WORKSPACE_NOT_FOUND", f"workspace {workspace_id!r} does not exist")
    return {"deleted": True}
