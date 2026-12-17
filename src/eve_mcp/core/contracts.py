"""Character contracts (item exchange, courier, auction, loan)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.esi.errors import EsiForbidden, EsiNotFound
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

SCOPE = "esi-contracts.read_character_contracts.v1"
MAX_ITEM_FETCH = 10
STATUS_GROUPS = {
    "outstanding": {"outstanding"},
    "in_progress": {"in_progress"},
    "finished": {"finished", "finished_issuer", "finished_contractor"},
}


@dataclass
class Contract:
    contract_id: int
    type: str
    status: str
    title: str
    issuer: Named
    assignee: Named | None
    acceptor: Named | None
    start: Named | None
    end: Named | None
    issued: datetime
    expires: datetime
    price: float
    reward: float
    collateral: float
    buyout: float | None
    volume: float
    days_to_complete: int
    items: list[tuple[Named, int, bool]] = field(default_factory=list)  # type, qty, included (False = asked for)
    items_unavailable: bool = False


async def contracts(svc: Services, ch: Character, status: str = "outstanding", type: str | None = None) -> list[Contract]:
    if status not in ("all", *STATUS_GROUPS):
        raise ValueError('status must be "outstanding", "in_progress", "finished" or "all"')
    raw = await svc.esi.get_paged(f"/characters/{ch.id}/contracts/", character_id=ch.id)
    if status != "all":
        raw = [r for r in raw if r.get("status") in STATUS_GROUPS[status]]
    if type:
        raw = [r for r in raw if r.get("type") == type]
    raw.sort(key=lambda r: r.get("date_issued", ""), reverse=True)
    items: dict[int, list[dict]] = {}
    unavailable: set[int] = set()
    for r in [r for r in raw if r.get("type") == "item_exchange"][:MAX_ITEM_FETCH]:
        try:
            items[r["contract_id"]] = await svc.esi.get(
                f"/characters/{ch.id}/contracts/{r['contract_id']}/items/", character_id=ch.id
            )
        except (EsiNotFound, EsiForbidden):
            unavailable.add(r["contract_id"])
    ids: set[int] = set()
    for r in raw:
        ids |= {r.get(k) for k in ("issuer_id", "assignee_id", "acceptor_id", "start_location_id", "end_location_id") if r.get(k)}
    ids |= {i["type_id"] for lst in items.values() for i in lst}
    named = await svc.names.names(ids, ch)

    def n(i):
        return named.get(i) if i else None

    return [
        Contract(
            r["contract_id"], r.get("type", ""), r.get("status", ""), r.get("title", ""), named[r["issuer_id"]],
            n(r.get("assignee_id")), n(r.get("acceptor_id")), n(r.get("start_location_id")), n(r.get("end_location_id")),
            parse_dt(r["date_issued"]), parse_dt(r["date_expired"]), float(r.get("price", 0) or 0),
            float(r.get("reward", 0) or 0), float(r.get("collateral", 0) or 0), r.get("buyout"),
            float(r.get("volume", 0) or 0), int(r.get("days_to_complete", 0) or 0),
            [(named[i["type_id"]], int(i["quantity"]), bool(i.get("is_included", True))) for i in items.get(r["contract_id"], [])],
            r["contract_id"] in unavailable,
        )
        for r in raw
    ]
