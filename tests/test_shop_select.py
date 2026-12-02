from imaotai.client import MoutaiClient
from imaotai.models import Account


def make_client() -> MoutaiClient:
    return MoutaiClient(Account(mobile="13800000000", user_id="1", device_id="d", token="t"))


def test_pick_shop_modes(monkeypatch):
    client = make_client()
    monkeypatch.setattr(
        client,
        "get_product_shops",
        lambda *args, **kwargs: [
            {"shopId": "a", "inventory": 0},
            {"shopId": "b", "inventory": 5},
        ],
    )
    monkeypatch.setattr(
        client,
        "get_city_shops",
        lambda *args, **kwargs: {
            "a": {"shopId": "a", "lat": "26.0", "lng": "106.0"},
            "b": {"shopId": "b", "lat": "26.5", "lng": "106.5"},
        },
    )

    assert client.pick_shop("1001", 1, province="贵州省", city="贵阳市", lat="26.0", lng="106.0", shop_mode="SMART") == "b"
    assert client.pick_shop("1001", 1, province="贵州省", city="贵阳市", lat="26.0", lng="106.0", shop_mode="NEAREST") == "a"
    assert client.pick_shop("1001", 1, province="贵州省", city="贵阳市", shop_mode="INVENTORY") == "b"
    assert client.pick_shop("1001", 1, province="贵州省", city="贵阳市", lat="26.0", lng="106.0", exclude={"b"}) == "a"
