"""Static-data tools: blueprint materials, reprocessing."""

from __future__ import annotations

from eve_mcp.core import recipes as rc
from eve_mcp.format.tables import duration, num, table
from eve_mcp.services import Services
from eve_mcp.tools._common import tool, with_notice
from eve_mcp.tools.market import optional_character

ROMAN = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V"}


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def get_blueprint_materials(
        blueprint: str,
        runs: int = 1,
        me: int | None = None,
        te: int | None = None,
        material_bonus: float = 0.0,
        activity: str = "auto",
        character: str | None = None,
    ) -> str:
        """Exact input materials, output and job time for a blueprint or reaction formula (give the blueprint
        or the product name). ME/TE default to your best owned blueprint, else 0. `material_bonus` is the
        structure/rig material reduction as a fraction (e.g. 0.042 for 4.2%)."""
        static = rc.require_static(svc)
        if runs < 1:
            raise ValueError("runs must be at least 1")
        if not 0 <= material_bonus < 1:
            raise ValueError("material_bonus is a fraction, e.g. 0.042 for a 4.2% structure/rig bonus")
        if me is not None and not 0 <= me <= 10:
            raise ValueError("ME must be 0-10")
        if te is not None and not 0 <= te <= 20:
            raise ValueError("TE must be 0-20")
        bp = rc.find_blueprint(svc, blueprint)
        if activity == "auto":
            activity = "manufacturing" if "manufacturing" in bp.activities else "reaction"
        act = bp.activities.get(activity)
        if act is None or not act.products:
            raise ValueError(f"This blueprint has no {activity} activity; it has: {', '.join(bp.activities)}")
        ch = optional_character(svc, character)
        me_src = "given" if me is not None else None
        te_src = "given" if te is not None else None
        if activity == "manufacturing" and (me is None or te is None):
            owned = await rc.best_owned(svc, ch, bp.blueprint_type_id)
            if owned:
                me, me_src = (owned.me, owned.source) if me is None else (me, me_src)
                te, te_src = (owned.te, owned.source) if te is None else (te, te_src)
        fallback = "default; no owned blueprint found"
        me, me_src = (0, fallback) if me is None else (me, me_src)
        te, te_src = (0, fallback) if te is None else (te, te_src)
        if activity == "reaction":
            me_eff, te_eff = 0, 0
        else:
            me_eff, te_eff = me, te
        ids = {bp.blueprint_type_id} | {t for t, _ in act.materials} | {p[0] for p in act.products} | {s for s, _ in act.skills}
        named = await svc.names.names(ids, ch)
        prod_id, prod_qty, _ = act.products[0]
        head = f"{named[bp.blueprint_type_id]} → {num(prod_qty * runs)} × {named[prod_id]} ({activity}, {runs} run{'s' if runs != 1 else ''})"
        lines = [head]
        if activity == "manufacturing":
            eff = (f"ME {me_eff} / TE {te_eff} ({me_src})" if me_src == te_src
                   else f"ME {me_eff} ({me_src}) / TE {te_eff} ({te_src})")
            lines.append("Efficiency: " + eff + (f"; structure/rig bonus {material_bonus:.2%}" if material_bonus else ""))
        if bp.max_production_limit and runs > bp.max_production_limit:
            lines.append(f"Note: more runs than one job allows (max {bp.max_production_limit} per job).")
        lines.append(f"Job time: {duration(rc.job_time(act.time, runs, te_eff))}")
        if act.skills:
            lines.append("Skills: " + ", ".join(f"{named[s]} {ROMAN.get(l, l)}" for s, l in act.skills))
        rows = [
            [str(named[t]), num(q), num(rc.material_qty(q, runs, me_eff, material_bonus))]
            for t, q in sorted(act.materials, key=lambda m: -m[1])
        ]
        out = "\n".join(lines) + "\n\n" + table(["Material", "Base per run", f"Total for {runs} run(s)"], rows)
        return with_notice(svc, out)

    @tool(mcp)
    async def get_reprocessing(type: str, quantity: int = 1, yield_pct: float | None = None) -> str:
        """What an item (ore, ice, module, loot) reprocesses into. Base yield per portion; with `yield_pct`
        (your effective reprocessing yield, e.g. 72.3) also the expected output for `quantity` items."""
        static = rc.require_static(svc)
        tid = rc.resolve_type_static(svc, type)
        info = static.get_type(tid)
        mats = static.reprocessing(tid)
        if info is None:
            raise ValueError(f"Unknown type {type}")
        if not mats:
            return f"{info.name} ({tid}) cannot be reprocessed."
        portions, left = divmod(quantity, info.portion_size)
        named = await svc.names.names({m for m, _ in mats})
        headers = ["Material", "Per portion", f"Base for {num(portions)} portions"]
        if yield_pct is not None:
            headers.append(f"At {yield_pct}% yield")
        rows = []
        for m, q in mats:
            row = [str(named[m]), num(q), num(q * portions)]
            if yield_pct is not None:
                row.append(num(int(q * portions * yield_pct / 100)))
            rows.append(row)
        head = f"{info.name} ({tid}): {num(quantity)} units = {num(portions)} portions of {num(info.portion_size)}"
        head += f", {num(left)} left over." if left else "."
        return with_notice(svc, head + "\n\n" + table(headers, rows))
