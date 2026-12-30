import asyncio
import json
import stat
from typing import cast
from unittest.mock import patch

import pytest
import torch
from fastapi import WebSocket
from fastapi.testclient import TestClient

from backend.adapters.local_file_storage import LocalFileStorage
from backend.adapters.web_push import WebPushTransport
from backend.adapters.websocket_transport import WebSocketTransport
from backend.api.errors import ApiError
from backend.api.views import save_view
from backend.api.workspaces import save_workspace
from backend.domain.paths import safe_resolve
from backend.main import app
from log.writer.atomic import atomic_write_bytes
from log.writer.layout import resolve_run_dir
from log.writer.queue_writer import TensorJob, WriterThread


@pytest.mark.parametrize("bad", ["", ".", "..", "a/b", "a\\b", "a\x00b"])
def test_safe_resolve_rejects_bad_components(tmp_path, bad):
    with pytest.raises(ValueError):
        safe_resolve(tmp_path, bad)


def test_safe_resolve_rejects_symlink_escape(tmp_path):
    root = tmp_path / "runs"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "escape").symlink_to(outside)
    with pytest.raises(ValueError):
        safe_resolve(root, "escape")


def test_local_file_storage_rejects_traversal_and_symlink(tmp_path):
    root = tmp_path / "runs"
    root.mkdir()
    secret = tmp_path / "secret.txt"
    secret.write_text("nope")
    (root / "link.txt").symlink_to(secret)
    storage = LocalFileStorage(root)
    for bad in ["../secret.txt", "a/../../secret.txt", str(secret), "a\\..\\secret.txt", "link.txt"]:
        with pytest.raises(ValueError):
            storage.read(bad)


