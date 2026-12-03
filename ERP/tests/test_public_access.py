import asyncio
import json
import re
from dataclasses import dataclass
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from erp_production.app import app
from erp_production.config import Settings
from erp_production.db import Base, get_db
from erp_production.inventory import create_bom
from erp_production.models import BomAudit, Item, Station, StationOperation, StockBalance, WorkOrder
from erp_production.schemas import BomCreate, BomLineInput


@dataclass
class ASGIResponse:
    status_code: int
    headers: dict[str, str]
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8")


class ASGIClient:
    def __init__(self, asgi_app):
        self.app = asgi_app
        self.cookies: dict[str, str] = {}

    def get(self, path: str, *, send_cookies: bool = True) -> ASGIResponse:
        return self.request("GET", path, send_cookies=send_cookies)

    def post(self, path: str, *, data=None, json_body=None, send_cookies: bool = True) -> ASGIResponse:
        return self.request("POST", path, data=data, json_body=json_body, send_cookies=send_cookies)

    def request(self, method: str, path: str, *, data=None, json_body=None,
                send_cookies: bool = True) -> ASGIResponse:
        if json_body is not None:
            body = json.dumps(json_body).encode("utf-8")
            headers = [(b"content-type", b"application/json")]
        elif data is not None:
            body = urlencode(data).encode("utf-8")
            headers = [(b"content-type", b"application/x-www-form-urlencoded")]
        else:
            body = b""
            headers = []
        if send_cookies and self.cookies:
            cookie_header = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
            headers.append((b"cookie", cookie_header.encode("latin-1")))

        parsed_path = urlsplit(path)
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": parsed_path.path,
            "raw_path": parsed_path.path.encode("utf-8"),
            "query_string": parsed_path.query.encode("ascii"),
            "root_path": "",
            "headers": [(b"host", b"testserver"), *headers],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
            "state": {},
        }
        messages = []
        received_body = False

        async def receive():
            nonlocal received_body
            if not received_body:
                received_body = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)

        asyncio.run(self.app(scope, receive, send))
        response_start = next(message for message in messages if message["type"] == "http.response.start")
        response_headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in response_start["headers"]
        }
        for key, value in response_start["headers"]:
            if key.lower() == b"set-cookie":
                parsed_cookie = SimpleCookie()
                parsed_cookie.load(value.decode("latin-1"))
                self.cookies.update({name: morsel.value for name, morsel in parsed_cookie.items()})
        content = b"".join(message.get("body", b"") for message in messages
                           if message["type"] == "http.response.body")
        return ASGIResponse(response_start["status"], response_headers, content)


@pytest.fixture
def client_and_sessions():
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        with sessions() as session:
            yield session

    previous_overrides = app.dependency_overrides.copy()
    app.dependency_overrides[get_db] = override_get_db
    try:
        yield ASGIClient(app), sessions
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(previous_overrides)
        engine.dispose()


def test_main_pages_and_api_work_without_cookies(client_and_sessions) -> None:
    client, _ = client_and_sessions
    paths = ("/", "/items", "/boms", "/stock", "/routes", "/work-orders", "/imports")

    for path in paths:
        response = client.get(path, send_cookies=False)
        assert response.status_code == 200, path

    response = client.get("/api/v1/items", send_cookies=False)
    assert response.status_code == 200


def test_removed_entry_routes_are_not_registered(client_and_sessions) -> None:
    client, _ = client_and_sessions
    for path in ("/" + "log" + "in", "/" + "log" + "out"):
        assert client.get(path).status_code in (404, 405)
        assert client.post(path).status_code in (404, 405)


def test_templates_have_no_entry_or_exit_controls() -> None:
    template_dir = Path(__file__).parents[1] / "erp_production" / "templates"
    source = "\n".join(path.read_text() for path in template_dir.glob("*.html"))

    assert "Çıkış" not in source
    assert "Oturum aç" not in source
    assert "/" + "log" + "in" not in source


