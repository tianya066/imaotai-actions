"""端到端流程测试：本地 mock i茅台接口。"""

from __future__ import annotations

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest
from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad

import imaotai.client as client_module
from imaotai.constants import AES_IV, AES_KEY
from imaotai.main import main


class MockHandler(BaseHTTPRequestHandler):
    reserve_payloads: ClassVar[list[dict]] = []
    posted_paths: ClassVar[list[str]] = []
    base_url: ClassVar[str] = ""

    def log_message(self, format, *args):
        pass

    def _send(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if "/index/session/get/" in path:
            self._send({"code": 2000, "data": {"sessionId": 123, "itemList": [{"itemCode": "10941", "title": "测试酒"}]}})
        elif "/shop/list/slim/v3/" in path:
            self._send({"code": 2000, "data": {"shops": [{"shopId": "shop1", "items": [{"itemId": "10941", "inventory": 5}]}]}})
        elif path.endswith("/resource/get"):
            self._send({"code": 2000, "data": {"myserviceshops": {"url": f"{self.base_url}/shops.json"}}})
        elif path == "/shops.json":
            self._send(
                {
                    "shop1": {
                        "name": "测试门店",
                        "provinceName": "贵州省",
                        "cityName": "贵阳市",
                        "lat": "26.6",
                        "lng": "106.7",
                    }
                }
            )
        elif path.endswith("/isolationPage/getUserIsolationPageData"):
            self._send(
                {
                    "code": 2000,
                    "data": {
                        "xmy": 0,
                        "energy": 120,
                        "xmTravel": {"status": 1, "remainChance": 1},
                        "energyReward": {"value": 0},
                    },
                }
            )
        elif path.endswith("/synthesize/exchangeRateInfo"):
            self._send({"code": 2000, "data": {"currentPeriodCanConvertXmyNum": 10}})
        elif path.endswith("/xmTravel/getXmTravelReward"):
            self._send({"code": 2000, "data": {"travelRewardXmy": 5}})
        else:
            self._send({"code": 404, "message": "not found"}, 404)

    def do_POST(self):
        path = self.path.split("?")[0]
        MockHandler.posted_paths.append(path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            body = {}
        if path.endswith("/mall/reservation/add"):
            self.reserve_payloads.append(body)
            self._send({"code": 2000, "data": {"successDesc": "预约成功"}})
        elif path.endswith("/isolationPage/getUserEnergyAward"):
            self._send({"code": 200, "data": {"awardRule": [{"count": 10}]}})
        elif path.endswith("/xmyApplyingReward/cumulativelyApplyingDays"):
            self._send({"code": 2000, "data": {"previousDays": 6, "rewardReceived": {}}})
        elif path.endswith("/receiveCumulativelyApplyingReward"):
            self._send({"code": 2000, "data": {"count": 20}})
        elif path.endswith("/7DaysContinuouslyApplyingProgress"):
            self._send({"code": 2000, "data": {"previousProgress": 2}})
        elif path.endswith("/receive7DaysContinuouslyApplyingReward"):
            self._send({"code": 2000, "data": {"count": 30}})
        elif path.endswith("/xmTravel/startTravel"):
            self._send({"code": 2000, "data": {"startTravelTs": 1}})
        elif path.endswith(("/xmTravel/receiveReward", "/xmTravel/shareReward")):
            self._send({"code": 2000, "data": {}})
        elif path.endswith("/game/userinfo"):
            self._send({"code": 2000, "data": {"userId": "10000001"}})
        else:
            self._send({"code": 404, "message": "not found"}, 404)


@pytest.fixture()
def mock_server(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    MockHandler.base_url = base
    MockHandler.reserve_payloads = []
    MockHandler.posted_paths = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(client_module, "BASE_APP", base)
    monkeypatch.setattr(client_module, "BASE_STATIC", base)
    monkeypatch.setattr(client_module, "BASE_H5", base)
    yield server
    server.shutdown()


def _decrypt(act_param: str) -> dict:
    cipher = AES.new(AES_KEY.encode(), AES.MODE_CBC, AES_IV.encode())
    plain = unpad(cipher.decrypt(base64.b64decode(act_param)), AES.block_size)
    return json.loads(plain)


def test_full_flow_with_mock(monkeypatch, mock_server):
    from imaotai.utils import now_cn

    current = now_cn()
    reserve_time = (current.replace(second=0, microsecond=0)).strftime("%H:%M")
    account = {
        "label": "测试账号",
        "mobile": "13800000000",
        "user_id": "10000001",
        "device_id": "device-1",
        "token": "header.eyJleHAiOjE4OTM0NTYwMDB9.signature",
        "cookie": "MT-Token-Wap=abc;MT-Device-ID-Wap=device-1;",
        "province": "贵州省",
        "city": "贵阳市",
        "lat": "26.6",
        "lng": "106.7",
        "shop_id": "AUTO",
        "shop_mode": "SMART",
        "product_ids": ["10941"],
    }
    monkeypatch.setenv("IMAOTAI_ACCOUNTS", json.dumps([account], ensure_ascii=False))
    monkeypatch.setenv("IMAOTAI_MT_VERSION", "1.9.20")
    monkeypatch.setenv("IMAOTAI_RESERVE_TIME", reserve_time)
    monkeypatch.setenv("IMAOTAI_RESERVE_WINDOW_MINUTES", "180")

    code = main(["--mode", "all"])
    assert code == 0
    assert len(MockHandler.reserve_payloads) == 1
    decrypted = _decrypt(MockHandler.reserve_payloads[0]["actParam"])
    assert decrypted["itemInfoList"][0]["itemId"] == "10941"
    assert decrypted["shopId"] == "shop1"
    assert decrypted["sessionId"] == 123


def _account_payload() -> dict:
    return {
        "label": "测试账号",
        "mobile": "13800000000",
        "user_id": "10000001",
        "device_id": "device-1",
        "token": "header.eyJleHAiOjE4OTM0NTYwMDB9.signature",
        "cookie": "MT-Token-Wap=abc;MT-Device-ID-Wap=device-1;",
        "province": "贵州省",
        "city": "贵阳市",
        "lat": "26.6",
        "lng": "106.7",
        "shop_id": "AUTO",
        "shop_mode": "SMART",
        "product_ids": ["10941"],
    }


def test_dry_run_makes_no_write_requests(monkeypatch, mock_server):
    from imaotai.utils import now_cn

    current = now_cn()
    reserve_time = current.replace(second=0, microsecond=0).strftime("%H:%M")
    monkeypatch.setenv("IMAOTAI_ACCOUNTS", json.dumps([_account_payload()], ensure_ascii=False))
    monkeypatch.setenv("IMAOTAI_MT_VERSION", "1.9.20")
    monkeypatch.setenv("IMAOTAI_RESERVE_TIME", reserve_time)
    monkeypatch.setenv("IMAOTAI_RESERVE_WINDOW_MINUTES", "180")

    code = main(["--mode", "all", "--dry-run"])
    assert code == 0
    # 预约提交、奖励领取、旅行开始等写请求都应为零
    write_paths = [p for p in MockHandler.posted_paths if "/reservation/add" in p or "Award" in p or "Travel" in p or "Reward" in p]
    assert write_paths == []
    assert MockHandler.reserve_payloads == []


def test_check_failure_returns_nonzero(monkeypatch, mock_server):
    monkeypatch.setenv("IMAOTAI_ACCOUNTS", json.dumps([_account_payload()], ensure_ascii=False))
    monkeypatch.setenv("IMAOTAI_MT_VERSION", "1.9.20")

    def boom(self):
        raise client_module.ApiError("模拟账号失效", code=401)

    monkeypatch.setattr(client_module.MoutaiClient, "userinfo", boom)
    code = main(["--mode", "check"])
    assert code == 1
