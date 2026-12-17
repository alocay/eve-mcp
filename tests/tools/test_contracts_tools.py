import httpx

from .conftest import call, names_route

CH = "/characters/2112000001"
JITA44 = 60003760
AMAMAKE = 1035466617946


def c(cid, type_, status="outstanding", **kw):
    base = {"contract_id": cid, "issuer_id": 2112000001, "issuer_corporation_id": 98000001, "assignee_id": 0,
            "acceptor_id": 0, "start_location_id": JITA44, "end_location_id": JITA44, "type": type_, "status": status,
            "title": f"c{cid}", "for_corporation": False, "availability": "public",
            "date_issued": "2026-12-10T00:00:00Z", "date_expired": "2026-12-24T00:00:00Z", "days_to_complete": 0,
            "price": 0.0, "reward": 0.0, "collateral": 0.0, "volume": 1.0}
    base.update(kw)
    return base


CONTRACTS = [c(i, "item_exchange", price=1_000_000.0 + i) for i in range(1, 13)] + [
    c(50, "courier", reward=5_000_000.0, collateral=100_000_000.0, end_location_id=AMAMAKE, days_to_complete=3,
      acceptor_id=90000001, status="in_progress", volume=12000.0),
    c(60, "item_exchange", status="finished", price=5.0),
]
NAMES = {2112000001: ("Dexter Roark", "character"), 98000001: ("Some Corp", "corporation"),
         JITA44: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
         90000001: ("Hauler Joe", "character"), 34: ("Tritanium", "inventory_type")}


def mock(esi_mock):
    esi_mock.get(f"{CH}/contracts/").mock(return_value=httpx.Response(200, json=CONTRACTS))
    items = esi_mock.get(url__regex=rf"{CH}/contracts/\d+/items/").mock(
        return_value=httpx.Response(200, json=[{"record_id": 1, "type_id": 34, "quantity": 1000, "is_included": True, "is_singleton": False}])
    )
    esi_mock.get(f"/universe/structures/{AMAMAKE}/").mock(return_value=httpx.Response(200, json={"name": "Amamake - Market Hub"}))
    names_route(esi_mock, NAMES)
    return items


async def test_contracts_resolve_parties(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_contracts", status="all")
    assert "Dexter Roark (2112000001)" in out
    assert "Hauler Joe (90000001)" in out


async def test_item_exchange_items_capped_at_10(app, esi_mock):
    items = mock(esi_mock)
    out = await call(app, "get_contracts")
    assert items.call_count == 10
    assert "1,000 × Tritanium (34)" in out
    assert "c60" not in out  # finished hidden for outstanding


async def test_courier_shows_collateral_and_route(app, esi_mock):
    mock(esi_mock)
    out = await call(app, "get_contracts", status="in_progress")
    assert "courier" in out
    assert "reward 5,000,000.00 ISK" in out and "collateral 100,000,000.00 ISK" in out
    assert f"→ Amamake - Market Hub ({AMAMAKE})" in out
    assert "12,000 m³" in out
