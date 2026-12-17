import pytest

from eve_mcp.core.fees import ACCOUNTING, ADVANCED_BROKER_RELATIONS, BROKER_RELATIONS, compute_fees


def test_fees_max_skills_no_standings():
    f = compute_fees({ACCOUNTING: 5, BROKER_RELATIONS: 5}, 0.0, 0.0)
    assert f.sales_tax == pytest.approx(0.03375)
    assert f.broker_fee == pytest.approx(0.015)


def test_fees_with_standings():
    f = compute_fees({ACCOUNTING: 5, BROKER_RELATIONS: 5}, 5.0, 2.0)
    assert f.broker_fee == pytest.approx(0.0131)


def test_fees_no_skills():
    f = compute_fees({}, 0.0, 0.0)
    assert f.sales_tax == pytest.approx(0.075) and f.broker_fee == pytest.approx(0.03)


def test_fees_never_negative():
    assert compute_fees({BROKER_RELATIONS: 5}, 10.0, 10.0).broker_fee >= 0


def test_abr_note():
    assert "Advanced Broker Relations 4" in compute_fees({ADVANCED_BROKER_RELATIONS: 4}, 0, 0).relist_note
