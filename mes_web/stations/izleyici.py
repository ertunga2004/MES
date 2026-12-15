"""Teslim edilen kutuları konveyörün ENQ çevrimleriyle eşler."""

from __future__ import annotations

import logging
from collections import deque
from threading import Event, Thread

from ..store import parse_iso_text
from .ortam import RayOrtami


_LOG = logging.getLogger(__name__)


def _cevrim(item: dict) -> tuple[str, str]:
    stamp = item.get("queued_at")
    return str(item.get("item_id") or "").strip(), stamp if isinstance(stamp, str) else ""


def kutulari_bagla(state: dict) -> tuple[int, bool]:
    """Bir durum kilidi içinde yalnız stations.links alanını günceller."""
    stations = state.get("stations") or {}
    links = stations.get("links") or {}
    boxes = stations.get("kutular") or {}
    if not boxes and not links:
        return 0, False

    items = {}
    for item in (state.get("itemsById") or {}).values():
        if not isinstance(item, dict):
            continue
        identity = _cevrim(item)
        at = parse_iso_text(identity[1])
        if identity[0] and at is not None:
            items.setdefault(identity, (at, item))

    linked = set()
    changed = False
    for link in links.values():
        identity = _cevrim(link)
        linked.add(identity)
        kopuk = identity not in items
        if kopuk != bool(link.get("kopuk")):
            if kopuk:
                link["kopuk"] = True
            else:
                link.pop("kopuk", None)
            changed = True

    pending = []
    for box_id, box in boxes.items():
        if box_id in links or box.get("durum") != "teslim" or box.get("karar"):
            continue
        teslim_at = box.get("teslim_at")
        at = parse_iso_text(teslim_at if isinstance(teslim_at, str) else None)
        if at is not None:
            pending.append((at, box_id))

    available = deque(sorted(
        ((at, identity, item) for identity, (at, item) in items.items() if identity not in linked),
        key=lambda entry: entry[0],
    ))
    count = 0
    for teslim_at, box_id in sorted(pending):
        while available and available[0][0] <= teslim_at:
            available.popleft()
        if not available:
            break
        _, (item_id, queued_at), item = available.popleft()
        links[box_id] = {"item_id": item_id, "queued_at": queued_at, "measure_id": item.get("measure_id") or ""}
        count += 1
    if count or changed:
        state.setdefault("stations", {})["links"] = links
    return count, bool(count or changed)


class KutuIzleyici:
    def __init__(self, ortam: RayOrtami) -> None:
        self._ortam = ortam
        self._stop = Event()
        self._thread = Thread(target=self._run, name="mes-kutu-izleyici", daemon=True)

    def baslat(self) -> None:
        self._thread.start()

    def durdur(self) -> None:
        self._stop.set()
        if self._thread.is_alive():
            self._thread.join()

    def _run(self) -> None:
        while not self._stop.wait(1):
            try:
                self._ortam.get_manager().edit_stations(kutulari_bagla)
            except OSError:
                _LOG.exception("Kutu izleyicisi durum dosyasını işleyemedi.")
