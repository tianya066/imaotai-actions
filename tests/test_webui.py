import base64
import json
import sys
import time
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from webui import scheduler as scheduler_module
from webui import server, store
from webui.jobs import JobManager
from webui.scheduler import GRACE_MINUTES, Scheduler

MOBILE = "1" + "3" * 10  # 11 位测试号码，避免写入真实手机号
HEADERS = {"X-IMAOTAI-UI": "1"}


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
    "shop_id": "SHOP9",
    "shop_mode": "NEAREST",
    "product_ids": ["10941"],
}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    config_file = tmp_path / "config.json"
    env_file = tmp_path / ".env"
    config_file.write_text(json.dumps({"accounts": [ACCOUNT]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(store, "CONFIG_FILE", config_file)
    monkeypatch.setattr(store, "ENV_FILE", env_file)
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "state.json")
    return TestClient(server.app)


def test_state_masks_account(client):
    response = client.get("/api/state", headers=HEADERS)
    assert response.status_code == 200
    data = response.json()
    account = data["accounts"][0]
    assert account["mobile_masked"] == server.mask_phone(MOBILE)
    # 列表视图不得回传完整手机号与精确坐标
    assert "mobile" not in account
    assert "lat" not in account and "lng" not in account
    assert account["token_days"] and account["token_days"] > 0
    assert account["product_count"] == 1
    assert data["settings"]["province"] == "四川省"


def test_state_requires_local_header(client):
    assert client.get("/api/state").status_code == 403


def test_account_detail_returns_editable_fields(client):
    listed = client.get("/api/state", headers=HEADERS).json()["accounts"][0]
    detail = client.get(f"/api/accounts/{listed['id']}", headers=HEADERS)
    assert detail.status_code == 200
    body = detail.json()
    assert body["lat"] == "30.6"
    assert body["shop_id"] == "SHOP9"
    assert body["product_ids"] == ["10941"]


def test_mutation_requires_local_header(client):
    response = client.post("/api/accounts", json=ACCOUNT)
    assert response.status_code == 403

    ok = client.post("/api/accounts", json={**ACCOUNT, "label": "改名"}, headers=HEADERS)
    assert ok.status_code == 200
    state = client.get("/api/state", headers=HEADERS).json()
    assert state["accounts"][0]["label"] == "改名"


def test_delete_account(client):
    response = client.delete(f"/api/accounts/{MOBILE}", headers=HEADERS)
    assert response.status_code == 200
    assert client.get("/api/state", headers=HEADERS).json()["accounts"] == []


def test_partial_update_keeps_credentials_and_scope(client):
    # 仅改备注：不得把固定门店/选店模式/商品列表重置为新建默认值
    response = client.post(
        "/api/accounts",
        json={"mobile": MOBILE, "label": "只改备注", "token": "", "cookie": "", "device_id": ""},
        headers=HEADERS,
    )
    assert response.status_code == 200
    listed = client.get("/api/state", headers=HEADERS).json()["accounts"][0]
    detail = client.get(f"/api/accounts/{listed['id']}", headers=HEADERS).json()
    assert listed["label"] == "只改备注"
    assert detail["shop_id"] == "SHOP9"
    assert detail["shop_mode"] == "NEAREST"
    assert detail["product_ids"] == ["10941"]
    # 凭证空值不覆盖
    assert listed["has_cookie"] is True


def test_create_new_account_assigns_id(client):
    response = client.post(
        "/api/accounts",
        json={"mobile": "1" + "9" * 10, "user_id": "2", "device_id": "d2", "token": make_token(4102444800)},
        headers=HEADERS,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["created"] is True
    assert body["account"]["id"]
    # 新建补默认值
    detail = client.get(f"/api/accounts/{body['account']['id']}", headers=HEADERS).json()
    assert detail["shop_id"] == "AUTO"
    assert detail["shop_mode"] == "SMART"


def test_corrupt_config_rejected_not_overwritten(client, tmp_path):
    store.CONFIG_FILE.write_text("{ broken", encoding="utf-8")
    original = store.CONFIG_FILE.read_bytes()
    response = client.get("/api/state", headers=HEADERS)
    assert response.status_code == 500
    # 损坏文件保持原样，不被后续读取覆盖
    assert store.CONFIG_FILE.read_bytes() == original


def test_settings_roundtrip(client):
    response = client.post(
        "/api/settings",
        json={"reserve_time": "09:05", "sckey": "SCT123", "proxy": "http://u:pass@127.0.0.1:9"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    settings = client.get("/api/state", headers=HEADERS).json()["settings"]
    assert settings["reserve_time"] == "09:05"
    assert settings["notify"]["sckey"] is True
    # 代理密码在返回中被脱敏
    assert "pass" not in settings["proxy"]
    assert store.ENV_FILE.read_text(encoding="utf-8").count("SCKEY=SCT123") == 1


def test_env_value_newline_sanitized(client):
    client.post(
        "/api/settings",
        json={"province": "四川\nIMAOTAI_LAT=999"},
        headers=HEADERS,
    )
    text = store.ENV_FILE.read_text(encoding="utf-8")
    # 换行被清洗为空格，注入的键不会成为独立配置行
    assert not any(line.startswith("IMAOTAI_LAT=") for line in text.splitlines())
    assert "IMAOTAI_PROVINCE=四川" in text


class FakeGeoResponse:
    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return {"principalSubdivision": "四川省", "city": "成都市"}


def test_geo_reverse(client, monkeypatch):
    monkeypatch.setattr(server.requests, "get", lambda *args, **kwargs: FakeGeoResponse())
    response = client.get("/api/geo/reverse?lat=30.6&lng=104.0", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["province"] == "四川省"
    assert response.json()["city"] == "成都市"


def test_geo_reverse_invalid_coordinates(client):
    response = client.get("/api/geo/reverse?lat=999&lng=0", headers=HEADERS)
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
    response = client.get("/api/geo/search?q=太古里", headers=HEADERS)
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


def test_mode_argv_differs_frozen_vs_source(monkeypatch):
    manager = JobManager()
    monkeypatch.setattr("webui.jobs.is_frozen", lambda: False)
    assert manager.mode_argv("check")[:3] == [manager._executable(), "-m", "imaotai"]
    assert manager.mode_argv("check", dry_run=True)[-1] == "--dry-run"
    monkeypatch.setattr("webui.jobs.is_frozen", lambda: True)
    argv = manager.mode_argv("check")
    assert argv[0] == manager._executable()
    assert "-m" not in argv and "imaotai" not in argv
    assert argv[1:3] == ["--mode", "check"]


def test_github_sync_rejects_bad_input(client, monkeypatch):
    # 仓库格式非法
    assert client.post("/api/sync-github", json={"repo": "bad repo", "confirm": "bad repo"}, headers=HEADERS).status_code == 400
    # 未确认目标
    assert client.post("/api/sync-github", json={"repo": "a/b", "confirm": ""}, headers=HEADERS).status_code == 400
    # 已确认但本地无 token 账号 -> 拒绝覆盖
    store.save_config({"accounts": [{"mobile": MOBILE, "user_id": "1", "device_id": "d"}]})
    resp = client.post("/api/sync-github", json={"repo": "a/b", "confirm": "a/b"}, headers=HEADERS)
    assert resp.status_code == 400
    assert "拒绝" in resp.json()["detail"]


def test_github_sync_valid_paths_to_job(client, monkeypatch):
    started = {}

    def fake_start(repo, body, variables):
        started["repo"] = repo
        from webui.jobs import Job

        return Job(id="job-x", label="sync", argv=[])

    monkeypatch.setattr(server.jobs, "start_github_sync", fake_start)
    resp = client.post("/api/sync-github", json={"repo": "owner/repo", "confirm": "owner/repo"}, headers=HEADERS)
    assert resp.status_code == 200
    assert started["repo"] == "owner/repo"
    assert resp.json()["job_id"] == "job-x"


def _set_clock(monkeypatch, value: datetime) -> None:
    monkeypatch.setattr(scheduler_module, "now_cn", lambda: value)


def test_scheduler_dispatches_then_records(client, monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s1.json")
    fired = []
    scheduler = Scheduler(lambda mode: fired.append(mode) or f"job-{len(fired)}")
    scheduler.update({"enabled": True, "reserve": "08:55", "query": "18:10"})

    _set_clock(monkeypatch, datetime(2026, 12, 3, 8, 55, 10))
    scheduler._tick()
    scheduler._tick()  # 同一分钟第二次不应重复派发
    assert fired == ["all"]
    rec = scheduler.state()["runs"]["reserve"]
    assert rec["status"] == "started" and rec["job_id"] == "job-1"

    _set_clock(monkeypatch, datetime(2026, 12, 3, 18, 10, 5))
    scheduler._tick()
    assert fired == ["all", "query"]


def test_scheduler_busy_retries_within_grace(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s2.json")
    attempts = {"n": 0}

    def flaky(mode):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("已有任务在运行")
        return "job-ok"

    scheduler = Scheduler(flaky)
    scheduler.update({"enabled": True, "reserve": "08:55", "query": ""})

    _set_clock(monkeypatch, datetime(2026, 12, 3, 8, 55, 10))
    scheduler._tick()
    # 忙碌时不得记为成功，应可补跑
    assert scheduler.state()["runs"]["reserve"]["status"] == "skipped"

    _set_clock(monkeypatch, datetime(2026, 12, 3, 8, 56, 10))
    scheduler._tick()
    assert scheduler.state()["runs"]["reserve"]["status"] == "started"


def test_scheduler_ignores_outside_grace(monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s3.json")
    fired = []
    scheduler = Scheduler(lambda mode: fired.append(mode) or "j")
    scheduler.update({"enabled": True, "reserve": "08:55", "query": ""})
    # 已过补跑窗口，不应再触发
    _set_clock(monkeypatch, datetime(2026, 12, 3, 9, 10 + GRACE_MINUTES))
    scheduler._tick()
    assert fired == []


def test_scheduler_respects_disable(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s4.json")
    fired = []
    scheduler = Scheduler(lambda mode: fired.append(mode))
    scheduler.update({"enabled": False, "reserve": "08:55"})
    _set_clock(monkeypatch, datetime(2026, 12, 3, 8, 55, 5))
    scheduler._tick()
    assert fired == []


def test_scheduler_corrupt_defaults_disabled(tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s5.json")
    (tmp_path / "s5.json").write_text("{ broken", encoding="utf-8")
    fired = []
    scheduler = Scheduler(lambda mode: fired.append(mode))
    _set_clock(monkeypatch, datetime(2026, 12, 3, 8, 55, 5))
    scheduler._tick()
    assert fired == []  # 损坏状态不得自动启用
    assert scheduler.state()["corrupt"] is True


def test_schedule_api_roundtrip(client, monkeypatch, tmp_path):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s6.json")
    response = client.post(
        "/api/schedule",
        json={"enabled": True, "reserve": "08:50", "query": "18:20"},
        headers=HEADERS,
    )
    assert response.status_code == 200
    data = response.json()["schedule"]
    assert data["reserve"] == "08:50"
    assert data["query"] == "18:20"
    assert data["next"]["reserve"]
    assert client.get("/api/state", headers=HEADERS).json()["schedule"]["reserve"] == "08:50"


def test_schedule_api_rejects_bad_time(client, tmp_path, monkeypatch):
    monkeypatch.setattr(scheduler_module, "STATE_FILE", tmp_path / "s7.json")
    response = client.post("/api/schedule", json={"reserve": "99:99"}, headers=HEADERS)
    assert response.status_code == 400
