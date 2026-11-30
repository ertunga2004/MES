"""MES gateway interface and deterministic in-memory mock."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import ssl
from threading import Lock
from typing import Any, Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, HTTPSHandler, ProxyHandler, Request, build_opener

from erp_production.config import Settings, settings


@dataclass(frozen=True)
class CommandResponse:
    result: str
    code: str | None = None
    message: str | None = None
    payload: dict[str, Any] | None = None


class MesGateway(Protocol):
    def release_route(self, payload: dict[str, Any]) -> CommandResponse: ...
    def release_work_order(self, payload: dict[str, Any]) -> CommandResponse: ...
    def pause_work_order(self, payload: dict[str, Any]) -> CommandResponse: ...
    def close_work_order(self, payload: dict[str, Any]) -> CommandResponse: ...
    def get_work_order_progress(self, mes_job_id: str) -> dict[str, Any] | None: ...


class MockMesGateway:
    """A process-local fake MES with request-ID idempotency."""

    def __init__(self, default_result: str = "APPLIED") -> None:
        if default_result not in {"APPLIED", "REJECTED", "ACCEPTED", "TIMEOUT"}:
            raise ValueError("Geçersiz Mock MES sonucu.")
        self.default_result = default_result
        self._next_results: deque[tuple[str, str | None, str | None]] = deque()
        self._responses: dict[str, tuple[dict[str, Any], CommandResponse]] = {}
        self._progress: dict[str, dict[str, Any]] = {}
        self._lock = Lock()

    def queue_result(
        self,
        result: str,
        code: str | None = None,
        message: str | None = None,
    ) -> None:
        if result not in {"APPLIED", "REJECTED", "ACCEPTED", "TIMEOUT"}:
            raise ValueError("Geçersiz Mock MES sonucu.")
        with self._lock:
            self._next_results.append((result, code, message))

    def _send(self, payload: dict[str, Any]) -> CommandResponse:
        request_id = payload["request_id"]
        with self._lock:
            previous = self._responses.get(request_id)
            if previous is not None:
                previous_body, response = previous
                if previous_body != payload:
                    return CommandResponse(
                        result="REJECTED",
                        code="IDEMPOTENCY_CONFLICT",
                        message="Aynı request_id farklı gövdeyle kullanıldı.",
                    )
                return response

            result, code, message = (
                self._next_results.popleft() if self._next_results else (self.default_result, None, None)
            )
            response = CommandResponse(
                result="APPLIED" if result == "TIMEOUT" else result,
                code=code if result != "TIMEOUT" else None,
                message=message if result != "TIMEOUT" else None,
                payload={
                    "request_id": request_id,
                    "result": "APPLIED" if result == "TIMEOUT" else result,
                    "mes_job_id": payload.get("mes_job_id"),
                    "work_order_no": payload.get("work_order_no"),
                    **({"error": {"code": code, "message": message}} if result == "REJECTED" else {}),
                },
            )
            # A timeout may mean the remote side applied the command and lost its response.
            self._responses[request_id] = (dict(payload), response)
            if response.result == "APPLIED" and payload.get("command") == "RELEASE":
                self._progress.setdefault(
                    payload["mes_job_id"],
                    {"work_order_state": "RELEASED", "completed_qty_total": payload.get("completed_qty", 0),
                     "reported_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")},
                )
            if result == "TIMEOUT":
                raise TimeoutError("Mock MES yanıtı zaman aşımına uğradı.")
            return response

    def release_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._send(payload)

    def release_route(self, payload: dict[str, Any]) -> CommandResponse:
        return self._send(payload)

    def pause_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._send(payload)

    def close_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._send(payload)

    def get_work_order_progress(self, mes_job_id: str) -> dict[str, Any] | None:
        with self._lock:
            progress = self._progress.get(mes_job_id)
            return dict(progress) if progress else None

    def record_progress(self, mes_job_id: str, completed_qty_total: int, state: str = "IN_PROGRESS") -> None:
        """Update simulated MES truth; used by the test simulator and local development."""
        if completed_qty_total < 0:
            raise ValueError("completed_qty_total negatif olamaz.")
        with self._lock:
            self._progress[mes_job_id] = {
                "work_order_state": state,
                "completed_qty_total": completed_qty_total,
                "reported_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            }


class NoMesRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class HttpMesGateway:
    """HTTPS adapter using the contract's default JSON field names."""

    def __init__(self, config: Settings = settings) -> None:
        self.config = config

    def _request(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8") if payload is not None else None
        headers = {"Accept": "application/json", "Authorization": f"Bearer {self.config.mes_http_token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.config.mes_http_base_url + path, data=body, headers=headers, method=method)
        context = ssl.create_default_context(cafile=self.config.mes_http_ca_file or None)
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=context), NoMesRedirect())
        try:
            with opener.open(request, timeout=self.config.mes_http_timeout_seconds) as response:
                raw = response.read()
        except HTTPError as exc:
            raw = exc.read()
            if 400 <= exc.code < 500:
                try:
                    error_body = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    error_body = {"code": f"HTTP_{exc.code}", "message": "MES isteği reddedildi."}
                if not isinstance(error_body, dict):
                    error_body = {"code": f"HTTP_{exc.code}", "message": "MES isteği reddedildi."}
                error = error_body.get("error") if isinstance(error_body.get("error"), dict) else error_body
                return {**error_body, "result": "REJECTED", "error": error}
            raise ConnectionError(f"MES HTTP {method} başarısız: HTTP_{exc.code}") from exc
        except (URLError, TimeoutError) as exc:
            raise ConnectionError(f"MES HTTP {method} başarısız: {type(exc).__name__}") from exc
        try:
            result = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("MES HTTP yanıtı geçerli JSON değil.") from exc
        if not isinstance(result, dict):
            raise ValueError("MES HTTP yanıtı JSON object olmalıdır.")
        return result

    def _command(self, path: str, payload: dict[str, Any]) -> CommandResponse:
        body = self._request("POST", path, payload)
        result = body.get("result")
        if result not in {"APPLIED", "REJECTED", "ACCEPTED"}:
            raise ValueError("MES HTTP yanıtında geçerli result yok.")
        error = body.get("error") if isinstance(body.get("error"), dict) else {}
        return CommandResponse(
            result=result,
            code=error.get("code"),
            message=error.get("message") or body.get("message"),
            payload=body,
        )

    def release_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._command(self.config.mes_release_path, payload)

    def release_route(self, payload: dict[str, Any]) -> CommandResponse:
        response = self._command(self.config.mes_release_route_path, payload)
        body = response.payload or {}
        if response.result == "APPLIED" and (
            body.get("contract_version") != "3" or body.get("request_id") != payload["request_id"]
            or body.get("work_order_no") != payload["work_order_no"] or body.get("work_order_state") != "RELEASED"
        ):
            raise ValueError("MES rota onayı gönderilen komutla eşleşmiyor.")
        return response

    def pause_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._command(self.config.mes_pause_path, payload)

    def close_work_order(self, payload: dict[str, Any]) -> CommandResponse:
        return self._command(self.config.mes_close_path, payload)

    def get_work_order_progress(self, mes_job_id: str) -> dict[str, Any] | None:
        path = self.config.mes_progress_path.format(mes_job_id=quote(mes_job_id, safe=""))
        try:
            return self._request("GET", path)
        except ConnectionError:
            raise
        except Exception as exc:
            raise ConnectionError("MES progress sorgusu başarısız.") from exc


mock_mes_gateway = MockMesGateway()
http_mes_gateway = HttpMesGateway()


def get_mes_gateway() -> MesGateway:
    if settings.mes_gateway_mode == "http":
        return http_mes_gateway
    return mock_mes_gateway

