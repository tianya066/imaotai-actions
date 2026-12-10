"""i茅台 API 客户端。"""

from __future__ import annotations

import json
import math
import os
import random
import time
import uuid
from typing import Any
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

try:
    from curl_cffi import requests as curl_requests
    from curl_cffi.requests.exceptions import RequestException as CurlRequestException
except ImportError:  # pragma: no cover - optional browser TLS fallback
    curl_requests = None
    CurlRequestException = OSError

from .constants import (
    APP_BUNDLE_ID,
    BASE_APP,
    BASE_H5,
    BASE_STATIC,
    DEFAULT_MT_VERSION,
    MT_INFO,
    UA_IOS,
)
from .crypto import aes_cbc_encrypt, md5_sign
from .models import Account
from .utils import day_start_ms


class ApiError(RuntimeError):
    def __init__(self, message: str, code: Any = None, payload: dict[str, Any] | None = None):
        super().__init__(message)
        self.code = code
        self.payload = payload or {}


def _post_json(
    url: str,
    headers: dict[str, str],
    payload: dict[str, Any],
    timeout: float = 15.0,
    proxy: str | None = None,
) -> Any:
    """优先使用浏览器 TLS 指纹发送登录类请求，规避 WAF 对普通客户端指纹的拦截。"""
    proxies = {"http": proxy, "https": proxy} if proxy else None
    if curl_requests is not None:
        try:
            return curl_requests.post(
                url,
                headers=headers,
                json=payload,
                timeout=timeout,
                impersonate="chrome",
                proxies=proxies,
            )
        except (CurlRequestException, OSError, ValueError):
            pass
    return requests.post(url, headers=headers, data=json.dumps(payload), timeout=timeout, proxies=proxies)


