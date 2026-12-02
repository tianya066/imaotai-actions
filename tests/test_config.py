
from imaotai.config import _parse_ken_env


def test_parse_ken_env_basic():
    raw = (
        "13800000000$10000001$device-1$1.9.20$['10941','10056']$"
        "AUTO^SMART^贵州省^贵阳市$26.598$106.707$token-value$cookie-value"
    )
    accounts = _parse_ken_env(raw)
    assert len(accounts) == 1
    account = accounts[0]
    assert account.mobile == "13800000000"
    assert account.product_ids == ["10941", "10056"]
    assert account.shop_id == "AUTO"
    assert account.shop_mode == "SMART"
    assert account.province == "贵州省"
    assert account.city == "贵阳市"
    assert account.token == "token-value"


def test_parse_ken_env_multiple_accounts():
    single = (
        "13800000000$1$d1$1.9.20$['10941']$123^NEAREST^贵州省^贵阳市$26.5$106.7$t1$c1"
    )
    accounts = _parse_ken_env(single + "&" + single.replace("13800000000", "13900000000"))
    assert [a.mobile for a in accounts] == ["13800000000", "13900000000"]

