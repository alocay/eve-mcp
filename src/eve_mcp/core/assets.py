"""Character assets and blueprints, with containers resolved to their top-level location."""

from __future__ import annotations

from dataclasses import dataclass

from eve_mcp.auth.provider import Character, MissingScope
from eve_mcp.core.names import Named
from eve_mcp.services import Services

ASSETS_SCOPE = "esi-assets.read_assets.v1"
BLUEPRINTS_SCOPE = "esi-characters.read_blueprints.v1"
NAMES_CHUNK = 1000


@dataclass
class Blueprint:
    item_id: int
    type: Named
    location: Named
    flag: str
    runs: int | None  # None = BPO (unlimited)
    me: int
    te: int
    quantity: int

    @property
    def is_copy(self) -> bool:
        return self.runs is not None

    @property
    def count(self) -> int:
        """How many blueprints this entry stands for (a positive quantity is a stack of originals)."""
        return self.quantity if self.quantity > 0 else 1


@dataclass
class BlueprintGroup:
    type: Named
    location: Named
    runs: int | None
    me: int
    te: int
    count: int

    @property
    def is_copy(self) -> bool:
        return self.runs is not None


def group_blueprints(bps: list[Blueprint]) -> list[BlueprintGroup]:
    """Merge blueprints identical in type, kind, runs, ME, TE and location; keeps first-seen order."""
    groups: dict[tuple, BlueprintGroup] = {}
    for b in bps:
        key = (b.type.id, b.runs, b.me, b.te, b.location.id)
        if key in groups:
            groups[key].count += b.count
        else:
            groups[key] = BlueprintGroup(b.type, b.location, b.runs, b.me, b.te, b.count)
    return list(groups.values())


@dataclass
class AssetRow:
    item_id: int
    type: Named
    quantity: int
    location: Named
    container: str | None
    flag: str
    singleton: bool
    blueprint: Blueprint | None = None


def _top_level(item_id: int, by_id: dict[int, dict]) -> tuple[int, list[int]]:
    """Walk parents; return (top-level location id, chain of container item ids nearest-first)."""
    chain: list[int] = []
    loc = by_id[item_id]["location_id"]
    seen = {item_id}
    while loc in by_id and loc not in seen:
        chain.append(loc)
        seen.add(loc)
        loc = by_id[loc]["location_id"]
    return loc, chain


async def _raw_blueprints(svc: Services, ch: Character) -> list[dict]:
    return await svc.esi.get_paged(f"/characters/{ch.id}/blueprints/", character_id=ch.id)


def _bp_runs(r: dict) -> int | None:
    if r.get("quantity") == -1 or r.get("runs", -1) == -1:
        return None
    return int(r["runs"])


async def _custom_names(svc: Services, ch: Character, item_ids: list[int]) -> dict[int, str]:
    out: dict[int, str] = {}
    for start in range(0, len(item_ids), NAMES_CHUNK):
        rows = await svc.esi.post_lookup(
            f"/characters/{ch.id}/assets/names/", item_ids[start : start + NAMES_CHUNK], character_id=ch.id
        )
        for r in rows:
            if r.get("name") and r["name"] != "None":
                out[int(r["item_id"])] = r["name"]
    return out


async def assets(svc: Services, ch: Character) -> list[AssetRow]:
    raw = await svc.esi.get_paged(f"/characters/{ch.id}/assets/", character_id=ch.id)
    by_id = {r["item_id"]: r for r in raw}
    try:
        from eve_mcp.auth.provider import require_scope

        await require_scope(svc.provider, ch, BLUEPRINTS_SCOPE)
        bps = {r["item_id"]: r for r in await _raw_blueprints(svc, ch)}
    except MissingScope:
        bps = {}
    tops: dict[int, tuple[int, list[int]]] = {i: _top_level(i, by_id) for i in by_id}
    parents = sorted({c for _, chain in tops.values() for c in chain} & {i for i, r in by_id.items() if r.get("is_singleton")})
    custom = await _custom_names(svc, ch, parents) if parents else {}
    ids = {r["type_id"] for r in raw} | {t for t, _ in tops.values()}
    named = await svc.names.names(ids, ch)
    rows: list[AssetRow] = []
    for item_id, r in by_id.items():
        top, chain = tops[item_id]
        container = None
        if chain:
            parent = chain[0]
            container = custom.get(parent) or named[by_id[parent]["type_id"]].name
        bp = None
        if item_id in bps:
            b = bps[item_id]
            bp = Blueprint(item_id, named[r["type_id"]], named[top], b.get("location_flag", ""), _bp_runs(b),
                           int(b.get("material_efficiency", 0)), int(b.get("time_efficiency", 0)), int(b.get("quantity", 1)))
        rows.append(
            AssetRow(item_id, named[r["type_id"]], int(r.get("quantity", 1)), named[top], container,
                     r.get("location_flag", ""), bool(r.get("is_singleton")), bp)
        )
    rows.sort(key=lambda a: (a.location.name.lower(), a.type.name.lower()))
    return rows


async def blueprints(svc: Services, ch: Character) -> list[Blueprint]:
    raw = await _raw_blueprints(svc, ch)
    # Blueprints inside containers report the container as location: resolve via assets when possible.
    tops: dict[int, int] = {}
    try:
        from eve_mcp.auth.provider import require_scope

        await require_scope(svc.provider, ch, ASSETS_SCOPE)
        assets_raw = await svc.esi.get_paged(f"/characters/{ch.id}/assets/", character_id=ch.id)
        by_id = {r["item_id"]: r for r in assets_raw}
        tops = {r["item_id"]: _top_level(r["item_id"], by_id)[0] for r in raw if r["item_id"] in by_id}
    except MissingScope:
        pass
    locs = {tops.get(r["item_id"], r["location_id"]) for r in raw}
    named = await svc.names.names({r["type_id"] for r in raw} | locs, ch)
    out = [
        Blueprint(r["item_id"], named[r["type_id"]], named[tops.get(r["item_id"], r["location_id"])],
                  r.get("location_flag", ""), _bp_runs(r), int(r.get("material_efficiency", 0)),
                  int(r.get("time_efficiency", 0)), int(r.get("quantity", 1)))
        for r in raw
    ]
    out.sort(key=lambda b: (b.type.name.lower(), b.is_copy, -b.me))
    return out
