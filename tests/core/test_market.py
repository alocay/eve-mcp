import pytest

from eve_mcp.core.market import BookOrder, depth


def o(price, vol, buy=False):
    return BookOrder(order_id=1, price=price, volume_remain=vol, is_buy=buy, location_id=1, min_volume=1, range="region", issued=None)


def test_depth_partial_fill():
    r = depth([o(10, 5), o(20, 10)], 12)
    assert r.filled == 12
    assert r.total_isk == 190
    assert r.avg_price == pytest.approx(190 / 12)
    assert r.worst_price == 20
    assert r.complete is True


def test_depth_insufficient():
    r = depth([o(10, 5)], 12)
    assert r.filled == 5 and r.complete is False and r.total_isk == 50


def test_depth_empty():
    r = depth([], 3)
    assert r.filled == 0 and r.avg_price is None and r.complete is False
