import sqlite3

import pytest

from local_erp_mes import application_environments, prepare_sample_database


def test_pair_overrides_old_mock_and_shares_catalog_and_credentials(tmp_path):
    erp = tmp_path / "ERP"
    erp.mkdir()
    (erp / "mes-pilot-catalog.example.json").write_text("{}")
    (erp / ".env").write_text("ERP_MES_GATEWAY=mock\nERP_MES_HTTP_BASE_URL=https://old.example\n")
    env = {"MES_WEB_MQTT_HOST": "broker.example", "MES_WEB_PUBLISH_ENABLED": "1"}

    erp_env, mes_env = application_environments(tmp_path, env)
    assert erp_env["ERP_MES_GATEWAY"] == "http"
    assert erp_env["ERP_MES_HTTP_BASE_URL"] == "http://127.0.0.1:18780"
    assert mes_env["MES_WEB_ERP_EVENTS_URL"] == "http://127.0.0.1:8000/api/mes/events"
    assert erp_env["ERP_MES_PILOT_CATALOG_PATH"] == mes_env["MES_WEB_ERP_CATALOG_PATH"]
    assert erp_env["ERP_MES_HTTP_TOKEN"] == mes_env["MES_WEB_ERP_COMMAND_TOKEN"]
    assert erp_env["ERP_MES_EVENT_SECRET"] == mes_env["MES_WEB_ERP_EVENT_SECRET"]
    assert erp_env["ERP_MES_HTTP_TOKEN"] != erp_env["ERP_MES_EVENT_SECRET"]
    assert mes_env["MES_WEB_MQTT_HOST"] == ""
    assert mes_env["MES_WEB_PUBLISH_ENABLED"] == "0"
    assert "ERP_MES_GATEWAY=mock" in (erp / ".env").read_text()
    assert application_environments(tmp_path, env) == (erp_env, mes_env)


def test_pair_preserves_existing_windows_database_and_catalog(tmp_path):
    erp = tmp_path / "ERP"
    erp.mkdir()
    (erp / "approved.json").write_text("{}")
    (erp / ".env").write_text("ERP_MES_PILOT_CATALOG_PATH=approved.json\nERP_PORT=8123\n")
    appdata = tmp_path / "windows profile"
    data_dir = appdata / "ERPProduction"
    data_dir.mkdir(parents=True)
    (data_dir / "erp.sqlite3").touch()

    erp_env, mes_env = application_environments(tmp_path, {"LOCALAPPDATA": str(appdata), "MES_WEB_PORT": "18180"})

    assert erp_env["ERP_DATA_DIR"] == str(data_dir)
    assert mes_env["MES_WEB_ERP_CATALOG_PATH"] == str(erp / "approved.json")
    assert erp_env["ERP_MES_HTTP_BASE_URL"] == "http://127.0.0.1:18180"
    assert mes_env["MES_WEB_ERP_EVENTS_URL"] == "http://127.0.0.1:8123/api/mes/events"


def test_sample_database_is_copied_once_and_keeps_existing_data(tmp_path):
    source = tmp_path / "ERP" / "data"
    source.mkdir(parents=True)
    with sqlite3.connect(source / "erp.sqlite3") as db:
        db.execute("create table catalog (name text)")
        db.execute("insert into catalog values ('sample')")

    target = tmp_path / ".local" / "erp-data"
    prepare_sample_database(tmp_path, target)
    with sqlite3.connect(target / "erp.sqlite3") as db:
        db.execute("insert into catalog values ('local')")
    prepare_sample_database(tmp_path, target)

    with sqlite3.connect(target / "erp.sqlite3") as db, sqlite3.connect(source / "erp.sqlite3") as db_source:
        assert db.execute("select name from catalog").fetchall() == [("sample",), ("local",)]
        assert db_source.execute("select name from catalog").fetchall() == [("sample",)]


@pytest.mark.parametrize("mes_install_fails", [False, True])
def test_erp_opens_before_mes_failure_and_keeps_running(tmp_path, monkeypatch, capsys, mes_install_fails):
    import local_erp_mes as launcher

    calls = []

    class Process:
        def __init__(self, name):
            self.name = name

        def wait(self):
            calls.append(("wait", self.name))
            return 0

    def create_process(command, **kwargs):
        name = "ERP" if "erp_production" in command else "MES"
        calls.append(("start", name))
        return Process(name)

    def wait_ready(name, *_):
        if name == "MES":
            raise RuntimeError("MES hazır yanıtı zaman aşımına uğradı.")
        calls.append(("ready", name))

    monkeypatch.setattr(launcher, "application_environments", lambda *_: (
        {"ERP_PORT": "8123", "ERP_DATA_DIR": str(tmp_path / "erp-data")},
        {"MES_WEB_PORT": "18180"},
    ))
    monkeypatch.setattr(launcher, "check_port", lambda *_: None)
    monkeypatch.setattr(launcher, "read_health", lambda *_: None)
    monkeypatch.setattr(launcher, "prepare_sample_database", lambda *_: None)
    monkeypatch.setattr(launcher.subprocess, "Popen", create_process)
    monkeypatch.setattr(launcher, "wait_until_ready", wait_ready)
    monkeypatch.setattr(launcher, "stop_services", lambda *_: None)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: calls.append(("browser", url)) or True)

    def install_mes(_):
        calls.append(("install", "MES"))
        raise RuntimeError("MES paket kurulumu başarısız.")

    monkeypatch.setattr(launcher, "prepare_mes_python", install_mes)
    launcher.run_pair(tmp_path, open_browser=True, install_mes=mes_install_fails)

    assert calls == [
        ("start", "ERP"),
        ("ready", "ERP"),
        ("browser", "http://127.0.0.1:8123"),
        ("install" if mes_install_fails else "start", "MES"),
        ("wait", "ERP"),
    ]
    assert "ERP açık. MES başlatılamadı" in capsys.readouterr().err


def test_existing_erp_opens_without_starting_a_second_process(tmp_path, monkeypatch):
    import local_erp_mes as launcher

    (tmp_path / "ERP").mkdir()
    opened = []
    monkeypatch.setattr(launcher, "read_health", lambda url: {"status": "ok", "application": "erp-production"})
    monkeypatch.setattr(launcher, "application_environments", lambda *_: (
        {"ERP_PORT": "8123", "ERP_DATA_DIR": str(tmp_path / "erp-data")},
        {"MES_WEB_PORT": "18180"},
    ))
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url) or True)
    def unexpected_process(*args, **kwargs):
        raise AssertionError("Running ERP should be reused.")
    monkeypatch.setattr(launcher.subprocess, "Popen", unexpected_process)

    launcher.run_pair(tmp_path, open_browser=True)

    assert opened == ["http://127.0.0.1:8123"]
