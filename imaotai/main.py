"""命令行入口与业务流程编排。"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import requests

from .client import ApiError, MoutaiClient
from .config import Settings, load_settings
from .constants import ITEM_NAMES, SPECIAL_SESSION_TYPES
from .crypto import jwt_expiry
from .models import Account, ReservationOutcome
from .notify import Notifier
from .utils import now_cn
from .version import resolve_mt_version

LOGGER = logging.getLogger("imaotai")


@dataclass
class AccountReport:
    account: Account
    outcomes: list[ReservationOutcome] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    reward_text: str = ""

    def add_note(self, text: str) -> None:
        self.notes.append(text)

    def add_error(self, text: str) -> None:
        self.errors.append(text)


def setup_logging(verbose: bool = False) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        stream=sys.stdout,
    )
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def item_label(item_id: str) -> str:
    return ITEM_NAMES.get(str(item_id), f"商品{item_id}")


def check_token(account: Account) -> bool:
    exp = jwt_expiry(account.token)
    if exp is None:
        return True
    return exp > int(time.time()) + 60


def wait_for_reserve_window(settings: Settings) -> bool:
    """等待到预约开始时间；返回是否仍处于可预约窗口。"""
    hour, minute = (int(part) for part in settings.reserve_time.split(":"))
    now = now_cn()
    start = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    end = start + timedelta(minutes=max(settings.reserve_window_minutes, 1))
    if now < start:
        wait_seconds = (start - now).total_seconds()
        if wait_seconds > 20 * 60:
            LOGGER.warning("距离预约开始还有 %.1f 分钟，超过单次等待上限，直接退出本次运行", wait_seconds / 60)
            return False
        LOGGER.info("等待预约开始：%s（约 %.0f 秒）", settings.reserve_time, wait_seconds)
        while now_cn() < start:
            time.sleep(min(10, max(0.5, (start - now_cn()).total_seconds())))
        return True
    if now > end:
        LOGGER.warning("当前 %s 已超过预约窗口（%s-%s），跳过预约", now.strftime("%H:%M"), settings.reserve_time, end.strftime("%H:%M"))
        return False
    return True


def get_session_with_retry(client: MoutaiClient, attempts: int = 12, delay: float = 4.0) -> tuple[int, dict[str, Any]]:
    """预约开始时场次可能尚未刷新，轮询等待 sessionId 就绪。"""
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            session_id, payload = client.get_session()
            item_list = payload.get("itemList") or []
            if session_id and item_list:
                return session_id, payload
            LOGGER.info("场次尚未就绪（sessionId=%s, items=%d），第 %d/%d 次重试", session_id, len(item_list), attempt + 1, attempts)
        except (ApiError, requests.RequestException) as exc:
            last_error = exc
            LOGGER.warning("获取场次失败（第 %d/%d 次）: %s", attempt + 1, attempts, exc)
        if attempt < attempts - 1:
            time.sleep(delay)
    if last_error:
        raise last_error
    return 0, {}


def reserve_item(
    client: MoutaiClient,
    settings: Settings,
    item_id: str,
    session_id: int,
    account: Account,
) -> ReservationOutcome:
    shop_id = account.shop_id
    exclude: set[str] = set()
    retried = False
    last_message = ""
    last_code: Any = None

    for attempt in range(settings.retry_times + 1):
        try:
            if shop_id.upper() == "AUTO":
                shop_id = client.pick_shop(
                    item_id,
                    session_id,
                    shop_mode=account.shop_mode,
                    province=account.province,
                    city=account.city,
                    lat=account.lat,
                    lng=account.lng,
                    exclude=exclude,
                )
            LOGGER.info("[%s] 申购 %s，门店 %s", account.display_name, item_label(item_id), shop_id)
            if settings.dry_run:
                LOGGER.info("[DRY-RUN] 跳过实际请求")
                return ReservationOutcome(item_id, item_label(item_id), shop_id, True, 2000, "DRY-RUN", retried)
            data = client.reserve(item_id, shop_id, session_id)
            code = data.get("code")
            payload = data.get("data") or {}
            message = payload.get("successDesc") or payload.get("updateDesc") or data.get("message") or ""
            last_code, last_message = code, message
            if code in (2000, 200):
                return ReservationOutcome(item_id, item_label(item_id), shop_id, True, code, message, retried)
            if code == 4820:
                return ReservationOutcome(
                    item_id,
                    item_label(item_id),
                    shop_id,
                    False,
                    code,
                    message or f"App 版本受限，请升级至最新版本（当前 {client.mt_version}）",
                    retried,
                )
            if "请选择另外的门店申购" in str(message) and account.shop_id.upper() == "AUTO" and attempt < settings.retry_times:
                LOGGER.warning("[%s] 门店 %s 不可申购，尝试切换门店", account.display_name, shop_id)
                exclude.add(shop_id)
                shop_id = "AUTO"
                retried = True
                time.sleep(settings.retry_interval)
                continue
            return ReservationOutcome(item_id, item_label(item_id), shop_id, False, code, str(message), retried)
        except requests.Timeout as exc:
            # 写请求超时 = 结果未知。自动重发可能造成重复提交，交由服务端幂等/人工查询兜底。
            LOGGER.warning("[%s] 申购 %s 超时，结果未确认: %s", account.display_name, item_id, exc)
            return ReservationOutcome(
                item_id, item_label(item_id), shop_id, False, None,
                "请求超时，提交结果未确认，请于 18:00 后查询申购记录", retried,
            )
        except requests.ConnectionError as exc:
            last_message = str(exc)
            LOGGER.warning("[%s] 申购 %s 连接失败（第 %d 次）: %s", account.display_name, item_id, attempt + 1, exc)
            if attempt < settings.retry_times:
                time.sleep(settings.retry_interval * (attempt + 1))
                continue
            return ReservationOutcome(item_id, item_label(item_id), shop_id, False, None, last_message, retried)
        except ApiError as exc:
            last_message = str(exc)
            retryable = exc.code in (429, 500, 502, 503, 504)
            LOGGER.warning("[%s] 申购 %s 失败（第 %d 次）: %s", account.display_name, item_id, attempt + 1, exc)
            if retryable and attempt < settings.retry_times:
                time.sleep(settings.retry_interval * (attempt + 1))
                continue
            return ReservationOutcome(item_id, item_label(item_id), shop_id, False, exc.code, last_message, retried)
        except requests.RequestException as exc:
            last_message = str(exc)
            LOGGER.warning("[%s] 申购 %s 网络异常，结果未确认: %s", account.display_name, item_id, exc)
            return ReservationOutcome(
                item_id, item_label(item_id), shop_id, False, None,
                f"网络异常，提交结果未确认：{last_message}", retried,
            )
        except Exception as exc:
            last_message = str(exc)
            LOGGER.exception("[%s] 申购 %s 异常", account.display_name, item_id)
            break
    return ReservationOutcome(item_id, item_label(item_id), shop_id, False, last_code, last_message, retried)


def reserve_account(client: MoutaiClient, settings: Settings) -> AccountReport:
    account = client.account
    report = AccountReport(account)
    try:
        session_id, session_data = get_session_with_retry(client)
    except (ApiError, requests.RequestException) as exc:
        report.add_error(f"获取场次失败: {exc}")
        return report
    if not session_id:
        report.add_error("今日场次未开放（sessionId=0）")
        return report

    available_items = {
        str(item.get("itemId") or item.get("itemCode")): item
        for item in session_data.get("itemList", []) or []
        if item.get("itemId") or item.get("itemCode")
    }
    product_ids = account.product_ids or list(available_items)
    LOGGER.info("[%s] 今日场次 %s，商品 %s", account.display_name, session_id, product_ids)
    for item_id in product_ids:
        outcome = reserve_item(client, settings, str(item_id), session_id, account)
        report.outcomes.append(outcome)
        client.random_sleep(*settings.request_interval)
    return report


def run_rewards(client: MoutaiClient, report: AccountReport, dry_run: bool = False) -> None:
    account = client.account
    if dry_run:
        report.add_note("[试跑] 跳过奖励领取等写操作")
        return
    texts: list[str] = []
    try:
        energy = client.get_energy_award()
        rules = (energy.get("data") or {}).get("awardRule") or []
        gained = sum(int(rule.get("count") or 0) for rule in rules)
        if gained:
            texts.append(f"耐力值 +{gained}")
    except (ApiError, requests.RequestException) as exc:
        LOGGER.warning("[%s] 领取耐力值失败: %s", account.display_name, exc)

    try:
        progress = client.xmy_applying_days()
        previous = int(progress.get("previousDays") or 0)
        received = progress.get("rewardReceived") or {}
        for day in (7, 14, 21, 28):
            if previous + 1 < day:
                continue
            if received.get(str(day)) is True:
                continue
            try:
                data = client.receive_xmy_reward(day)
                count = (data or {}).get("count") or (data or {}).get("xmy")
                texts.append(f"累计申购 {day} 天奖励" + (f" +{count} 小茅运" if count else "已领取"))
            except (ApiError, requests.RequestException) as exc:
                LOGGER.warning("[%s] 领取累计 %s 天奖励失败: %s", account.display_name, day, exc)
    except (ApiError, requests.RequestException) as exc:
        LOGGER.warning("[%s] 查询累计申购天数失败: %s", account.display_name, exc)

    try:
        week = client.seven_day_progress()
        if int(week.get("previousProgress") or 0) + 1 >= 7:
            client.receive_seven_day_reward()
            texts.append("7 日连续申购奖励已领取")
    except (ApiError, requests.RequestException) as exc:
        LOGGER.warning("[%s] 7 日连续奖励处理失败: %s", account.display_name, exc)

    report.reward_text = "；".join(texts)


def run_travel(client: MoutaiClient, report: AccountReport, dry_run: bool = False) -> None:
    account = client.account
    if dry_run:
        return
    now = now_cn()
    if not (9 <= now.hour < 20):
        return
    try:
        page = client.isolation_page()
        travel = page.get("xmTravel") or {}
        energy_info = page.get("energyReward") or {}
        if int(energy_info.get("value") or 0) > 0:
            try:
                client.get_energy_award()
            except (ApiError, requests.RequestException):
                pass
        if client.get_exchange_rate() <= 0:
            return
        status = int(travel.get("status") or 0)
        if status == 2:
            return
        if status == 3:
            reward = client.get_travel_reward()
            client.receive_travel_reward()
            try:
                client.share_travel_reward()
            except (ApiError, requests.RequestException):
                pass
            if reward > 0:
                report.add_note(f"旅行奖励 +{reward:g} 小茅运")
        if int(travel.get("remainChance") or 0) < 1:
            return
        if int(page.get("energy") or 0) < 100:
            return
        client.start_travel()
        report.add_note("已开始新一次旅行")
    except (ApiError, requests.RequestException) as exc:
        LOGGER.warning("[%s] 旅行任务失败: %s", account.display_name, exc)


def run_special(client: MoutaiClient, settings: Settings, kind: str) -> AccountReport:
    account = client.account
    report = AccountReport(account)
    try:
        session = client.get_special_session(kind)
    except (ApiError, requests.RequestException) as exc:
        report.add_error(f"{SPECIAL_SESSION_TYPES.get(kind, kind)}场次不可用: {exc}")
        return report
    session_id = session.get("sessionId") or 0
    items = session.get("itemList") or []
    if not session_id or not items:
        report.add_note(f"{SPECIAL_SESSION_TYPES.get(kind, kind)}暂无场次")
        return report
    wanted = set(account.product_ids)
    for item in items:
        item_id = str(item.get("itemCode") or item.get("itemId") or "")
        if not item_id:
            continue
        if kind != "zodiac" and wanted and item_id not in wanted:
            continue
        outcome = reserve_item(client, settings, item_id, int(session_id), account)
        report.outcomes.append(outcome)
        client.random_sleep(*settings.request_interval)
    return report


def query_account(client: MoutaiClient, report: AccountReport) -> None:
    try:
        results = client.query_results()
    except (ApiError, requests.RequestException) as exc:
        report.add_error(f"查询申购结果失败: {exc}")
        return
    status_map = {0: "静候", 1: "未中签", 2: "中签"}
    if not results:
        report.add_note("暂无申购记录")
        return
    for item in results:
        raw_status = item.get("status")
        try:
            status = status_map.get(int(raw_status), str(raw_status))
        except (TypeError, ValueError):
            status = str(raw_status)
        report.add_note(
            f"{item.get('reservationTime', '')} {item.get('itemName', '')} -> {status}"
        )


def build_summary(reports: list[AccountReport], title_prefix: str = "i茅台执行报告") -> tuple[str, str]:
    now = now_cn()
    title = f"{title_prefix} {now:%m-%d %H:%M}"
    lines = [f"## {title}", ""]
    for report in reports:
        lines.append(f"### {report.account.display_name}")
        if report.outcomes:
            for outcome in report.outcomes:
                icon = "✅" if outcome.success else "❌"
                suffix = "（换店重试）" if outcome.retried else ""
                lines.append(
                    f"- {icon} {outcome.item_name}｜门店 {outcome.shop_id}｜"
                    f"{outcome.message or ('成功' if outcome.success else '失败')}{suffix}"
                )
        if report.reward_text:
            lines.append(f"- 🎁 {report.reward_text}")
        for note in report.notes:
            lines.append(f"- ℹ️ {note}")
        for error in report.errors:
            lines.append(f"- ⚠️ {error}")
        lines.append("")
    return title, "\n".join(lines).strip()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="i茅台自动预约")
    parser.add_argument(
        "--mode",
        choices=["all", "reserve", "rewards", "travel", "special", "query", "check"],
        default="all",
    )
    parser.add_argument("--special", choices=list(SPECIAL_SESSION_TYPES), help="special 模式下指定场次类型")
    parser.add_argument("--dry-run", action="store_true", help="只走流程不发预约请求")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    setup_logging(args.verbose)

    settings = load_settings()
    if args.dry_run:
        settings.dry_run = True
    if not settings.accounts:
        LOGGER.error("没有可用账号，请配置 IMAOTAI_ACCOUNTS / KEN_IMAOTAI_ENV / config.json")
        return 2

    mt_version = resolve_mt_version(settings.mt_version)
    LOGGER.info("本次使用 App 版本: %s，账号数: %d", mt_version, len(settings.accounts))

    reports: list[AccountReport] = []
    notifier = Notifier.from_env()

    if args.mode in {"all", "reserve"}:
        in_window = wait_for_reserve_window(settings)
        if not in_window and args.mode == "reserve":
            LOGGER.warning("当前不在预约窗口，退出")
            return 0
        for account in settings.accounts:
            if not check_token(account):
                report = AccountReport(account)
                report.add_error("Token 已过期，请重新登录获取")
                reports.append(report)
                continue
            account.mt_version = account.mt_version or mt_version
            client = MoutaiClient(account, timeout=settings.timeout)
            if in_window:
                report = reserve_account(client, settings)
            else:
                report = AccountReport(account)
                report.add_note("当前不在预约窗口（9:00-12:00），仅执行奖励任务")
            reports.append(report)
            if settings.enable_rewards:
                run_rewards(client, report, dry_run=settings.dry_run)
            if settings.enable_travel:
                run_travel(client, report, dry_run=settings.dry_run)

    elif args.mode == "rewards":
        for account in settings.accounts:
            account.mt_version = account.mt_version or mt_version
            client = MoutaiClient(account, timeout=settings.timeout)
            report = AccountReport(account)
            run_rewards(client, report, dry_run=settings.dry_run)
            reports.append(report)

    elif args.mode == "travel":
        for account in settings.accounts:
            account.mt_version = account.mt_version or mt_version
            client = MoutaiClient(account, timeout=settings.timeout)
            report = AccountReport(account)
            run_travel(client, report, dry_run=settings.dry_run)
            reports.append(report)

    elif args.mode == "special":
        kinds = [args.special] if args.special else settings.special_sessions
        for kind in kinds:
            for account in settings.accounts:
                account.mt_version = account.mt_version or mt_version
                client = MoutaiClient(account, timeout=settings.timeout)
                reports.append(run_special(client, settings, kind))

    elif args.mode == "query":
        for account in settings.accounts:
            account.mt_version = account.mt_version or mt_version
            client = MoutaiClient(account, timeout=settings.timeout)
            report = AccountReport(account)
            query_account(client, report)
            reports.append(report)

    elif args.mode == "check":
        for account in settings.accounts:
            account.mt_version = account.mt_version or mt_version
            client = MoutaiClient(account, timeout=settings.timeout)
            report = AccountReport(account)
            if not check_token(account):
                report.add_error("Token 已过期")
                reports.append(report)
                continue
            try:
                info = client.userinfo()
                report.add_note(f"账号正常，用户标识 {info.get('userId') or account.user_id}")
            except (ApiError, requests.RequestException) as exc:
                report.add_error(f"账号检查失败: {exc}")
            reports.append(report)

    title, summary = build_summary(reports)
    print("\n" + summary)
    if settings.dry_run:
        LOGGER.info("[试跑] 跳过推送通知")
    else:
        notifier.send(title, summary)
    # 失败语义对所有模式一致：任何账号级错误都返回非零，供计划任务/Actions 感知
    failed = any(report.errors or any(not outcome.success for outcome in report.outcomes) for report in reports)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
