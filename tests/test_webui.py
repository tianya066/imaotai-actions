import base64
import json
import sys
import time

import pytest
from fastapi.testclient import TestClient

from webui import server, store
from webui.jobs import JobManager
from webui.scheduler import Scheduler

MOBILE = "1" + "3" * 10  # 11 位测试号码，避免写入真实手机号


def make_token(exp: int) -> str:
    header = base64.urlsafe_b64encode(json.dumps({"alg": "none"}).encode()).decode().rstrip("=")
    payload = base64.urlsafe_b64encode(json.dumps({"exp": exp}).encode()).decode().rstrip("=")
    return f"{header}.{payload}.signature"


ACCOUNT = {
    "mobile": MOBILE,
    "user_id": "10001",
    "device_id": "device-abc",
    "token": make_token(4102444800),
    "cookie": "cookie-value",
    "label": "主账号",
    "province": "四川省",
    "city": "成都市",
    "lat": "30.6",
    "lng": "104.0",
    "shop_id": "AUTO",
    "shop_mode": "SMART",
    "product_ids": ["10941"],
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    env_file = tmp_path / ".env"
    config_file.write_text(json.dumps({"accounts": [ACCOUNT]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(store, "CONFIG_FILE", config_file)
    monkeypatch.setattr(store, "ENV_FILE", env_file)
    return TestClient(server.app)


def test_state_masks_account(client):
    response = client.get("/api/state")
    assert response.status_code == 200
    data = response.json()
    account = data["accounts"][0]
    assert account["mobile_masked"] == server.mask_phone(MOBILE)
    assert account["token_days"] and account["token_days"] > 0
    assert data["settings"]["province"] == "四川省"


def test_mutation_requires_local_header(client):
    response = client.post("/api/accounts", json=ACCOUNT)
    assert response.status_code == 403

    ok = client.post("/api/accounts", json={**ACCOUNT, "label": "改名"}, headers={"X-IMAOTAI-UI": "1"})
    assert ok.status_code == 200
    state = client.get("/api/state").json()
    assert state["accounts"][0]["label"] == "改名"


def test_delete_account(client):
    response = client.delete(f"/api/accounts/{MOBILE}", headers={"X-IMAOTAI-UI": "1"})
    assert response.status_code == 200
    assert client.get("/api/state").json()["accounts"] == []


def test_partial_update_keeps_credentials(client):
    response = client.post(
        "/api/accounts",
        json={"mobile": MOBILE, "label": "只改备注", "token": "", "cookie": ""},
        headers={"X-IMAOTAI-UI": "1"},
    )
    assert response.status_code == 200
    account = client.get("/api/state").json()["accounts"][0]
    assert account["label"] == "只改备注"
    assert account["has_cookie"] is True


def test_settings_roundtrip(client):
    response = client.post(
        "/api/settings",
        json={"reserve_time": "09:05", "sckey": "SCT123", "proxy": ""},
        headers={"X-IMAOTAI-UI": "1"},
    )
    assert response.status_code == 200
    settings = client.get("/api/state").json()["settings"]
    assert settings["reserve_time"] == "09:05"
    assert settings["notify"]["sckey"] is True
    assert store.ENV_FILE.read_text(encoding="utf-8").count("SCKEY=SCT123") == 1


class FakeGeoResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"principalSubdivision": "四川省", "city": "成都市"}


def test_geo_reverse(client, monkeypatch):
    monkeypatch.setattr(server.requests, "get", lambda *args, **kwargs: FakeGeoResponse())
    response = client.get("/api/geo/reverse?lat=30.6&lng=104.0", headers={"X-IMAOTAI-UI": "1"})
    assert response.status_code == 200
    assert response.json()["province"] == "四川省"
    assert response.json()["city"] == "成都市"


def test_geo_reverse_invalid_coordinates(client):
    response = client.get("/api/geo/reverse?lat=999&lng=0", headers={"X-IMAOTAI-UI": "1"})
    assert response.status_code == 400


class FakeSearchResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> list:
        return [
            {
                "lat": "30.6558",
                "lon": "104.0810",
                "display_name": "成都太古里, 锦江区, 成都市, 四川省",
                "address": {"state": "四川省", "city": "成都市"},
            }
        ]


def test_geo_search_osm(client, monkeypatch):
    monkeypatch.setattr(server, "amap_key", lambda: "")
    monkeypatch.setattr(server.requests, "get", lambda *args, **kwargs: FakeSearchResponse())
    response = client.get("/api/geo/search?q=太古里", headers={"X-IMAOTAI-UI": "1"})
    assert response.status_code == 200
    data = response.json()
    assert data["city"] == "成都市"
    assert data["source"] == "openstreetmap"
    assert data["coord"] == "gcj02"


def test_job_manager_runs_subprocess(tmp_path):
    manager = JobManager()
    job = manager.start("echo", [sys.executable, "-c", "print('hello-job')"])
    for _ in range(100):
        if job.status != "running":
            break
        time.sleep(0.05)
    snapshot = job.snapshot(0)
    assert snapshot["status"] == "success"
    assert any("hello-job" in line for line in snapshot["lines"])


class _FakeClock:
    value = "08:55"

    @classmethod
    def now(cls):
        import datetime as dt

        hour, minute = (int(part) for part in cls.value.split(":"))
        return dt.datetime(2026, 12, 3, hour, minute, 10)


def test_scheduler_triggers_once_per_day(tmp_path, monkeypatch):
    import webui.scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(scheduler_module, "datetime", _FakeClock)

    fired: list[str] = []
    scheduler = Scheduler(fired.append)
    scheduler.update({"enabled": True, "reserve": "08:55", "query": "18:10"})

    _FakeClock.value = "08:55"
    scheduler._tick()
    scheduler._tick()
    assert fired == ["all"]

    _FakeClock.value = "18:10"
    scheduler._tick()
    assert fired == ["all", "query"]


def test_scheduler_respects_disable(tmp_path, monkeypatch):
    import webui.scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(scheduler_module, "datetime", _FakeClock)

    fired: list[str] = []
    scheduler = Scheduler(fired.append)
    scheduler.update({"enabled": False, "reserve": "08:55"})

    _FakeClock.value = "08:55"
    scheduler._tick()
    assert fired == []


def test_schedule_api_roundtrip(client, monkeypatch, tmp_path):
    import webui.scheduler as scheduler_module

    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "state.json")
    response = client.post(
        "/api/schedule",
        json={"enabled": True, "reserve": "08:50", "query": "18:20"},
        headers={"X-IMAOTAI-UI": "1"},
    )
    assert response.status_code == 200
    data = response.json()["schedule"]
    assert data["reserve"] == "08:50"
    assert data["query"] == "18:20"
    assert client.get("/api/state").json()["schedule"]["reserve"] == "08:50"
