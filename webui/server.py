"""FastAPI 管理端。仅监听 127.0.0.1。

安全模型（代码审查后重写）：
- 所有接口校验来源 IP 与 Host 头（防 DNS rebinding）；
- 写接口额外要求 X-IMAOTAI-UI 头；EventSource 流无法带自定义头，仅本机可读；
- 账号列表只暴露稳定内部 id 与脱敏字段，完整资料走按需读取的详情接口；
- GitHub 同步要求显式确认目标仓库，拒绝用空账号覆盖远端 Secret。
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import asynccontextmanager, suppress
from typing import Any
from urllib.parse import urlparse

import requests
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from imaotai.client import ApiError, MoutaiClient
from imaotai.constants import DEFAULT_MT_VERSION
from imaotai.crypto import jwt_expiry
from imaotai.geo import wgs84_to_gcj02
from imaotai.paths import resource_path
from webui import autostart
from webui.jobs import JobManager
from webui.scheduler import Scheduler
from webui.store import (
    ConfigError,
    create_account,
    delete_account,
    env_defaults,
    find_account,
    list_accounts,
    load_config,
    read_env,
    update_account,
    write_env,
)
from webui.store import (
    account_id as compute_account_id,
)

STATIC_DIR = resource_path("webui", "static")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_LOCAL_CLIENTS = {"127.0.0.1", "::1", "localhost", "testclient"}
_UI_VERSION = "2.1.0"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="i茅台控制台", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

jobs = JobManager()
_pending_devices: dict[str, str] = {}
_version_cache: dict[str, Any] = {"value": "", "ts": 0.0}


def _schedule_trigger(mode: str) -> str:
    """派发定时任务；失败抛 RuntimeError，由调度器记录原因。"""
    return jobs.start_mode(mode).id


scheduler = Scheduler(_schedule_trigger, job_status=jobs.status_of)


def _host_ok(request: Request) -> bool:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].strip("[]").lower()
    return host in {"127.0.0.1", "localhost", "::1", "testserver"} or host.startswith("127.")


def _local_only(request: Request) -> None:
    client = request.client.host if request.client else ""
    if client not in _LOCAL_CLIENTS:
        raise HTTPException(status_code=403, detail="仅允许本机访问")
    if not _host_ok(request):
        raise HTTPException(status_code=403, detail="Host 校验失败")


def guard(request: Request) -> None:
    _local_only(request)
    if request.headers.get("x-imaotai-ui") != "1":
        raise HTTPException(status_code=403, detail="缺少本地调用标识")


def mask(value: str, head: int = 4, tail: int = 4) -> str:
    value = value or ""
    if len(value) <= head + tail:
        return "*" * len(value)
    return f"{value[:head]}{'*' * min(len(value) - head - tail, 12)}{value[-tail:]}"


def mask_phone(mobile: str) -> str:
    mobile = mobile or ""
    return f"{mobile[:3]}****{mobile[-4:]}" if len(mobile) >= 11 else mask(mobile, 2, 2)


def mask_url(value: str) -> str:
    """隐藏代理 URL 中的密码。"""
    if not value:
        return ""
    with suppress(ValueError):
        parsed = urlparse(value)
        if parsed.password:
            netloc = parsed.netloc.replace(f":{parsed.password}@", ":***@")
            return value.replace(parsed.netloc, netloc)
    return value


def account_view(account: dict[str, Any]) -> dict[str, Any]:
    """列表视图：不含手机号原值与精确坐标。"""
    token = str(account.get("token") or "")
    exp = jwt_expiry(token) if token else None
    days = round((exp - time.time()) / 86400, 1) if exp else None
    mobile = str(account.get("mobile") or "")
    return {
        "id": compute_account_id(account),
        "mobile_masked": mask_phone(mobile),
        "label": str(account.get("label") or "未命名账号"),
        "province": str(account.get("province") or ""),
        "city": str(account.get("city") or ""),
        "shop_mode": str(account.get("shop_mode") or "SMART"),
        "product_count": len(account.get("product_ids") or []),
        "mt_version": str(account.get("mt_version") or DEFAULT_MT_VERSION),
        "token_exp": exp,
        "token_days": days,
        "has_cookie": bool(account.get("cookie")),
        "has_mt_r": bool(account.get("mt_r")),
        "ready": bool(mobile and account.get("user_id") and account.get("device_id") and token),
    }


def account_detail(account: dict[str, Any]) -> dict[str, Any]:
    """详情视图：本机编辑表单需要坐标与商品列表，但凭证仍只返回存在性。"""
    view = account_view(account)
    view.update(
        {
            "lat": str(account.get("lat") or ""),
            "lng": str(account.get("lng") or ""),
            "shop_id": str(account.get("shop_id") or "AUTO"),
            "product_ids": account.get("product_ids") or [],
            "user_id": str(account.get("user_id") or ""),
        }
    )
    return view


def latest_version() -> str:
    now = time.time()
    if _version_cache["value"] and now - _version_cache["ts"] < 600:
        return str(_version_cache["value"])
    try:
        from imaotai.version import fetch_latest_version

        value = fetch_latest_version(timeout=6)
    except Exception:  # noqa: BLE001
        value = DEFAULT_MT_VERSION
    _version_cache.update({"value": value, "ts": now})
    return value


def settings_view() -> dict[str, Any]:
    env = read_env()
    first = (list_accounts() or [{}])[0]
    return {
        "reserve_time": env.get("IMAOTAI_RESERVE_TIME") or "09:00",
        "product_ids": env.get("IMAOTAI_PRODUCT_IDS") or "",
        "province": env.get("IMAOTAI_PROVINCE") or str(first.get("province") or ""),
        "city": env.get("IMAOTAI_CITY") or str(first.get("city") or ""),
        "lat": env.get("IMAOTAI_LAT") or str(first.get("lat") or ""),
        "lng": env.get("IMAOTAI_LNG") or str(first.get("lng") or ""),
        "shop_mode": env.get("IMAOTAI_SHOP_MODE") or "SMART",
        "enable_rewards": env.get("IMAOTAI_ENABLE_REWARDS") or "true",
        "enable_travel": env.get("IMAOTAI_ENABLE_TRAVEL") or "true",
        "proxy": mask_url(env.get("IMAOTAI_PROXY") or ""),
        "amap_key_set": bool(env.get("IMAOTAI_AMAP_KEY")),
        "notify": {
            "sckey": bool(env.get("SCKEY")),
            "pushplus": bool(env.get("PUSH_PLUS_TOKEN")),
            "telegram": bool(env.get("TELEGRAM_BOT_TOKEN") and env.get("TELEGRAM_CHAT_ID")),
            "bark": bool(env.get("BARK_URL")),
            "webhook": bool(env.get("WEBHOOK_URL")),
        },
    }


def amap_key() -> str:
    return (read_env().get("IMAOTAI_AMAP_KEY") or os.getenv("IMAOTAI_AMAP_KEY", "")).strip()


@app.exception_handler(ConfigError)
async def config_error_handler(_request: Request, exc: ConfigError) -> JSONResponse:
    return JSONResponse(status_code=500, content={"detail": str(exc)})


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/state", dependencies=[Depends(guard)])
async def state() -> dict[str, Any]:
    accounts = [account_view(item) for item in list_accounts()]
    return {
        "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "version": _UI_VERSION,
        "latest_version": latest_version(),
        "accounts": accounts,
        "settings": settings_view(),
        "jobs": jobs.recent(),
        "active": jobs.active(),
        "schedule": {
            **scheduler.state(),
            "timezone": "Asia/Shanghai",
            "running": scheduler.running,
            "autostart": autostart.is_enabled() if os.name == "nt" else False,
            "autostart_supported": os.name == "nt",
        },
    }


@app.get("/api/accounts/{account_id}", dependencies=[Depends(guard)])
async def account_detail_endpoint(account_id: str) -> dict[str, Any]:
    accounts = list_accounts()
    index = find_account(accounts, account_id)
    if index < 0:
        raise HTTPException(status_code=404, detail="账号不存在")
    return account_detail(accounts[index])


@app.get("/api/geo/reverse", dependencies=[Depends(guard)])
async def geo_reverse(lat: float, lng: float) -> dict[str, Any]:
    """WGS-84 坐标反查省/市（中文），优先高德（需 Key），失败回退 BigDataCloud / Nominatim。"""
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise HTTPException(status_code=400, detail="坐标不合法")

    key = amap_key()
    if key:
        gcj_lat, gcj_lng = wgs84_to_gcj02(lat, lng)

        def query_amap() -> dict[str, Any]:
            response = requests.get(
                "https://restapi.amap.com/v3/geocode/regeo",
                params={"key": key, "location": f"{gcj_lng:.6f},{gcj_lat:.6f}"},
                timeout=8,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("status") != "1":
                raise ValueError(data.get("info") or "amap error")
            component = (data.get("regeocode") or {}).get("addressComponent") or {}
            city = component.get("city")
            if isinstance(city, list):
                city = ""
            return {
                "province": str(component.get("province") or "").strip(),
                "city": str(city or component.get("district") or "").strip(),
                "source": "amap",
            }

        try:
            result = await run_in_threadpool(query_amap)
            if result["province"] or result["city"]:
                return result
        except (requests.RequestException, ValueError, KeyError):
            pass

    def query_bigdata() -> dict[str, Any]:
        response = requests.get(
            "https://api.bigdatacloud.net/data/reverse-geocode-client",
            params={"latitude": lat, "longitude": lng, "localityLanguage": "zh"},
            timeout=8,
        )
        response.raise_for_status()
        data = response.json()
        return {
            "province": str(data.get("principalSubdivision") or "").strip(),
            "city": str(data.get("city") or data.get("locality") or "").strip(),
            "source": "bigdatacloud",
        }

    def query_osm() -> dict[str, Any]:
        response = requests.get(
            "https://nominatim.openstreetmap.org/reverse",
            params={"format": "jsonv2", "lat": lat, "lon": lng, "accept-language": "zh-CN"},
            headers={"User-Agent": "imaotai-console/1.0"},
            timeout=8,
        )
        response.raise_for_status()
        address = (response.json() or {}).get("address") or {}
        return {
            "province": str(address.get("state") or address.get("province") or "").strip(),
            "city": str(address.get("city") or address.get("town") or address.get("county") or "").strip(),
            "source": "openstreetmap",
        }

    last_error: Exception | None = None
    for query in (query_bigdata, query_osm):
        try:
            result = await run_in_threadpool(query)
            if result["province"] or result["city"]:
                return result
        except (requests.RequestException, ValueError, KeyError) as exc:
            last_error = exc
    return {
        "province": "",
        "city": "",
        "source": "none",
        "detail": f"反查失败：{last_error}" if last_error else "未找到行政区域",
    }


@app.get("/api/geo/search", dependencies=[Depends(guard)])
async def geo_search(q: str) -> dict[str, Any]:
    """地址/地标 -> GCJ-02 坐标。优先高德（需 Key），否则 OpenStreetMap。"""
    query = (q or "").strip()
    if not query:
        raise HTTPException(status_code=400, detail="请输入地址或地标")
    key = amap_key()
    if key:
        def query_amap() -> dict[str, Any]:
            response = requests.get(
                "https://restapi.amap.com/v3/geocode/geo",
                params={"key": key, "address": query},
                timeout=8,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("status") != "1":
                raise ValueError(data.get("info") or "amap error")
            geocodes = data.get("geocodes") or []
            if not geocodes:
                raise ValueError("no result")
            first = geocodes[0]
            lng_text, lat_text = str(first.get("location") or ",").split(",", 1)
            city = first.get("city")
            if isinstance(city, list):
                city = ""
            return {
                "lat": float(lat_text),
                "lng": float(lng_text),
                "province": str(first.get("province") or "").strip(),
                "city": str(city or "").strip(),
                "label": str(first.get("formatted_address") or query),
                "source": "amap",
                "coord": "gcj02",
            }

        try:
            return await run_in_threadpool(query_amap)
        except (requests.RequestException, ValueError, KeyError):
            pass

    def query_osm() -> dict[str, Any]:
        response = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "format": "jsonv2",
                "q": query,
                "countrycodes": "cn",
                "limit": 1,
                "addressdetails": 1,
                "accept-language": "zh-CN",
            },
            headers={"User-Agent": "imaotai-console/1.0"},
            timeout=10,
        )
        response.raise_for_status()
        results = response.json() or []
        if not results:
            raise ValueError("no result")
        first = results[0]
        wgs_lat = float(first["lat"])
        wgs_lng = float(first["lon"])
        lat, lng = wgs84_to_gcj02(wgs_lat, wgs_lng)
        address = first.get("address") or {}
        province = str(address.get("state") or address.get("province") or "").strip()
        city = str(address.get("city") or address.get("town") or address.get("county") or "").strip()
        # Nominatim 的 city 有时返回区，用 BigDataCloud 补成地级市
        with suppress(Exception):
            detail = requests.get(
                "https://api.bigdatacloud.net/data/reverse-geocode-client",
                params={"latitude": wgs_lat, "longitude": wgs_lng, "localityLanguage": "zh"},
                timeout=8,
            ).json()
            if detail.get("principalSubdivision"):
                province = str(detail["principalSubdivision"]).strip()
            if detail.get("city"):
                city = str(detail["city"]).strip()
        return {
            "lat": lat,
            "lng": lng,
            "province": province,
            "city": city,
            "label": str(first.get("display_name") or query),
            "source": "openstreetmap",
            "coord": "gcj02",
        }

    try:
        return await run_in_threadpool(query_osm)
    except (requests.RequestException, ValueError, KeyError) as exc:
        raise HTTPException(status_code=404, detail=f"没有找到该地址：{exc}") from exc


@app.post("/api/accounts", dependencies=[Depends(guard)])
async def save_account(payload: dict[str, Any]) -> dict[str, Any]:
    """带 id 或已存在手机号 -> 增量更新（不注入默认值）；否则新建。"""
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="请求体应为 JSON 对象")
    incoming_id = str(payload.get("id") or "").strip()
    mobile = str(payload.get("mobile") or "").strip()
    accounts = list_accounts()
    existing_index = -1
    if incoming_id:
        existing_index = find_account(accounts, incoming_id)
    if existing_index < 0 and mobile:
        existing_index = find_account(accounts, mobile)
    if existing_index >= 0:
        changes = {k: v for k, v in payload.items() if k not in ("id",)}
        target = incoming_id or mobile  # find_account 同时支持 id 与手机号匹配
        updated = update_account(target, changes)
        return {"ok": True, "created": False, "account": account_view(updated)}
    if not mobile:
        raise HTTPException(status_code=400, detail="手机号不能为空")
    created = create_account(payload)
    return {"ok": True, "created": True, "account": account_view(created)}


@app.delete("/api/accounts/{account_id}", dependencies=[Depends(guard)])
async def remove_account(account_id: str) -> dict[str, Any]:
    if not delete_account(account_id):
        raise HTTPException(status_code=404, detail="账号不存在")
    return {"ok": True}


@app.post("/api/login/send-code", dependencies=[Depends(guard)])
async def send_code(payload: dict[str, Any]) -> dict[str, Any]:
    mobile = str(payload.get("mobile") or "").strip()
    if len(mobile) != 11 or not mobile.isdigit():
        raise HTTPException(status_code=400, detail="请输入 11 位手机号")
    device_id = str(payload.get("device_id") or "").strip() or str(uuid.uuid4())
    try:
        await run_in_threadpool(MoutaiClient.send_vcode, mobile, device_id, DEFAULT_MT_VERSION)
    except ApiError as exc:
        raise HTTPException(status_code=400, detail=f"发送验证码失败：{exc}") from exc
    _pending_devices[mobile] = device_id
    return {"ok": True, "device_id": device_id, "message": "验证码已发送，请查看短信"}


@app.post("/api/login/verify", dependencies=[Depends(guard)])
async def verify_code(payload: dict[str, Any]) -> dict[str, Any]:
    mobile = str(payload.get("mobile") or "").strip()
    code = str(payload.get("code") or "").strip()
    if not mobile or not code:
        raise HTTPException(status_code=400, detail="手机号和验证码不能为空")
    device_id = str(payload.get("device_id") or "").strip() or _pending_devices.get(mobile, "")
    if not device_id:
        device_id = str(uuid.uuid4())
    try:
        data = await run_in_threadpool(MoutaiClient.login, mobile, code, device_id, DEFAULT_MT_VERSION)
    except ApiError as exc:
        raise HTTPException(status_code=400, detail=f"登录失败：{exc}") from exc
    if not data.get("token"):
        raise HTTPException(status_code=400, detail="登录返回缺少 token")
    env = env_defaults()
    account = {
        "label": str(payload.get("label") or f"账号{mobile[-4:]}"),
        "mobile": mobile,
        "user_id": str(data.get("userId") or ""),
        "device_id": device_id,
        "token": str(data.get("token") or ""),
        "cookie": str(data.get("cookie") or ""),
        "mt_version": DEFAULT_MT_VERSION,
        "province": str(payload.get("province") or env.get("IMAOTAI_PROVINCE") or ""),
        "city": str(payload.get("city") or env.get("IMAOTAI_CITY") or ""),
        "lat": str(payload.get("lat") or env.get("IMAOTAI_LAT") or ""),
        "lng": str(payload.get("lng") or env.get("IMAOTAI_LNG") or ""),
        "shop_id": "AUTO",
        "shop_mode": str(payload.get("shop_mode") or env.get("IMAOTAI_SHOP_MODE") or "SMART"),
        "product_ids": payload.get("product_ids") or [],
    }
    saved = create_account(account)
    _pending_devices.pop(mobile, None)
    return {"ok": True, "account": account_view(saved)}


@app.post("/api/run", dependencies=[Depends(guard)])
async def run_mode(payload: dict[str, Any]) -> dict[str, Any]:
    mode = str(payload.get("mode") or "check")
    allowed = {"all", "reserve", "rewards", "travel", "special", "query", "check"}
    if mode not in allowed:
        raise HTTPException(status_code=400, detail="未知运行模式")
    try:
        job = jobs.start_mode(mode, bool(payload.get("dry_run")))
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "job_id": job.id}


@app.post("/api/schedule", dependencies=[Depends(guard)])
async def save_schedule(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("clear_last"):
        scheduler.clear_last()
    try:
        view = scheduler.update(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "schedule": {**view, "running": scheduler.running}}


@app.post("/api/autostart", dependencies=[Depends(guard)])
async def toggle_autostart(payload: dict[str, Any]) -> dict[str, Any]:
    if os.name != "nt":
        raise HTTPException(status_code=400, detail="当前系统请用 cron / systemd 配置自启")
    want = bool(payload.get("enabled"))
    ok, message = autostart.enable() if want else autostart.disable()
    if not ok:
        raise HTTPException(status_code=500, detail=message)
    return {"ok": True, "enabled": want, "detail": message}


@app.get("/api/jobs/{job_id}", dependencies=[Depends(guard)])
async def job_state(job_id: str) -> dict[str, Any]:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")
    return job.snapshot(0)


@app.get("/api/jobs/{job_id}/stream", dependencies=[Depends(_local_only)])
async def job_stream(job_id: str) -> StreamingResponse:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="任务不存在")

    async def generator():
        import asyncio

        offset = 0
        while True:
            snapshot = job.snapshot(offset)
            for line in snapshot["lines"]:
                yield f"data: {json.dumps({'line': line}, ensure_ascii=False)}\n\n"
            offset = snapshot["total"]
            if job.status != "running":
                yield (
                    "data: "
                    + json.dumps(
                        {"done": True, "status": job.status, "returncode": job.returncode},
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                break
            await asyncio.sleep(0.3)

    return StreamingResponse(generator(), media_type="text/event-stream")


@app.post("/api/settings", dependencies=[Depends(guard)])
async def save_settings(payload: dict[str, Any]) -> dict[str, Any]:
    mapping = {
        "reserve_time": "IMAOTAI_RESERVE_TIME",
        "product_ids": "IMAOTAI_PRODUCT_IDS",
        "province": "IMAOTAI_PROVINCE",
        "city": "IMAOTAI_CITY",
        "lat": "IMAOTAI_LAT",
        "lng": "IMAOTAI_LNG",
        "shop_mode": "IMAOTAI_SHOP_MODE",
        "enable_rewards": "IMAOTAI_ENABLE_REWARDS",
        "enable_travel": "IMAOTAI_ENABLE_TRAVEL",
        "proxy": "IMAOTAI_PROXY",
        "amap_key": "IMAOTAI_AMAP_KEY",
        "sckey": "SCKEY",
        "pushplus": "PUSH_PLUS_TOKEN",
        "telegram_token": "TELEGRAM_BOT_TOKEN",
        "telegram_chat": "TELEGRAM_CHAT_ID",
        "bark": "BARK_URL",
        "webhook": "WEBHOOK_URL",
    }
    values: dict[str, str] = {}
    for field, env_key in mapping.items():
        if field in payload and payload[field] is not None:
            values[env_key] = str(payload[field])
    write_env(values)
    return {"ok": True, "settings": settings_view()}


@app.post("/api/sync-github", dependencies=[Depends(guard)])
async def sync_github(payload: dict[str, Any]) -> dict[str, Any]:
    repo = str(payload.get("repo") or "").strip()
    if not _REPO_RE.match(repo):
        raise HTTPException(status_code=400, detail="仓库格式应为 owner/repo")
    if str(payload.get("confirm") or "").strip() != repo:
        raise HTTPException(status_code=400, detail="请勾选确认后再同步，目标仓库必须与输入一致")
    data = load_config()
    accounts = [item for item in data.get("accounts") or [] if isinstance(item, dict)]
    if not accounts or not any(str(item.get("token") or "") for item in accounts):
        raise HTTPException(status_code=400, detail="本地没有含 token 的可用账号，拒绝覆盖远端 Secret")
    body = json.dumps(data, ensure_ascii=False)
    first = accounts[0]
    variables = {
        "IMAOTAI_PROVINCE": str(first.get("province") or ""),
        "IMAOTAI_CITY": str(first.get("city") or ""),
        "IMAOTAI_LAT": str(first.get("lat") or ""),
        "IMAOTAI_LNG": str(first.get("lng") or ""),
    }
    try:
        job = jobs.start_github_sync(repo, body, variables)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "job_id": job.id}


@app.exception_handler(Exception)
async def fallback_error(_request: Request, exc: Exception) -> JSONResponse:
    # HTTPException 由 Starlette 内建处理，不会进入这里；此处兜底未知异常，不透传上游正文
    return JSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})
