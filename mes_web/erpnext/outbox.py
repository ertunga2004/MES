"""ERPNext işlerini MES durum dosyasının yanında kalıcı sırada tutar (iş başına bir JSON)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections import deque
from collections.abc import Iterator
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock


_LOG = logging.getLogger(__name__)
_LOCK = Lock()  # hata listesi
_DOSYA = Lock()  # Windows'ta açık dosyanın üzerine yazılamaz: okuma ve değiştirme sırayla
_ERRORS: dict[Path, deque] = {}


class InvalidJob(ValueError):
    """Diskteki kayıt ERPNext'e güvenle gönderilemez."""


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
        with _DOSYA:
            os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _read_job(path: Path) -> dict | None:
    """Kayıtlı iş; istasyon kartlarından önceki eski biçimse None."""
    try:
        with _DOSYA:
            text = path.read_text(encoding="utf-8")
        job = json.loads(text)
    except ValueError:
        raise InvalidJob() from None
    if not isinstance(job, dict):
        raise InvalidJob()
    if "v" not in job and "good_qty" in job:
        if job.get("status") == "queued":
            add_error(path.parent, "eski_bicim_bildirim_gonderilmedi", str(job.get("name")))
        return None
    metin, sayi = ["id", "name", "is"], ["qty", "sira"]
    if "operasyon" in job:
        metin += ["operasyon", "is_istasyonu"]
        sayi += ["adet"]
    if (
        any(not isinstance(job.get(field), str) or not job[field].strip() for field in metin)
        or any(type(job.get(field)) is not int or job[field] < 0 for field in sayi)
        or job["name"] in (".", "..")
        or job.get("status") not in ("queued", "sent", "rejected")
    ):
        raise InvalidJob()
    return job


def add(directory: Path, job: dict) -> None:
    """İşi bir kez ekler. Aynı kimlikli okunabilir kayıt varsa dokunmaz; bozuksa yeniden yazar."""
    path = directory / f"{hashlib.sha256(job['id'].encode()).hexdigest()}.json"
    if path.exists():
        try:
            _read_job(path)
            return
        except InvalidJob:
            pass  # kimlik ERPNext'te arandığı için yeniden gönderim ikinci kayıt açmaz
    write_job(path, job)


def jobs(directory: Path) -> Iterator[tuple[Path, dict]]:
    for path in sorted(directory.glob("*.json")):
        try:
            job = _read_job(path)
        except (InvalidJob, OSError):
            add_error(directory, "outbox_kaydi_okunamadi", path.stem)
            continue
        if job is not None:
            yield path, job


def ozet(directory: Path) -> dict:
    alan = {"sent": "gonderilen", "queued": "bekleyen", "rejected": "reddedilen"}
    emirler: dict[str, dict[str, int]] = {}
    reddedilenler = []
    for _, job in sorted(jobs(directory), key=lambda kayit: (kayit[1]["name"], kayit[1]["sira"])):
        satir = emirler.setdefault(job["name"], dict.fromkeys(alan.values(), 0))
        satir[alan[job["status"]]] += 1
        if job["status"] == "rejected":
            reddedilenler.append({"emir": job["name"], "is": job["is"], "sebep": str(job.get("reason") or "")})
    return {"bekleyen_is": sum(satir["bekleyen"] for satir in emirler.values()),
            "reddedilenler": reddedilenler, "emirler": emirler}


def yeniden_dene(directory: Path) -> int:
    """Reddedilen işleri sıraya alır. Süren sorunlar sonraki turda yeniden hata olarak görünür."""
    sayi = 0
    for path, job in jobs(directory):
        if job["status"] == "rejected":
            job.pop("reason", None)
            write_job(path, {**job, "status": "queued"})
            sayi += 1
    with _LOCK:
        _ERRORS.pop(directory, None)
    return sayi
