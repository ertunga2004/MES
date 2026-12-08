"""Send the persisted ERP outbox over the local network."""

import asyncio
import hashlib
import hmac
import json
import logging
import os
import ssl
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from .erp_contract import PILOT_STATIONS
from .station_workflow import COLORS


LOG = logging.getLogger(__name__)
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
ACKNOWLEDGED_RESULTS = {"PROCESSED", "DUPLICATE", "IGNORED_STALE", "UNKNOWN_JOB", "WARNING"}


@dataclass(frozen=True)
class ErpSettings:
    events_url: httpx.URL
    command_token: str = field(repr=False)
    event_secret: str = field(repr=False)
    catalog: dict
    allow_test_jobs: bool = False
    ca_file: str = ""

    @classmethod
    def from_env(cls):
        url = os.environ.get("MES_WEB_ERP_EVENTS_URL", "")
        token = os.environ.get("MES_WEB_ERP_COMMAND_TOKEN", "")
        secret = os.environ.get("MES_WEB_ERP_EVENT_SECRET", "")
        catalog = os.environ.get("MES_WEB_ERP_CATALOG_PATH", "")
        if not any((url, token, secret, catalog)):
            return None
        if not all((url, token, secret, catalog)):
            raise ValueError("Configure the ERP events URL, command token, event secret and pilot catalog together.")
        parsed = httpx.URL(url)
        if (not parsed.host or parsed.userinfo or parsed.query or parsed.fragment or not parsed.path
                or not (parsed.scheme == "https" or parsed.scheme == "http" and parsed.host in LOOPBACK_HOSTS)):
            raise ValueError("ERP events require a full HTTPS URL, or HTTP on loopback, without credentials or query.")
        pilot_catalog = json.loads(Path(catalog).read_text(encoding="utf-8-sig"))
        validate_catalog(pilot_catalog)
        return cls(parsed, token, secret, pilot_catalog, os.environ.get("MES_WEB_ERP_TEST_MODE") == "1",
                   os.environ.get("MES_WEB_ERP_CA_FILE", ""))

    def ssl_context(self):
        return ssl.create_default_context(cafile=self.ca_file or None)


def validate_catalog(catalog):
    centers = catalog.get("work_centers") if isinstance(catalog, dict) else None
    products = catalog.get("products") if isinstance(catalog, dict) else None
    if (not isinstance(centers, dict) or not all(isinstance(value, str) for value in centers.values())
            or set(centers.values()) != set(PILOT_STATIONS) or not isinstance(products, dict) or not products):
        raise ValueError("The ERP catalog must map the four pilot work centers and at least one product.")
    for code, product in products.items():
        outputs = product.get("outputs") if isinstance(product, dict) else None
        boxes_per_package = product.get("boxes_per_package", 1) if isinstance(product, dict) else None
        if (not isinstance(outputs, dict) or not isinstance(product.get("color"), str)
                or type(boxes_per_package) is not int or boxes_per_package < 1
                or product["color"] not in COLORS or set(outputs) != set(PILOT_STATIONS)
                or not all(isinstance(value, str) and value.strip() for value in outputs.values())
                or outputs["konveyor"] != outputs["bantlama"] or outputs["paketleme"] != code):
            raise ValueError("The ERP catalog contains an invalid pilot product or operation output mapping.")


def signed_headers(path, body, secret, timestamp):
    digest = hashlib.sha256(body).hexdigest()
    canonical = f"POST\n{path}\n{timestamp}\n{digest}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()
    return {"Content-Type": "application/json", "X-ERP-Timestamp": str(timestamp), "X-ERP-Signature": f"v1={signature}"}


async def deliver_next_event(settings, manager, client, *, clock=time.time):
    pending = await asyncio.to_thread(manager.next_erp_event, clock())
    if pending is None:
        return False
    source_id, event = pending
    body = event["body"].encode("utf-8")
    path = settings.events_url.raw_path.decode("ascii")
    headers = signed_headers(path, body, settings.event_secret, int(clock()))
    try:
        response = await client.post(settings.events_url, content=body, headers=headers)
    except httpx.RequestError:
        outcome = "TRANSPORT_ERROR"
    else:
        outcome = f"HTTP_{response.status_code}"
        if response.status_code == 200:
            try:
                ack = response.json()
            except ValueError:
                ack = None
            result = ack.get("result") if isinstance(ack, dict) else None
            if (isinstance(result, str) and result in ACKNOWLEDGED_RESULTS
                    and ack.get("source_event_id") == source_id):
                original = ack.get("original_result")
                outcome = original if result == "DUPLICATE" and original in ("IGNORED_STALE", "UNKNOWN_JOB", "WARNING") else result
            else:
                outcome = "INVALID_ACK"
    await asyncio.to_thread(manager.record_erp_delivery, source_id, outcome=outcome, now=clock())
    if outcome not in {"PROCESSED", "DUPLICATE", "IGNORED_STALE"} and not event["attempts"]:
        LOG.warning("ERP event %s delivery outcome: %s", source_id, outcome)
    return True


async def deliver_events(settings, manager, ssl_context):
    async with httpx.AsyncClient(verify=ssl_context, timeout=5, trust_env=False,
                                 follow_redirects=False) as client:
        while True:
            try:
                if await deliver_next_event(settings, manager, client):
                    continue
            except OSError:
                LOG.exception("Unable to access the ERP outbox")
            await asyncio.sleep(1)
