"""数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .utils import mask


@dataclass
class Account:
    mobile: str
    user_id: str
    device_id: str
    token: str
    cookie: str = ""
    mt_version: str = ""
    province: str = ""
    city: str = ""
    lat: str = ""
    lng: str = ""
    shop_id: str = "AUTO"
    shop_mode: str = "SMART"
    product_ids: list[str] = field(default_factory=list)
    mt_r: str = ""
    mt_sn: str = ""
    extra_headers: dict[str, str] = field(default_factory=dict)
    label: str = ""

    @property
    def normalized_cookie(self) -> str:
        cookie = (self.cookie or "").strip()
        if not cookie:
            return ""
        for part in cookie.split(";"):
            part = part.strip()
            if part.startswith("MT-Token-Wap="):
                return part.split("=", 1)[1]
        return cookie

    @property
    def display_name(self) -> str:
        return self.label or mask(self.mobile)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mobile": self.mobile,
            "user_id": self.user_id,
            "device_id": self.device_id,
            "token": self.token,
            "cookie": self.cookie,
            "mt_version": self.mt_version,
            "province": self.province,
            "city": self.city,
            "lat": self.lat,
            "lng": self.lng,
            "shop_id": self.shop_id,
            "shop_mode": self.shop_mode,
            "product_ids": list(self.product_ids),
            "mt_r": self.mt_r,
            "mt_sn": self.mt_sn,
            "extra_headers": dict(self.extra_headers),
            "label": self.label,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], index: int = 0) -> Account:
        product_ids = data.get("product_ids") or data.get("products") or data.get("productId") or []
        if isinstance(product_ids, str):
            raw = product_ids.strip()
            if raw.startswith("[") and raw.endswith("]"):
                raw = raw[1:-1]
            product_ids = [
                p.strip().strip("'\"") for p in raw.replace("，", ",").split(",") if p.strip().strip("'\"")
            ]
        elif isinstance(product_ids, (int, float)):
            product_ids = [str(product_ids)]
        elif not isinstance(product_ids, (list, tuple)):
            product_ids = []
        extra_headers = data.get("extra_headers")
        if not isinstance(extra_headers, dict):
            extra_headers = {}
        return cls(
            mobile=str(data.get("mobile") or data.get("phone") or "").strip(),
            user_id=str(data.get("user_id") or data.get("userId") or "").strip(),
            device_id=str(data.get("device_id") or data.get("deviceId") or "").strip(),
            token=str(data.get("token") or "").strip(),
            cookie=str(data.get("cookie") or "").strip(),
            mt_version=str(data.get("mt_version") or data.get("mtVersion") or "").strip(),
            province=str(data.get("province") or "").strip(),
            city=str(data.get("city") or "").strip(),
            lat=str(data.get("lat") or "").strip(),
            lng=str(data.get("lng") or "").strip(),
            shop_id=str(data.get("shop_id") or data.get("shopId") or "AUTO").strip() or "AUTO",
            shop_mode=str(data.get("shop_mode") or data.get("shopMode") or "SMART").strip().upper() or "SMART",
            product_ids=[str(p) for p in product_ids],
            mt_r=str(data.get("mt_r") or "").strip(),
            mt_sn=str(data.get("mt_sn") or "").strip(),
            extra_headers={str(k): str(v) for k, v in extra_headers.items()},
            label=str(data.get("label") or data.get("name") or "").strip() or f"账号{index + 1}",
        )


@dataclass
class ReservationOutcome:
    item_id: str
    item_name: str
    shop_id: str
    success: bool
    code: Any = None
    message: str = ""
    retried: bool = False