def test_settings_only_require_the_session_secret(monkeypatch) -> None:
    monkeypatch.delenv("ERP_" + "USERNAME", raising=False)
    monkeypatch.delenv("ERP_" + "PASSWORD", raising=False)
    monkeypatch.setenv("ERP_SESSION_SECRET", "session-secret-for-tests")
    monkeypatch.setenv("ERP_MES_GATEWAY", "mock")

    Settings.from_environment().validate()

    monkeypatch.delenv("ERP_SESSION_SECRET")
    with pytest.raises(RuntimeError, match="ERP_SESSION_SECRET"):
        Settings.from_environment().validate()


def test_form_post_still_requires_a_valid_csrf_token(client_and_sessions) -> None:
    client, _ = client_and_sessions
    page = client.get("/items")
    token_match = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert token_match is not None
    form_data = {"code": "CSRF-ITEM", "name": "CSRF item", "uom": "adet", "item_type": "raw"}

    rejected = client.post("/items", data={**form_data, "csrf_token": "invalid-token"})
    assert rejected.status_code == 403

    accepted = client.post("/items", data={**form_data, "csrf_token": token_match.group(1)})
    assert accepted.status_code == 303
    assert accepted.headers["location"] == "/items"


def test_bom_audit_uses_local_actor_without_browser_identity(client_and_sessions) -> None:
    client, sessions = client_and_sessions
    with sessions() as db:
        product = Item(code="FG-1", name="Finished", uom="adet", item_type="finished", active=True)
        component = Item(code="RM-1", name="Raw", uom="adet", item_type="raw", active=True)
        db.add_all((product, component))
        db.commit()
        product_id, component_id = product.id, component.id

    response = client.post(
        "/api/v1/boms",
        json_body={
            "product_item_id": product_id,
            "version": 1,
            "active": False,
            "lines": [{"component_item_id": component_id, "qty_per_unit": "2"}],
        },
    )
    assert response.status_code == 201, response.text

    with sessions() as db:
        audit = db.scalar(select(BomAudit))
        assert audit is not None
        assert audit.actor == "local-user"


def test_work_order_json_endpoints_serialize_operation_station_code(client_and_sessions) -> None:
    client, sessions = client_and_sessions
    with sessions() as db:
        product = Item(code="API-FG", name="API finished", uom="adet", item_type="finished", active=True)
        component = Item(code="API-RM", name="API raw", uom="adet", item_type="raw", active=True)
        station = Station(code="API-CUT", name="API cutting", mes_station_key="api-cut", active=True)
        db.add_all((product, component, station))
        db.flush()
        operation = StationOperation(station_id=station.id, name="Kesim", active=True)
        db.add_all((operation, StockBalance(item_id=product.id, on_hand=0),
                    StockBalance(item_id=component.id, on_hand=10)))
        db.flush()
        bom = create_bom(db, BomCreate(
            product_item_id=product.id,
            version=1,
            active=True,
            lines=[BomLineInput(component_item_id=component.id, qty_per_unit="1")],
        ), "api-test")
        product_id, bom_id, operation_id = product.id, bom.id, operation.id

    created_response = client.post("/api/v1/work-orders", json_body={
        "product_item_id": product_id,
        "bom_id": bom_id,
        "operation_id": operation_id,
        "target_qty": 1,
    })
    assert created_response.status_code == 201, created_response.text
    created = json.loads(created_response.text)
    order_id = created["id"]
    assert created["operations"][0]["station_code"] == "API-CUT"
    assert "work_center_code" not in created["operations"][0]

    for path in (
        "/api/v1/work-orders",
        f"/api/v1/work-orders/{order_id}",
        f"/api/v1/work-orders/{order_id}/operations",
    ):
        response = client.get(path)
        assert response.status_code == 200, f"{path}: {response.text}"
        payload = json.loads(response.text)
        rows = payload if isinstance(payload, list) else payload["operations"]
        assert rows[0]["station_code"] == "API-CUT"
        assert "work_center_code" not in rows[0]

    with sessions() as db:
        assert len(db.scalars(select(WorkOrder)).all()) == 1

