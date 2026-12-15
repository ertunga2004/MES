"""ERPNext bildirimlerini MES durum dosyasının yanında kalıcı sırada tutar."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import deque
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


_LOG = logging.getLogger(__name__)
_LOCK = Lock()
_ERRORS: dict[Path, deque] = {}


def folder(state_path: Path) -> Path:
    return Path(state_path).parent / "erpnext_outbox"


def add_error(directory: Path, reason: str, name: str) -> None:
    with _LOCK:
        queue = _ERRORS.setdefault(directory, deque(maxlen=20))
        entry = {"neden": reason, "emir": name}
        if entry not in queue:
            queue.append(entry)
            _LOG.error("ERPNext iş emri %r. %s", name, reason)


def errors(directory: Path) -> list[dict]:
    with _LOCK:
        return list(_ERRORS.get(directory, ()))


def write_job(path: Path, job: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=path.parent, prefix=".outbox-", suffix=".tmp",
                                mode="w", encoding="utf-8", delete=False) as file:
            temporary = Path(file.name)
            json.dump(job, file, ensure_ascii=False)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def enqueue(directory: Path, job: dict) -> dict:
    digest = hashlib.sha256(job["id"].encode()).hexdigest()
    path = directory / f"{digest}.json"
    with _LOCK:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        write_job(path, job)
    return job


def pending(directory: Path):
    for path in sorted(directory.glob("*.json")):
        try:
            job = json.loads(path.read_text(encoding="utf-8"))
            if job["status"] == "queued":
                yield path, job
        except (KeyError, ValueError, TypeError, OSError):
            add_error(directory, "outbox_kaydi_okunamadi", path.stem)
