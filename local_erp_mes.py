"""Start ERP and MES together over HTTP on this computer."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.request import ProxyHandler, build_opener
import venv
import webbrowser


ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
CREDENTIAL_KEYS = ("ERP_SESSION_SECRET", "ERP_MES_HTTP_TOKEN", "ERP_MES_EVENT_SECRET")


def resolved_from(directory: Path, value: str) -> Path:
    path = Path(value).expanduser()
    return (directory / path).resolve()


def generated_credentials(local: Path) -> dict[str, str]:
    local.mkdir(parents=True, exist_ok=True)
    path = local / "erp-mes-secrets.json"
    if not path.exists():
        values = {key: secrets.token_urlsafe(48) for key in CREDENTIAL_KEYS}
        try:
            with open(path, "x", encoding="utf-8", opener=lambda name, flags: os.open(name, flags, 0o600)) as target:
                json.dump(values, target)
        except FileExistsError:
            pass
    return json.loads(path.read_text(encoding="utf-8"))


def application_environments(root: Path, environment: dict[str, str]) -> tuple[dict[str, str], dict[str, str]]:
    from dotenv import dotenv_values

    erp_root = root / "ERP"
    local = root / ".local"
    settings = dotenv_values(erp_root / ".env", encoding="utf-8-sig")
    erp = {**{key: value for key, value in settings.items() if value is not None}, **environment}
    mes = dict(environment)
    if erp.get("ERP_ENVIRONMENT", "development").strip().lower() == "test":
        raise ValueError("Birlikte başlatma gerçek MES bağlantısı kullanır. ERP_ENVIRONMENT=test için ERP/start.ps1 kullanın.")

    erp_port = int(erp.get("ERP_PORT", "8000"))
    mes_port = int(mes.get("MES_WEB_PORT", "18780"))
    if not (0 < erp_port <= 65535 and 0 < mes_port <= 65535 and erp_port != mes_port):
        raise ValueError("ERP_PORT ve MES_WEB_PORT farklı ve 1–65535 arasında olmalıdır.")
    catalog = resolved_from(erp_root, erp.get("ERP_MES_PILOT_CATALOG_PATH") or "mes-pilot-catalog.example.json")
    if not catalog.is_file():
        raise FileNotFoundError(f"ERP–MES pilot kataloğu bulunamadı: {catalog}")

    data_dir = local / "erp-data"
    if appdata := erp.get("LOCALAPPDATA"):
        existing_dir = Path(appdata) / "ERPProduction"
        if (existing_dir / "erp.sqlite3").is_file():
            data_dir = existing_dir
    if configured_data_dir := erp.get("ERP_DATA_DIR"):
        data_dir = resolved_from(erp_root, configured_data_dir)

    missing = [key for key in CREDENTIAL_KEYS if not erp.get(key) or erp[key].startswith("replace-with-")]
    if missing:
        credentials = generated_credentials(local)
        erp.update({key: credentials[key] for key in missing})

    erp.update(
        ERP_HOST=HOST,
        ERP_PORT=str(erp_port),
        ERP_DATA_DIR=str(data_dir),
        ERP_MES_GATEWAY="http",
        ERP_MES_HTTP_BASE_URL=f"http://{HOST}:{mes_port}",
        ERP_MES_RELEASE_ROUTE_PATH="/api/mes/work-orders/release-route",
        ERP_MES_HTTP_CA_FILE="",
        ERP_MES_PILOT_CATALOG_PATH=str(catalog),
    )
    mes.update(
        MES_WEB_HOST=HOST,
        MES_WEB_PORT=str(mes_port),
        MES_WEB_STATION_PORTS_ENABLED="0",
        MES_WEB_WORKSPACE_PC_MODE="1",
        MES_WEB_MQTT_HOST="",
        MES_WEB_PUBLISH_ENABLED="0",
        MES_WEB_MANUAL_COMMAND_ENABLED="0",
        MES_WEB_ERP_EVENTS_URL=f"http://{HOST}:{erp_port}/api/mes/events",
        MES_WEB_ERP_COMMAND_TOKEN=erp["ERP_MES_HTTP_TOKEN"],
        MES_WEB_ERP_EVENT_SECRET=erp["ERP_MES_EVENT_SECRET"],
        MES_WEB_ERP_CATALOG_PATH=str(catalog),
        MES_WEB_ERP_CA_FILE="",
    )
    return erp, mes


def prepare_sample_database(root: Path, data_dir: Path) -> None:
    if data_dir != root / ".local" / "erp-data":
        return
    source = root / "ERP" / "data" / "erp.sqlite3"
    destination = data_dir / "erp.sqlite3"
    if destination.exists() or not source.is_file():
        return
    data_dir.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="sample-", suffix=".sqlite3", dir=data_dir)
    os.close(fd)
    temporary = Path(name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as original:
            with closing(sqlite3.connect(temporary)) as copy:
                original.backup(copy)
        if not destination.exists():
            temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def environment_python(environment: Path) -> Path:
    relative_python = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    return environment / relative_python


def requirements_digest(requirements: tuple[Path, ...]) -> str:
    return hashlib.sha256(b"\0".join(path.read_bytes() for path in requirements)).hexdigest()


def prepared(environment: Path, marker_name: str, requirements: tuple[Path, ...]) -> bool:
    marker = environment / marker_name
    return (environment_python(environment).is_file() and marker.is_file()
            and marker.read_text(encoding="utf-8").strip().lower() == requirements_digest(requirements))


def install_requirements(environment: Path, marker: str, requirements: tuple[Path, ...], name: str) -> Path:
    python = environment_python(environment)
    if prepared(environment, marker, requirements):
        return python
    print(f"{name} Python paketleri hazırlanıyor...", flush=True)
    try:
        if not python.is_file():
            venv.EnvBuilder(with_pip=True).create(environment)
        args = [arg for requirement in requirements for arg in ("-r", str(requirement))]
        subprocess.run([str(python), "-m", "pip", "install", "--timeout", "15", "--retries", "2", *args], check=True)
    except subprocess.SubprocessError as exc:
        raise RuntimeError(f"{name} paket kurulumu başarısız. Ayrıntı için üstteki pip çıktısına bakın.") from exc
    (environment / marker).write_text(requirements_digest(requirements), encoding="utf-8")
    return python


def prepare_python(root: Path) -> Path:
    erp = root / "ERP"
    legacy_environment = erp / ".venv"
    requirements = (erp / "requirements.txt",)
    combined = requirements + (root / "mes_web" / "requirements.txt",)
    if prepared(legacy_environment, ".erp-mes-requirements", combined):
        return environment_python(legacy_environment)
    return install_requirements(legacy_environment, ".requirements.sha256", requirements, "ERP")


def prepare_mes_python(root: Path) -> Path:
    erp = root / "ERP"
    legacy_environment = erp / ".venv"
    requirements = (erp / "requirements.txt", root / "mes_web" / "requirements.txt")
    if prepared(legacy_environment, ".erp-mes-requirements", requirements):
        return environment_python(legacy_environment)
    return install_requirements(root / ".local" / "mes-venv", ".requirements.sha256", requirements, "MES")


def local_url(port: str) -> str:
    return f"http://{HOST}:{port}"


def check_port(name: str, port: str) -> None:
    try:
        with socket.create_server((HOST, int(port))):
            pass
    except OSError as exc:
        raise RuntimeError(f"{name} için {HOST}:{port} açılamadı. {exc}") from exc


def read_health(url: str) -> dict | None:
    opener = build_opener(ProxyHandler({}))
    try:
        with opener.open(f"{url}/health", timeout=1) as response:
            health = json.load(response)
    except (OSError, ValueError):
        return None
    return health if isinstance(health, dict) else None


def erp_ready(url: str) -> bool:
    health = read_health(url)
    return health is not None and health.get("status") == "ok" and health.get("application") == "erp-production"


def wait_until_ready(name: str, url: str, process: subprocess.Popen) -> None:
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"{name} kapanmış (çıkış kodu {process.returncode}). Üstteki sunucu çıktısına bakın.")
        if name == "ERP":
            if erp_ready(url):
                return
        else:
            health = read_health(url)
            if health is not None and health.get("status") == "ok":
                return
        time.sleep(0.25)
    raise RuntimeError(f"{name} 90 saniyede hazır yanıtı vermedi ({url}/health). Üstteki sunucu çıktısına bakın.")


def show_erp(url: str, *, open_browser: bool) -> None:
    print(f"ERP hazır: {url}", flush=True)
    if open_browser:
        try:
            opened = webbrowser.open(url)
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            print(f"Tarayıcı otomatik açılamadı. ERP adresini açın: {url}", flush=True)


def stop_services(services: list[tuple[str, str, subprocess.Popen]]) -> None:
    for _, _, process in services:
        if process.poll() is not None:
            continue
        if os.name == "nt":
            try:
                process.send_signal(signal.CTRL_BREAK_EVENT)
            except OSError:
                process.terminate()
        else:
            process.terminate()
    for _, _, process in services:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run_pair(root: Path, *, open_browser: bool, install_mes: bool = False) -> int:
    erp_env, mes_env = application_environments(root, dict(os.environ))
    erp_port, mes_port = erp_env["ERP_PORT"], mes_env["MES_WEB_PORT"]
    erp_url, mes_url = local_url(erp_port), local_url(mes_port)
    if erp_ready(erp_url):
        show_erp(erp_url, open_browser=open_browser)
        print("Çalışan ERP açıldı. Ortak bağlantı ayarlarını yeniden yüklemek için mevcut ERP oturumunu durdurun.")
        return 0

    check_port("ERP", erp_port)
    prepare_sample_database(root, Path(erp_env["ERP_DATA_DIR"]))
    process_group = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
    print("ERP sunucusu başlatılıyor...", flush=True)
    erp = subprocess.Popen([sys.executable, "-m", "erp_production", "serve"], cwd=root / "ERP", env=erp_env,
                           creationflags=process_group)
    services = [("ERP", erp_url, erp)]
    try:
        wait_until_ready("ERP", erp_url, erp)
        show_erp(erp_url, open_browser=open_browser)
        try:
            check_port("MES", mes_port)
            mes_python = prepare_mes_python(root) if install_mes else Path(sys.executable)
            print("MES sunucusu başlatılıyor...", flush=True)
            mes = subprocess.Popen([str(mes_python), "-m", "mes_web"], cwd=root, env=mes_env,
                                   creationflags=process_group)
            services.append(("MES", mes_url, mes))
            wait_until_ready("MES", mes_url, mes)
            print(f"MES hazır: {mes_url}  |  ERP–MES: HTTP", flush=True)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            print(f"ERP açık. MES başlatılamadı: {exc}", file=sys.stderr, flush=True)
        return erp.wait()
    finally:
        stop_services(services)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="Start the services without opening a browser.")
    parser.add_argument("--prepared", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--install-mes", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if sys.version_info < (3, 11):
            raise RuntimeError("Python 3.11 veya üzeri gerekiyor.")
        if args.prepared:
            return run_pair(ROOT, open_browser=not args.no_browser, install_mes=args.install_mes)
        python = prepare_python(ROOT)
        command = [str(python), str(Path(__file__).resolve()), "--prepared", "--install-mes"]
        if args.no_browser:
            command.append("--no-browser")
        return subprocess.call(command)
    except KeyboardInterrupt:
        return 130
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
        print(f"ERP–MES başlatılamadı: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
