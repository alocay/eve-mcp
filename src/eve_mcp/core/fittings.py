"""Saved ship fittings."""

from __future__ import annotations

from dataclasses import dataclass

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.services import Services

SCOPE = "esi-fittings.read_fittings.v1"
SLOT_ORDER = [
    ("HiSlot", "High slots"),
    ("MedSlot", "Mid slots"),
    ("LoSlot", "Low slots"),
    ("RigSlot", "Rigs"),
    ("SubSystemSlot", "Subsystems"),
    ("ServiceSlot", "Services"),
    ("DroneBay", "Drones"),
    ("FighterBay", "Fighters"),
    ("Cargo", "Cargo"),
]


@dataclass
class FitItem:
    type: Named
    flag: str
    quantity: int

    @property
    def slot(self) -> str:
        for prefix, label in SLOT_ORDER:
            if self.flag.startswith(prefix):
                return label
        return "Other"


@dataclass
class Fit:
    fitting_id: int
    name: str
    ship: Named
    items: list[FitItem]

    def grouped(self) -> list[tuple[str, list[tuple[Named, int]]]]:
        out = []
        for _, label in SLOT_ORDER + [("", "Other")]:
            counts: dict[Named, int] = {}
            for it in self.items:
                if it.slot == label:
                    counts[it.type] = counts.get(it.type, 0) + it.quantity
            if counts:
                out.append((label, sorted(counts.items(), key=lambda kv: kv[0].name)))
        return out

    def bill_of_materials(self) -> dict[Named, int]:
        bom = {self.ship: 1}
        for it in self.items:
            bom[it.type] = bom.get(it.type, 0) + it.quantity
        return bom


async def fittings(svc: Services, ch: Character) -> list[Fit]:
    raw = await svc.esi.get(f"/characters/{ch.id}/fittings/", character_id=ch.id)
    ids = {r["ship_type_id"] for r in raw} | {i["type_id"] for r in raw for i in r.get("items", [])}
    named = await svc.names.names(ids, ch)
    fits = [
        Fit(r["fitting_id"], r["name"], named[r["ship_type_id"]],
            [FitItem(named[i["type_id"]], i.get("flag", ""), int(i.get("quantity", 1))) for i in r.get("items", [])])
        for r in raw
    ]
    fits.sort(key=lambda f: f.name.lower())
    return fits


def match(fits: list[Fit], query: str) -> list[Fit]:
    q = str(query).strip().lower()
    if q.isdigit():
        return [f for f in fits if f.fitting_id == int(q)]
    exact = [f for f in fits if f.name.lower() == q]
    return exact or [f for f in fits if q in f.name.lower() or q in f.ship.name.lower()]