def test_delete_run_refuses_symlink_and_rename_refuses_traversal(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    (root / "p1" / "r1").mkdir(parents=True)
    outside = tmp_path / "keep"
    outside.mkdir()
    (root / "p1" / "evil").symlink_to(outside)
    monkeypatch.setenv("LOG_RUNS_ROOT", str(root))

    with TestClient(app) as client:
        assert client.delete("/api/runs/p1/evil").status_code == 400
        assert outside.exists()
        assert client.post("/api/runs/rename", json={"run_refs": ["badref"]}).status_code == 400
        assert client.post("/api/runs/rename", json={"run_refs": ["p1/r1"], "prefix": "../"}).status_code == 400
        assert client.post("/api/runs/rename", json={"run_refs": ["p1/evil"], "prefix": "x_"}).status_code == 400
        assert (root / "p1" / "r1").is_dir()


def test_projects_views_workspaces_reject_symlink_escape(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    (root / "views").mkdir(parents=True)
    (root / "workspaces").mkdir(parents=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    target_v = outside / "v.json"
    target_w = outside / "w.json"
    target_v.write_text("{}")
    target_w.write_text("{}")
    (root / "evil_proj").symlink_to(outside)
    (root / "views" / "evil_view.json").symlink_to(target_v)
    (root / "workspaces" / "evil_ws.json").symlink_to(target_w)
    monkeypatch.setenv("LOG_RUNS_ROOT", str(root))

    with TestClient(app) as client:
        assert client.get("/api/projects/evil_proj/settings").status_code == 400
        assert client.put("/api/projects/evil_proj/settings", json={"hero": None, "alerts": {}}).status_code == 400
        assert client.put("/api/views/evil_view", json={}).status_code == 400
        assert client.delete("/api/views/evil_view").status_code == 400
        assert client.put("/api/workspaces/evil_ws", json={}).status_code == 400
        assert client.delete("/api/workspaces/evil_ws").status_code == 400
        assert client.put("/api/views/..", json={}).status_code in (400, 404, 405)
        assert client.put("/api/workspaces/..", json={}).status_code in (400, 404, 405)
        assert target_v.exists() and target_w.exists()

    with pytest.raises(ApiError) as exc:
        save_view("..", {}, root)
    assert exc.value.status == 400
    with pytest.raises(ApiError) as exc:
        save_workspace("..", {}, root)
    assert exc.value.status == 400


def test_resolve_run_dir_rejects_traversal(tmp_path):
    with pytest.raises(ValueError):
        resolve_run_dir("../escape", "r1", str(tmp_path))
    with pytest.raises(ValueError):
        resolve_run_dir("proj", "../escape", str(tmp_path))


def test_web_push_keeps_vapid_key_outside_runs_root_and_migrates_legacy(tmp_path, monkeypatch):
    root = tmp_path / "runs"
    root.mkdir()
    custom_key = tmp_path / "state" / "vapid.pem"
    monkeypatch.setenv("LOG_VAPID_KEY_PATH", str(custom_key))

    transport = WebPushTransport(root)
    key = transport.public_key()
    transport.subscribe({"endpoint": "https://push.example/1", "keys": {"p256dh": "a", "auth": "b"}})
    assert custom_key.exists()
    assert stat.S_IMODE(custom_key.stat().st_mode) == 0o600
    saved = json.loads((root / "push.json").read_text())
    assert "vapid_private_key" not in saved
    assert len(saved["subscriptions"]) == 1

    # Legacy migration
    legacy_root = tmp_path / "legacy_runs"
    legacy_root.mkdir()
    legacy_pem = custom_key.read_text()
    (legacy_root / "push.json").write_text(json.dumps({
        "vapid_private_key": legacy_pem,
        "subscriptions": [{"endpoint": "https://push.example/old", "keys": {"p256dh": "x", "auth": "y"}}],
    }))
    migrated_key = tmp_path / "migrated.pem"
    migrated = WebPushTransport(legacy_root, key_path=migrated_key)
    assert migrated.public_key() == key
    assert migrated_key.exists()
    migrated.subscribe({"endpoint": "https://push.example/new", "keys": {"p256dh": "c", "auth": "d"}})
    assert "vapid_private_key" not in json.loads((legacy_root / "push.json").read_text())

    # Default key location stays outside runs_root
    monkeypatch.delenv("LOG_VAPID_KEY_PATH")
    default_root = tmp_path / "default_runs"
    default_root.mkdir()
    default_transport = WebPushTransport(default_root)
    default_transport.public_key()
    expected_default = default_root.resolve().parent / ".log-state" / "vapid_private_key.pem"
    assert expected_default.exists()
    assert not expected_default.resolve().is_relative_to(default_root.resolve())


def test_atomic_write_bytes_cleans_temp_file_without_double_close(tmp_path):
    target = tmp_path / "data.bin"
    atomic_write_bytes(target, b"hello")
    assert target.read_bytes() == b"hello"

    with patch("log.writer.atomic.os.replace", side_effect=OSError("disk full")):
        with pytest.raises(OSError, match="disk full"):
            atomic_write_bytes(tmp_path / "fail.bin", b"boom")
    assert list(tmp_path.glob("*.tmp")) == []


def test_websocket_push_survives_dead_client():
    class DeadSocket:
        async def send_json(self, event):
            raise RuntimeError("closed")

    class LiveSocket:
        def __init__(self):
            self.sent = []

        async def send_json(self, event):
            self.sent.append(event)

    transport = WebSocketTransport()
    dead = DeadSocket()
    live = LiveSocket()
    transport.add(cast(WebSocket, dead))
    transport.add(cast(WebSocket, live))

    asyncio.run(transport.push({"type": "run_updated", "run": "p/a"}))

    assert dead not in transport.subscriptions
    assert live.sent == [{"type": "run_updated", "run": "p/a"}]


def test_ws_route_cleans_up_on_unexpected_exception(tmp_path, monkeypatch):
    monkeypatch.setenv("LOG_RUNS_ROOT", str(tmp_path))
    with TestClient(app) as client:
        with pytest.raises(KeyError):
            with client.websocket_connect("/ws") as socket:
                socket.receive_json()
                assert len(app.state.transport.subscriptions) == 1
                socket.send_json({"type": "subscribe"})  # missing "run" raises KeyError
                socket.receive_json()
        assert len(app.state.transport.subscriptions) == 0


def test_writer_enqueue_detaches_tensor_to_cpu(tmp_path):
    writer = WriterThread(tmp_path, tmp_path / "meta.json")
    t = torch.tensor([1.0, 2.0], requires_grad=True)
    job = TensorJob(path="w", tensor=t, step=1, samples_seen=1, wall_time=0.0, rank=0, epoch=0)
    writer.enqueue(job)
    queued = writer.queue.get_nowait()
    assert isinstance(queued, TensorJob)
    assert not queued.tensor.requires_grad
    assert queued.tensor.device.type == "cpu"
