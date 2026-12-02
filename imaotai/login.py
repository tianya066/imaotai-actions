"""本地登录辅助：获取 token / userId / cookie。"""

from __future__ import annotations

import argparse
import json
import uuid

from .client import ApiError, MoutaiClient
from .constants import DEFAULT_MT_VERSION


def main() -> int:
    parser = argparse.ArgumentParser(description="i茅台账号登录，输出可粘贴到 IMAOTAI_ACCOUNTS 的 JSON")
    parser.add_argument("--mobile", required=True, help="手机号")
    parser.add_argument("--device-id", default="", help="设备 ID，缺省自动生成")
    parser.add_argument("--mt-version", default=DEFAULT_MT_VERSION, help="App 版本号")
    parser.add_argument("--code", default="", help="短信验证码（不填则交互输入）")
    parser.add_argument("--skip-vcode", action="store_true", help="跳过脚本发码，直接用 App 收到的验证码登录")
    args = parser.parse_args()

    device_id = args.device_id or str(uuid.uuid4())
    if not args.skip_vcode:
        try:
            MoutaiClient.send_vcode(args.mobile, device_id, args.mt_version)
        except (ApiError, ValueError) as exc:
            print(f"发送验证码失败: {exc}")
            return 1
        print(f"验证码已发送至 {args.mobile}，设备 ID: {device_id}")
    else:
        print(f"已跳过脚本发码，设备 ID: {device_id}")
    code = args.code or input("请输入短信验证码: ").strip()
    try:
        data = MoutaiClient.login(args.mobile, code, device_id, args.mt_version)
    except (ApiError, ValueError) as exc:
        print(f"登录失败: {exc}")
        return 1
    account = {
        "label": f"账号{args.mobile[-4:]}",
        "mobile": args.mobile,
        "user_id": str(data.get("userId", "")),
        "device_id": device_id,
        "token": data.get("token", ""),
        "cookie": data.get("cookie", ""),
        "mt_version": args.mt_version,
        "province": "",
        "city": "",
        "lat": "",
        "lng": "",
        "shop_id": "AUTO",
        "shop_mode": "SMART",
        "product_ids": [],
    }
    print("\n登录成功，账号配置如下（填入 IMAOTAI_ACCOUNTS 数组）：\n")
    print(json.dumps(account, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
