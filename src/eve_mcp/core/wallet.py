"""Wallet balance, journal and transactions."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

SCOPE = "esi-wallet.read_character_wallet.v1"


@dataclass
class JournalEntry:
    date: datetime
    ref_type: str
    amount: float
    balance: float | None
    description: str
    first_party: Named | None
    second_party: Named | None
    reason: str = ""


@dataclass
class JournalReport:
    entries: list[JournalEntry]
    by_ref_type: dict[str, tuple[int, float, float]]  # count, in, out


@dataclass
class TypeTotals:
    bought_qty: int = 0
    bought_isk: float = 0.0
    sold_qty: int = 0
    sold_isk: float = 0.0


@dataclass
class TxRow:
    date: datetime
    type: Named
    quantity: int
    unit_price: float
    is_buy: bool
    client: Named
    location: Named


@dataclass
class TxReport:
    rows: list[TxRow]
    per_type: dict[Named, TypeTotals] = field(default_factory=dict)


def _cutoff(svc: Services, days: int) -> datetime:
    return svc.now() - timedelta(days=days)


async def balance(svc: Services, ch: Character) -> float:
    return float(await svc.esi.get(f"/characters/{ch.id}/wallet/", character_id=ch.id))


async def journal(svc: Services, ch: Character, days: int) -> JournalReport:
    raw = await svc.esi.get_paged(f"/characters/{ch.id}/wallet/journal/", character_id=ch.id)
    cutoff = _cutoff(svc, days)
    raw = [r for r in raw if parse_dt(r["date"]) >= cutoff]
    ids = {r.get(k) for r in raw for k in ("first_party_id", "second_party_id") if r.get(k)}
    named = await svc.names.names(ids, ch)
    entries = []
    agg: dict[str, list] = defaultdict(lambda: [0, 0.0, 0.0])
    for r in sorted(raw, key=lambda r: r["date"], reverse=True):
        amt = float(r.get("amount", 0.0))
        entries.append(
            JournalEntry(
                parse_dt(r["date"]),
                r.get("ref_type", ""),
                amt,
                r.get("balance"),
                r.get("description", ""),
                named.get(r.get("first_party_id")),
                named.get(r.get("second_party_id")),
                r.get("reason", ""),
            )
        )
        a = agg[r.get("ref_type", "")]
        a[0] += 1
        if amt >= 0:
            a[1] += amt
        else:
            a[2] += amt
    return JournalReport(entries, {k: tuple(v) for k, v in agg.items()})


async def transactions(svc: Services, ch: Character, days: int) -> TxReport:
    raw = await svc.esi.get(f"/characters/{ch.id}/wallet/transactions/", character_id=ch.id)
    cutoff = _cutoff(svc, days)
    raw = [r for r in raw if parse_dt(r["date"]) >= cutoff]
    ids = {r["type_id"] for r in raw} | {r["client_id"] for r in raw} | {r["location_id"] for r in raw}
    named = await svc.names.names(ids, ch)
    report = TxReport([])
    for r in sorted(raw, key=lambda r: r["date"], reverse=True):
        row = TxRow(
            parse_dt(r["date"]),
            named[r["type_id"]],
            int(r["quantity"]),
            float(r["unit_price"]),
            bool(r["is_buy"]),
            named[r["client_id"]],
            named[r["location_id"]],
        )
        report.rows.append(row)
        t = report.per_type.setdefault(row.type, TypeTotals())
        if row.is_buy:
            t.bought_qty += row.quantity
            t.bought_isk += row.quantity * row.unit_price
        else:
            t.sold_qty += row.quantity
            t.sold_isk += row.quantity * row.unit_price
    return report
