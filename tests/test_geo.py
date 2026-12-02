import math

from imaotai.geo import gcj02_to_wgs84, out_of_china, wgs84_to_gcj02


def test_wgs84_to_gcj02_chengdu_offset():
    lat, lng = wgs84_to_gcj02(30.6667, 104.0667)
    assert not math.isclose(lat, 30.6667, abs_tol=1e-6)
    assert not math.isclose(lng, 104.0667, abs_tol=1e-6)
    assert 30.6 < lat < 30.7
    assert 104.0 < lng < 104.1


def test_roundtrip_close():
    lat, lng = 30.6667, 104.0667
    gcj_lat, gcj_lng = wgs84_to_gcj02(lat, lng)
    back_lat, back_lng = gcj02_to_wgs84(gcj_lat, gcj_lng)
    assert math.isclose(back_lat, lat, abs_tol=0.0002)
    assert math.isclose(back_lng, lng, abs_tol=0.0002)


def test_outside_china_unchanged():
    assert out_of_china(35.6895, 139.6917)
    assert wgs84_to_gcj02(35.6895, 139.6917) == (35.6895, 139.6917)
