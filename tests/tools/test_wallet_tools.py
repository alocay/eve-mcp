import httpx

from .conftest import call, names_route

CH = "/characters/2112000001"

JOURNAL = [
    {"id": 1, "date": "2026-12-16T10:00:00Z", "ref_type": "market_transaction", "amount": 5_000_000.0,
     "balance": 10_000_000.0, "description": "sale", "first_party_id": 1000125, "second_party_id": 2112000001},
    {"id": 2, "date": "2026-12-15T10:00:00Z", "ref_type": "brokers_fee", "amount": -150_000.0,
     "balance": 5_000_000.0, "description": "fee", "first_party_id": 2112000001, "second_party_id": 1000132},
    {"id": 3, "date": "2026-12-14T10:00:00Z", "ref_type": "market_transaction", "amount": -1_000_000.0,
     "balance": 5_150_000.0, "description": "buy", "first_party_id": 2112000001, "second_party_id": 98000001},
    {"id": 4, "date": "2026-10-01T10:00:00Z", "ref_type": "bounty_prizes", "amount": 9.0,
     "balance": 1.0, "description": "old", "first_party_id": 1000125, "second_party_id": 2112000001},
]

NAMES = {
    1000125: ("CONCORD", "corporation"),
    1000132: ("Secure Commerce Commission", "corporation"),
    2112000001: ("Dexter Roark", "character"),
    98000001: ("Some Corp", "corporation"),
    34: ("Tritanium", "inventory_type"),
    35: ("Pyerite", "inventory_type"),
    60003760: ("Jita IV - Moon 4 - Caldari Navy Assembly Plant", "station"),
    90000001: ("Buyer Guy", "character"),
}


async def test_wallet_balance_text(app, esi_mock):
    esi_mock.get(f"{CH}/wallet/").mock(return_value=httpx.Response(200, json=1234.5))
    out = await call(app, "get_wallet_balance")
    assert "Dexter Roark wallet: 1,234.50 ISK" in out


async def test_journal_groups_by_ref_type_and_resolves_parties(app, esi_mock):
    esi_mock.get(f"{CH}/wallet/journal/").mock(return_value=httpx.Response(200, json=JOURNAL))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_wallet_journal", days=30)
    assert "| market_transaction | 2 | 5,000,000.00 ISK | -1,000,000.00 ISK | 4,000,000.00 ISK |" in out
    assert "CONCORD (1000125)" in out
    assert "Some Corp (98000001)" in out


async def test_journal_days_filter(app, esi_mock):
    esi_mock.get(f"{CH}/wallet/journal/").mock(return_value=httpx.Response(200, json=JOURNAL))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_wallet_journal", days=30)
    assert "bounty_prizes" not in out
    assert "3 entries" in out


async def test_transactions_per_type_totals(app, esi_mock):
    tx = [
        {"transaction_id": 1, "date": "2026-12-16T10:00:00Z", "type_id": 34, "quantity": 1000, "unit_price": 5.0,
         "client_id": 90000001, "location_id": 60003760, "is_buy": False, "is_personal": True, "journal_ref_id": 1},
        {"transaction_id": 2, "date": "2026-12-15T10:00:00Z", "type_id": 34, "quantity": 500, "unit_price": 4.0,
         "client_id": 90000001, "location_id": 60003760, "is_buy": True, "is_personal": True, "journal_ref_id": 2},
        {"transaction_id": 3, "date": "2026-12-15T09:00:00Z", "type_id": 35, "quantity": 10, "unit_price": 10.0,
         "client_id": 90000001, "location_id": 60003760, "is_buy": True, "is_personal": True, "journal_ref_id": 3},
    ]
    esi_mock.get(f"{CH}/wallet/transactions/").mock(return_value=httpx.Response(200, json=tx))
    names_route(esi_mock, NAMES)
    out = await call(app, "get_transactions", days=30)
    assert "| Tritanium (34) | 500 | 2,000.00 ISK | 1,000 | 5,000.00 ISK | 3,000.00 ISK |" in out
    assert "Buyer Guy (90000001)" in out
    assert "Jita IV - Moon 4 - Caldari Navy Assembly Plant (60003760)" in out
    assert "Sold 5,000.00 ISK, bought 2,100.00 ISK" in out
