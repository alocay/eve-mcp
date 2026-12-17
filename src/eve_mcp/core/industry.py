"""Industry jobs, adjusted prices, system cost indices."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from eve_mcp.auth.provider import Character
from eve_mcp.core.names import Named
from eve_mcp.format.tables import parse_dt
from eve_mcp.services import Services

SCOPE = "esi-industry.read_character_jobs.v1"
ACTIVITY_NAMES = {
    1: "Manufacturing",
    3: "TE research",
    4: "ME research",
    5: "Copying",
    7: "Reverse engineering",
    8: "Invention",
    9: "Reactions",
    11: "Reactions",
}
INDEX_ACTIVITIES = [
    ("manufacturing", "Manufacturing"),
    ("reaction", "Reactions"),
    ("invention", "Invention"),
    ("copying", "Copying"),
    ("researching_material_efficiency", "ME research"),
    ("researching_time_efficiency", "TE research"),
]


@dataclass
class Job:
    job_id: int
    activity: str
    blueprint: Named
    product: Named | None
    runs: int
    licensed_runs: int | None
    facility: Named
    start: datetime
    end: datetime
    status: str
    cost: float | None
    successful_runs: int | None = None


async def jobs(svc: Services, ch: Character, include_completed: bool) -> list[Job]:
    raw = await svc.esi.get(
        f"/characters/{ch.id}/industry/jobs/",
        {"include_completed": "true" if include_completed else "false"},
        character_id=ch.id,
    )
    if not include_completed:
        raw = [r for r in raw if r.get("status") in ("active", "paused", "ready")]
    ids = {r["blueprint_type_id"] for r in raw} | {r["facility_id"] for r in raw}
    ids |= {r["product_type_id"] for r in raw if r.get("product_type_id")}
    named = await svc.names.names(ids, ch)
    out = [
        Job(
            r["job_id"],
            ACTIVITY_NAMES.get(r["activity_id"], f"Activity {r['activity_id']}"),
            named[r["blueprint_type_id"]],
            named.get(r.get("product_type_id")),
            int(r["runs"]),
            r.get("licensed_runs"),
            named[r["facility_id"]],
            parse_dt(r["start_date"]),
            parse_dt(r["end_date"]),
            r.get("status", ""),
            r.get("cost"),
            r.get("successful_runs"),
        )
        for r in raw
    ]
    # Ready to deliver first, then running/paused (soonest finish first), then history (newest first).
    rank = {"ready": 0, "active": 1, "paused": 1}
    live = sorted((j for j in out if j.status in rank), key=lambda j: (rank[j.status], j.end))
    done = sorted((j for j in out if j.status not in rank), key=lambda j: j.end, reverse=True)
    return live + done


async def adjusted_prices(svc: Services) -> dict[int, dict]:
    return {r["type_id"]: r for r in await svc.esi.get("/markets/prices/")}


async def cost_indices(svc: Services) -> dict[int, dict[str, float]]:
    return {
        r["solar_system_id"]: {c["activity"]: float(c["cost_index"]) for c in r.get("cost_indices", [])}
        for r in await svc.esi.get("/industry/systems/")
    }