def _haversine(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    lat1, lng1, lat2, lng2 = map(math.radians, [lat1, lng1, lat2, lng2])
    dlat = lat2 - lat1
    dlng = lng2 - lng1
    a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return round(6371.0 * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 3)


class MoutaiClient:
    def __init__(self, account: Account, timeout: float = 15.0, proxies: str | None = None):
        self.account = account
        self.timeout = timeout
        self.proxies = proxies or os.getenv("IMAOTAI_PROXY", "").strip() or None
        self.mt_version = account.mt_version or DEFAULT_MT_VERSION
        self.session = requests.Session()
        if self.proxies:
            self.session.proxies.update({"http": self.proxies, "https": self.proxies})
        retry = Retry(
            total=2,
            connect=2,
            read=2,
            backoff_factor=0.8,
            status_forcelist=(429, 500, 502, 503, 504),
            # 申购是写操作：传输层绝不自动重发 POST，避免结果未知时重复提交。
            allowed_methods=frozenset({"GET"}),
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=8, pool_maxsize=16)
        self.session.mount("https://", adapter)
        self.session.mount("http://", adapter)
        self.session.headers.update({"User-Agent": UA_IOS, "Accept": "application/json, text/plain, */*"})
        self._city_shop_cache: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
        self._resource_cache: dict[str, str] = {}

    # ------------------------------------------------------------------ headers

    def _app_headers(self, with_token: bool = True) -> dict[str, str]:
        account = self.account
        headers = {
            "User-Agent": UA_IOS,
            "MT-Network-Type": "WIFI",
            "MT-User-Tag": "0",
            "MT-K": str(int(time.time() * 1000)),
            "MT-Info": MT_INFO,
            "MT-APP-Version": self.mt_version,
            "Accept-Language": "zh-Hans-CN;q=1",
            "MT-Device-ID": account.device_id,
            "MT-Bundle-ID": APP_BUNDLE_ID,
            "Content-Type": "application/json",
            "MT-Request-ID": f"{int(time.time() * 1000)}{random.randint(1111111, 999999999)}",
            "userId": str(account.user_id),
        }
        if account.lat and account.lng:
            headers["MT-Lat"] = account.lat
            headers["MT-Lng"] = account.lng
        if with_token:
            headers["MT-Token"] = account.token
        if account.mt_r:
            headers["MT-R"] = account.mt_r
        if account.mt_sn:
            headers["MT-SN"] = account.mt_sn
        headers.update(account.extra_headers)
        return headers

    def _game_headers(self) -> dict[str, str]:
        account = self.account
        headers = {
            "MT-Device-ID": account.device_id,
            "MT-APP-Version": self.mt_version,
            "User-Agent": UA_IOS,
            "Cookie": f"MT-Token-Wap={account.normalized_cookie or account.token};MT-Device-ID-Wap={account.device_id};",
            "MT-Request-ID": f"{int(time.time() * 1000)}{random.randint(1111111, 999999999)}",
        }
        if account.lat and account.lng:
            headers["MT-Lat"] = account.lat
            headers["MT-Lng"] = account.lng
        if account.mt_r:
            headers["MT-R"] = account.mt_r
        if account.mt_sn:
            headers["MT-SN"] = account.mt_sn
        headers.update(account.extra_headers)
        return headers

    # ------------------------------------------------------------------ low level

    def _request(self, method: str, url: str, *, headers: dict[str, str] | None = None, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("timeout", self.timeout)
        # i茅台应用层有阿里云 WAF：普通 requests 的 TLS 指纹会被 403。
        # 优先使用 curl_cffi 的 Chrome 指纹；本地 mock 或 curl_cffi 缺失时回退 requests。
        response = None
        if curl_requests is not None:
            try:
                proxy_map = {"http": self.proxies, "https": self.proxies} if self.proxies else None
                response = curl_requests.request(
                    method,
                    url,
                    headers=headers,
                    impersonate="chrome",
                    proxies=proxy_map,
                    **kwargs,
                )
            except (CurlRequestException, OSError, ValueError):
                response = None
        if response is None:
            response = self.session.request(method, url, headers=headers, **kwargs)
        text = response.text or ""
        if response.status_code >= 400:
            raise ApiError(f"HTTP {response.status_code}: {text[:240]}", code=response.status_code)
        try:
            data = response.json()
        except ValueError as exc:
            raise ApiError(f"非 JSON 响应（{response.status_code}）: {text[:240]}") from exc
        if not isinstance(data, dict):
            raise ApiError(f"响应结构异常: {str(data)[:240]}")
        return data

    @staticmethod
    def _ensure_ok(data: dict[str, Any], context: str) -> dict[str, Any]:
        code = data.get("code")
        if code in (2000, 200):
            return data
        detail = data.get("message") or (data.get("data") or {}).get("updateDesc") or "未知错误"
        raise ApiError(f"{context}失败: [{code}] {detail}", code=code, payload=data)

    # ------------------------------------------------------------------ login

    @staticmethod
    def send_vcode(
        mobile: str,
        device_id: str,
        mt_version: str = DEFAULT_MT_VERSION,
        lat: str = "",
        lng: str = "",
        proxy: str | None = None,
    ) -> dict[str, Any]:
        timestamp = int(time.time() * 1000)
        payload = {
            "mobile": mobile,
            "md5": md5_sign(mobile, timestamp),
            "timestamp": str(timestamp),
        }
        headers = {
            "MT-Device-ID": device_id,
            "MT-APP-Version": mt_version,
            "User-Agent": UA_IOS,
            "Content-Type": "application/json",
            "MT-Info": MT_INFO,
            "MT-K": str(int(time.time() * 1000)),
            "MT-Network-Type": "WIFI",
            "MT-User-Tag": "0",
            "MT-Bundle-ID": APP_BUNDLE_ID,
            "Accept-Language": "zh-Hans-CN;q=1",
            "MT-Token": "1",
            "MT-Request-ID": str(uuid.uuid4()),
        }
        if lat and lng:
            headers["MT-Lat"] = lat
            headers["MT-Lng"] = lng
        mt_r = os.getenv("IMAOTAI_MT_R", "").strip()
        if mt_r:
            headers["MT-R"] = mt_r
        response = _post_json(
            f"{BASE_APP}/xhr/front/user/register/vcode",
            headers,
            payload,
            proxy=proxy or os.getenv("IMAOTAI_PROXY", "").strip() or None,
        )
        text = response.text or ""
        if response.status_code >= 400:
            raise ApiError(f"发送验证码 HTTP {response.status_code}: {text[:240]}", code=response.status_code)
        try:
            data = response.json()
        except ValueError as exc:
            raise ApiError(f"发送验证码返回非 JSON: {text[:240]}") from exc
        if data.get("code") != 2000:
            raise ApiError(f"发送验证码失败: {data.get('message')}", code=data.get("code"), payload=data)
        return data

    @staticmethod
    def login(
        mobile: str,
        code: str,
        device_id: str,
        mt_version: str = DEFAULT_MT_VERSION,
        lat: str = "",
        lng: str = "",
        proxy: str | None = None,
    ) -> dict[str, Any]:
        timestamp = int(time.time() * 1000)
        payload = {
            "mobile": mobile,
            "vCode": code,
            "md5": md5_sign(mobile + code, timestamp),
            "timestamp": str(timestamp),
            "MT-APP-Version": mt_version,
        }
        headers = {
            "MT-Device-ID": device_id,
            "MT-APP-Version": mt_version,
            "User-Agent": UA_IOS,
            "Content-Type": "application/json",
            "MT-Info": MT_INFO,
            "MT-K": str(int(time.time() * 1000)),
            "MT-Network-Type": "WIFI",
            "MT-User-Tag": "0",
            "MT-Bundle-ID": APP_BUNDLE_ID,
            "Accept-Language": "zh-Hans-CN;q=1",
            "MT-Token": "1",
            "MT-Request-ID": str(uuid.uuid4()),
        }
        if lat and lng:
            headers["MT-Lat"] = lat
            headers["MT-Lng"] = lng
        mt_r = os.getenv("IMAOTAI_MT_R", "").strip()
        if mt_r:
            headers["MT-R"] = mt_r
        response = _post_json(
            f"{BASE_APP}/xhr/front/user/register/login",
            headers,
            payload,
            proxy=proxy or os.getenv("IMAOTAI_PROXY", "").strip() or None,
        )
        text = response.text or ""
        if response.status_code >= 400:
            raise ApiError(f"登录 HTTP {response.status_code}: {text[:240]}", code=response.status_code)
        try:
            data = response.json()
        except ValueError as exc:
            raise ApiError(f"登录返回非 JSON: {text[:240]}") from exc
        if data.get("code") != 2000:
            raise ApiError(f"登录失败: {data.get('message')}", code=data.get("code"), payload=data)
        return data.get("data", {})

    # ------------------------------------------------------------------ session / resource / shops

    def get_session(self, day: Any = None) -> tuple[int, dict[str, Any]]:
        day_ms = day_start_ms(day)
        data = self._request(
            "GET",
            f"{BASE_STATIC}/mt-backend/xhr/front/mall/index/session/get/{day_ms}",
        )
        self._ensure_ok(data, "获取每日场次")
        payload = data.get("data") or {}
        session_id = payload.get("sessionId") or 0
        return int(session_id), payload

    def get_special_session(self, kind: str) -> dict[str, Any]:
        timestamp = int(time.time() * 1000)
        if kind == "weekend":
            url = f"{BASE_H5}/xhr/front/mall/index/special/session/getByType/3?__timestamp={timestamp}&"
        elif kind in {"zodiac", "snake"}:
            url = f"{BASE_H5}/xhr/front/mall/index/special/session/getByType/5?__timestamp={timestamp}"
        elif kind == "month_end":
            url = f"{BASE_H5}/xhr/front/mall/index/special/session/get?__timestamp={timestamp}&"
        else:
            raise ValueError(f"未知场次类型: {kind}")
        data = self._request("GET", url, headers=self._app_headers())
        self._ensure_ok(data, f"获取 {kind} 场次")
        return data.get("data") or {}

    def _get_resource_url(self, key: str) -> str:
        if key in self._resource_cache:
            return self._resource_cache[key]
        data = self._request("GET", f"{BASE_STATIC}/mt-backend/xhr/front/mall/resource/get")
        self._ensure_ok(data, "获取资源配置")
        payload = data.get("data") or {}
        candidates = [
            (payload.get(key) or {}).get("url"),
            (payload.get("myserviceshops") or {}).get("url"),
            (payload.get("mtshops_pc") or {}).get("url"),
            (payload.get("mtshops") or {}).get("url"),
        ]
        url = next((item for item in candidates if item), "")
        if not url:
            raise ApiError("资源配置中没有找到门店列表地址")
        self._resource_cache[key] = url
        return url

    def get_city_shops(self, province: str, city: str) -> dict[str, dict[str, Any]]:
        cache_key = (province, city)
        if cache_key in self._city_shop_cache:
            return self._city_shop_cache[cache_key]
        url = self._get_resource_url("myserviceshops")
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        raw = response.json()
        shops: dict[str, dict[str, Any]] = {}
        for shop_id, info in raw.items():
            if not isinstance(info, dict):
                continue
            if info.get("provinceName") == province and info.get("cityName") == city:
                shops[str(shop_id)] = {
                    "shopId": str(shop_id),
                    "name": info.get("name", ""),
                    "lat": info.get("lat"),
                    "lng": info.get("lng"),
                    "provinceName": info.get("provinceName", ""),
                    "cityName": info.get("cityName", ""),
                }
        self._city_shop_cache[cache_key] = shops
        return shops

    def get_product_shops(self, province: str, item_id: str, session_id: int, day: Any = None) -> list[dict[str, Any]]:
        day_ms = day_start_ms(day)
        url = (
            f"{BASE_STATIC}/mt-backend/xhr/front/mall/shop/list/slim/v3/"
            f"{session_id}/{province}/{item_id}/{day_ms}"
        )
        data = self._request("GET", url)
        if data.get("code") == 404:
            raise ApiError(f"商品 {item_id} 门店列表 404，请检查省份/商品 ID", code=404, payload=data)
        self._ensure_ok(data, f"获取商品 {item_id} 可预约门店")
        result: list[dict[str, Any]] = []
        for shop in (data.get("data") or {}).get("shops", []) or []:
            shop_id = str(shop.get("shopId", ""))
            for item in shop.get("items", []) or []:
                if str(item.get("itemId")) == str(item_id):
                    result.append({"shopId": shop_id, "inventory": int(item.get("inventory") or 0)})
                    break
        return result

    def pick_shop(
        self,
        item_id: str,
        session_id: int,
        *,
        shop_id: str = "AUTO",
        shop_mode: str = "SMART",
        province: str = "",
        city: str = "",
        lat: str = "",
        lng: str = "",
        exclude: set[str] | None = None,
    ) -> str:
        if shop_id and shop_id.upper() != "AUTO":
            return shop_id
        mode = (shop_mode or "SMART").upper()
        if not province or not city:
            raise ApiError("SHOP_ID=AUTO 时必须配置 province / city")
        if mode != "INVENTORY" and (not lat or not lng):
            raise ApiError("SHOP_MODE=SMART/NEAREST 时必须配置 lat / lng")
        exclude = exclude or set()
        candidates = [s for s in self.get_product_shops(province, item_id, session_id) if s["shopId"] not in exclude]
        if not candidates:
            raise ApiError(f"商品 {item_id} 在 {province}{city} 没有可预约门店")

        city_shops = self.get_city_shops(province, city)
        enriched: list[dict[str, Any]] = []
        for candidate in candidates:
            info = city_shops.get(candidate["shopId"])
            if not info:
                continue
            item = {**info, "inventory": candidate["inventory"]}
            try:
                item["distance"] = _haversine(float(lat), float(lng), float(info["lat"]), float(info["lng"]))
            except (TypeError, ValueError):
                item["distance"] = 99999
            enriched.append(item)
        if not enriched:
            raise ApiError(f"商品 {item_id} 在 {province}{city} 的门店均不在可预约列表")

        if mode == "INVENTORY":
            return max(enriched, key=lambda item: item["inventory"])["shopId"]
        if mode == "NEAREST":
            return min(enriched, key=lambda item: item["distance"])["shopId"]
        in_stock = [item for item in enriched if item["inventory"] > 0]
        return min(in_stock or enriched, key=lambda item: item["distance"])["shopId"]

    # ------------------------------------------------------------------ reservation

    def reserve(self, item_id: str, shop_id: str, session_id: int) -> dict[str, Any]:
        payload = {
            "itemInfoList": [{"count": 1, "itemId": str(item_id)}],
            "sessionId": session_id,
            "userId": str(self.account.user_id),
            "shopId": str(shop_id),
        }
        payload["actParam"] = aes_cbc_encrypt(json.dumps(payload))
        return self._request(
            "POST",
            f"{BASE_APP}/xhr/front/mall/reservation/add",
            headers=self._app_headers(),
            json=payload,
        )

    def query_results(self) -> list[dict[str, Any]]:
        # app 域名在 GitHub Actions 等云机房 IP 上常被 WAF 返回 429；
        # H5 域名使用 MT-Token-Wap Cookie，可作为无感回退。
        candidates = [
            (f"{BASE_H5}/xhr/front/mall/reservation/list/pageOne/queryV2", self._game_headers()),
            (f"{BASE_APP}/xhr/front/mall/reservation/list/pageOne/queryV2", self._app_headers()),
        ]
        last_error: ApiError | None = None
        for url, headers in candidates:
            try:
                data = self._request("GET", url, headers=headers)
                self._ensure_ok(data, "查询申购结果")
                return (data.get("data") or {}).get("reservationItemVOS", []) or []
            except ApiError as exc:
                last_error = exc
                if exc.code not in (401, 403, 429, 4011):
                    raise
        if last_error is not None:
            raise last_error
        return []

    def userinfo(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/userinfo?__timestamp={int(time.time() * 1000)}&",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "获取用户信息").get("data") or {}

    # ------------------------------------------------------------------ game / rewards

    def get_energy_award(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/isolationPage/getUserEnergyAward",
            headers=self._game_headers(),
        )
        if data.get("code") not in (200, 2000):
            raise ApiError(f"领取耐力值失败: {data.get('message')}", code=data.get("code"), payload=data)
        return data

    def xmy_applying_days(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmyApplyingReward/cumulativelyApplyingDays",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "查询累计申购天数").get("data") or {}

    def receive_xmy_reward(self, days: int) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmyApplyingReward/receiveCumulativelyApplyingReward",
            headers=self._game_headers(),
            json={"cumulativelyApplyingDays": int(days)},
        )
        return self._ensure_ok(data, f"领取累计申购 {days} 天奖励").get("data") or {}

    def seven_day_progress(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmyApplyingReward/7DaysContinuouslyApplyingProgress",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "查询 7 日连续申购进度").get("data") or {}

    def receive_seven_day_reward(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmyApplyingReward/receive7DaysContinuouslyApplyingReward",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "领取 7 日连续申购奖励").get("data") or {}

    def isolation_page(self) -> dict[str, Any]:
        data = self._request(
            "GET",
            f"{BASE_H5}/game/isolationPage/getUserIsolationPageData",
            headers=self._game_headers(),
            params={"__timestamp": int(time.time())},
        )
        return self._ensure_ok(data, "获取旅行页数据").get("data") or {}

    def start_travel(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmTravel/startTravel",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "开始旅行").get("data") or {}

    def receive_travel_reward(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmTravel/receiveReward",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "领取旅行奖励").get("data") or {}

    def share_travel_reward(self) -> dict[str, Any]:
        data = self._request(
            "POST",
            f"{BASE_H5}/game/xmTravel/shareReward",
            headers=self._game_headers(),
        )
        return self._ensure_ok(data, "领取分享奖励").get("data") or {}

    def get_travel_reward(self) -> float:
        data = self._request(
            "GET",
            f"{BASE_H5}/game/xmTravel/getXmTravelReward",
            headers=self._game_headers(),
        )
        self._ensure_ok(data, "查询旅行奖励")
        value = (data.get("data") or {}).get("travelRewardXmy")
        return float(value or 0)

    def get_exchange_rate(self) -> int:
        data = self._request(
            "GET",
            f"{BASE_H5}/game/synthesize/exchangeRateInfo",
            headers=self._game_headers(),
            params={"__timestamp": int(time.time())},
        )
        self._ensure_ok(data, "查询当月可兑换小茅运")
        return int((data.get("data") or {}).get("currentPeriodCanConvertXmyNum") or 0)

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def item_name(item_id: str) -> str:
        from .constants import ITEM_NAMES

        return ITEM_NAMES.get(str(item_id), "")

    def random_sleep(self, low: float = 0.4, high: float = 1.1) -> None:
        time.sleep(random.uniform(low, high))

    @staticmethod
    def domain_of(url: str) -> str:
        return urlparse(url).netloc
