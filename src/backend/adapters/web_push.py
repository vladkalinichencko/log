import asyncio
import base64
import json
import os
from pathlib import Path
from typing import cast

from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

from .json_store import save_document

PUSH_DOCUMENT = "push"
VAPID_KEY_FILE = "vapid_private_key.pem"
VAPID_CONTACT = "https://github.com"
GONE = {404, 410}
PUSH_TIMEOUT_SECONDS = 10


def _default_key_path(runs_root: Path) -> Path:
    configured = os.environ.get("LOG_VAPID_KEY_PATH")
    if configured:
        return Path(configured)
    return runs_root.resolve().parent / ".log-state" / VAPID_KEY_FILE


class WebPushTransport:

    def __init__(self, runs_root: Path, key_path: Path | None = None):
        self.runs_root = runs_root
        self.key_path = key_path if key_path is not None else _default_key_path(runs_root)

    def public_key(self) -> str:
        public_key = cast(EllipticCurvePublicKey, self._vapid().public_key)
        point = public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(point).decode().rstrip("=")

    def subscribe(self, subscription: dict) -> None:
        document = self._document()
        others = [saved for saved in document["subscriptions"] if saved["endpoint"] != subscription["endpoint"]]
        save_document(self.runs_root, PUSH_DOCUMENT, {"subscriptions": [*others, subscription]})

    def unsubscribe(self, endpoint: str) -> None:
        document = self._document()
        kept = [saved for saved in document["subscriptions"] if saved["endpoint"] != endpoint]
        save_document(self.runs_root, PUSH_DOCUMENT, {"subscriptions": kept})

    async def push(self, event: dict) -> None:
        if event["type"] != "alert":
            return
        payload = json.dumps({"title": event["run"].replace("/", "."), "body": event["text"], "url": f"/{event['run'].replace('/', '.')}"})
        vapid = self._vapid()
        for subscription in self._document()["subscriptions"]:
            try:
                await asyncio.to_thread(webpush, subscription, payload, vapid_private_key=vapid, vapid_claims={"sub": VAPID_CONTACT}, timeout=PUSH_TIMEOUT_SECONDS)
            except WebPushException as error:
                if error.response is not None and error.response.status_code in GONE:
                    self.unsubscribe(subscription["endpoint"])

    def _vapid(self) -> Vapid02:
        pem = self._load_or_migrate_key()
        if pem is None:
            vapid = Vapid02()
            vapid.generate_keys()
            pem = vapid.private_pem()
            self._save_key(pem)
            return vapid
        return Vapid02.from_pem(pem)

    def _load_or_migrate_key(self) -> bytes | None:
        if self.key_path.exists():
            return self.key_path.read_bytes()
        path = self.runs_root / f"{PUSH_DOCUMENT}.json"
        if path.exists():
            legacy = json.loads(path.read_text()).get("vapid_private_key")
            if legacy:
                pem = legacy.encode()
                self._save_key(pem)
                return pem
        return None

    def _save_key(self, pem: bytes) -> None:
        self.key_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd = os.open(self.key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
            f.flush()
            os.fsync(f.fileno())

    def _document(self) -> dict:
        self._load_or_migrate_key()
        path = self.runs_root / f"{PUSH_DOCUMENT}.json"
        if path.exists():
            return {"subscriptions": json.loads(path.read_text()).get("subscriptions", [])}
        return {"subscriptions": []}
