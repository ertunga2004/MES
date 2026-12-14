"""Atölye'nin yerel ERPNext örnek veri betiklerinin ortak REST istemcisi."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import quote

import httpx


URL = "http://127.0.0.1:8081"
COMPANY = "Atolye Konveyor"
COMPANY_ABBR = "ATL"
COUNTRY = "Türkiye"
CURRENCY = "TRY"


class SeedError(RuntimeError):
    """Atölye verisinin kurulumu güvenle sürdürülemedi."""


@contextmanager
def seed_lock():
    path = Path(tempfile.gettempdir()) / "atolye-erpnext-seed.lock"
    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SeedError("Atölye kurulum betiklerinden biri zaten çalışıyor.") from None
        yield


@contextmanager
def connect():
    key = os.environ.get("ATL_API_KEY")
    secret = os.environ.get("ATL_API_SECRET")
    password = os.environ.get("ATL_ADMIN_PASSWORD")
    with seed_lock(), httpx.Client(base_url=URL, timeout=120, trust_env=False) as session:
        erp = ERPNext(session, tuple(value for value in (key, secret, password) if value))
        if key and secret:
            session.headers["Authorization"] = f"token {key}:{secret}"
        elif key or secret or not password:
            raise SeedError("ATL_ADMIN_PASSWORD veya ATL_API_KEY ve ATL_API_SECRET birlikte gerekli.")
        else:
            erp.login(password)
        yield erp


class ERPNext:
    def __init__(self, session, secrets):
        self.session = session
        self.secrets = secrets

    def login(self, password):
        result = self.request("POST", "/api/method/login", json={"usr": "Administrator", "pwd": password})
        if result.get("message") != "Logged In":
            raise SeedError("ERPNext Administrator girişini onaylamadı.")
        response = self.send("GET", "/desk")
        match = re.search(r"frappe\.csrf_token\s*=\s*(['\"])([^'\"]+)\1", response.text)
        if not match:
            raise SeedError("ERPNext oturum doğrulama değeri alınamadı.")
        self.session.headers["X-Frappe-CSRF-Token"] = match[2]

    def send(self, method, path, **kwargs):
        try:
            response = self.session.request(method, path, **kwargs)
        except httpx.RequestError:
            raise SeedError(f"Yerel ERPNext'e ({URL}) ulaşılamadı.") from None
        if response.is_success:
            return response
        message = None
        try:
            payload = response.json()
            messages = json.loads(payload.get("_server_messages", "[]"))
            message = json.loads(messages[-1]).get("message") if messages else payload.get("exc_type")
        except (AttributeError, IndexError, TypeError, ValueError):
            pass
        if isinstance(message, str):
            for secret in self.secrets:
                message = message.replace(secret, "[gizli]")
            message = re.sub(r"<[^>]*>", "", message)[:400]
        else:
            message = "İstek reddedildi."
        raise SeedError(f"ERPNext HTTP {response.status_code} ({path}): {message}")

    def request(self, method, path, **kwargs):
        try:
            return self.send(method, path, **kwargs).json()
        except ValueError:
            raise SeedError(f"ERPNext geçerli JSON döndürmedi ({path}).") from None

    def method(self, name, **kwargs):
        return self.request("POST", f"/api/method/{name}", json=kwargs).get("message")

    def get(self, doctype, name):
        return self.request("GET", f"/api/resource/{quote(doctype, safe='')}/{quote(name, safe='')}")["data"]

    def list(self, doctype, filters, fields=("name",), limit=100):
        params = {"filters": json.dumps(filters), "fields": json.dumps(fields), "limit_page_length": limit}
        return self.request("GET", f"/api/resource/{quote(doctype, safe='')}", params=params)["data"]

    def find(self, doctype, filters):
        rows = self.list(doctype, filters, limit=2)
        if len(rows) > 1:
            raise SeedError(f"{doctype} için birden çok kayıt var: {filters}.")
        return self.get(doctype, rows[0]["name"]) if rows else None

    def create(self, doctype, values):
        return self.request("POST", f"/api/resource/{quote(doctype, safe='')}", json=values)["data"]

    def ensure(self, doctype, filters, values):
        doc = self.find(doctype, filters)
        if doc:
            print(f"var: {doctype} {doc['name']}")
            return doc
        doc = self.create(doctype, values)
        print(f"oluştu: {doctype} {doc['name']}")
        return doc

    def submit(self, doc):
        return self.method("frappe.client.submit", doc=doc) if doc["docstatus"] == 0 else doc


def require(condition, message):
    if not condition:
        raise SeedError(message)
