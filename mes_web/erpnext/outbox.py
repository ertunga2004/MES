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


class InvalidJob(ValueError):
    """Diskteki kayıt ERPNext'e güvenle gönderilemez."""


def folder(state_path: Path) -> Path:
    return Path(state_path).parent / "erpnext_outbox"


def notification_id(name: str, creation: str) -> str:
    digest = hashlib.sha256(creation.encode()).hexdigest()[:16]
    return f"MES-{name}-{digest}"


def _job_filename(identity: str) -> str:
    return hashlib.sha256(identity.encode()).hexdigest() + ".json"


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


def _read_job(path: Path) -> dict:
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        raise InvalidJob() from None
    if not isinstance(job, dict) or not all(
        isinstance(job.get(field), str) and job[field].strip()
        for field in ("id", "name", "creation")
    ):
        raise InvalidJob()
    good, qty = job.get("good_qty"), job.get("qty")
    if type(good) is not int or type(qty) is not int or qty <= 0 or not 0 <= good <= qty:
        raise InvalidJob()
    if (
        job["name"].strip() in (".", "..")
        or type(job.get("short")) is not bool
        or job.get("status") not in ("queued", "sent", "rejected")
        or job.get("fg") not in (("pending", "sent") if good else ("skipped",))
        or job.get("close") not in (("pending", "sent") if good < qty else ("skipped",))
    ):
        raise InvalidJob()
    try:
        if job["id"] != notification_id(job["name"], job["creation"]) or path.name != _job_filename(job["id"]):
            raise InvalidJob()
    except UnicodeError:
        raise InvalidJob() from None
    return job


def enqueue(directory: Path, job: dict) -> dict:
    path = directory / _job_filename(job["id"])
    with _LOCK:
        if path.exists():
            return _read_job(path)
        write_job(path, job)
    return job


def pending(directory: Path):
    for path in sorted(directory.glob("*.json")):
        try:
            job = _read_job(path)
        except (InvalidJob, OSError):
            add_error(directory, "outbox_kaydi_okunamadi", path.stem)
            continue
        if job["status"] == "queued":
            yield path, job
