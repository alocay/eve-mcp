"""Manual smoke test against live ESI: calls every tool once. Prints tool outputs, never tokens.

    python scripts/smoke.py --public                 # public/static tools only (no login needed)
    python scripts/smoke.py                          # every tool, using the default character
    python scripts/smoke.py --structure <structure id>  # also test a player-structure market
    python scripts/smoke.py --lines 0                # print full outputs (default: first 15 lines)

Ends with a summary: OK, WARN (a friendly error such as a missing scope), or FAIL (internal error).
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
import time

from eve_mcp.app import build_app
from eve_mcp.config import load_config
from eve_mcp.logging_setup import configure_logging
from eve_mcp.transports.stdio import build_services

PUBLIC = [
    ("get_market_orders", {"type": "PLEX", "limit": 3}),
    ("get_market_orders", {"type": "Tritanium", "region": "Domain", "limit": 3}),
    ("get_market_depth", {"type": "Tritanium", "quantity": 1_000_000}),
    ("get_market_history", {"type": "Tritanium", "days": 7, "limit": 3}),
    ("resolve_ids", {"names": ["Jita", "Tritanium", "The Forge", "Amamake"]}),
    ("resolve_names", {"ids": [34, 30000142, 10000002, 60003760]}),
    ("get_adjusted_prices", {"types": ["Tritanium", "Rifter"]}),
    ("get_cost_indices", {"systems": ["Jita", "Amamake"]}),
    ("get_route", {"origin": "Jita", "destination": "Amamake", "preference": "safer"}),
    ("get_lp_offers", {"corporation": "Caldari Navy", "filter_name": "Caldari Navy", "limit": 5}),
    ("get_blueprint_materials", {"blueprint": "Rifter", "runs": 10, "me": 10, "te": 20}),
    ("get_reprocessing", {"type": "Veldspar", "quantity": 1000, "yield_pct": 72.3}),
]
PRIVATE = [
    ("list_characters", {}),
    ("get_wallet_balance", {}),
    ("get_wallet_journal", {"days": 7, "limit": 5}),
    ("get_transactions", {"days": 7, "limit": 5}),
    ("get_my_orders", {"include_history": True, "limit": 10}),
    ("get_assets", {"limit": 10}),
    ("get_assets", {"category": "Ship", "limit": 10}),
    ("get_blueprints", {"limit": 10}),
    ("get_industry_jobs", {"include_completed": True, "limit": 10}),
    ("get_trade_fees", {}),
    ("get_trade_fees", {"station": "Amarr 8"}),
    ("get_fittings", {}),
    ("get_contracts", {"limit": 10}),
    ("get_location", {}),
    ("get_mining_ledger", {"days": 30}),
    ("get_planets", {}),
    ("get_loyalty_points", {}),
    ("get_skill_queue", {}),
]

WARN_PATTERNS = re.compile(
    r"^(ESI error|Login expired|Login |.*lacks scope|No character|Unknown |Could not find|Static data not installed)",
    re.IGNORECASE,
)


def classify(text: str) -> str:
    if text.startswith("Internal error"):
        return "FAIL"
    if WARN_PATTERNS.match(text):
        return "WARN"
    return "OK"


def first_fitting_name(text: str) -> str | None:
    """A fitting to price: the ID from the first row of get_fittings' table, or the single fit's name."""
    rows = [l for l in text.splitlines() if l.startswith("|")]
    if len(rows) >= 3:  # header, separator, first row
        cells = [c.strip() for c in rows[2].strip("|").split("|")]
        return cells[-1] or cells[0]
    m = re.match(r"\*\*(.+?)\*\* —", text)
    return m.group(1) if m else None


async def run(public_only: bool, structure: str | None, lines: int) -> int:
    cfg = load_config()
    if not cfg.user_agent_contact:
        cfg.user_agent_contact = "eve-mcp smoke test"
    services = build_services(cfg)
    app = build_app(services)
    calls = list(PUBLIC) + ([] if public_only else list(PRIVATE))
    if structure:
        calls.append(("get_structure_market", {"structure": structure, "limit": 5}))
    results: list[tuple[str, str, float]] = []

    async def call(name: str, args: dict) -> str:
        print(f"\n===== {name}({args}) =====")
        t0 = time.monotonic()
        result = await app.call_tool(name, args)
        text = "\n".join(c.text for c in result.content if getattr(c, "text", None))
        shown = text.splitlines()
        if lines and len(shown) > lines:
            shown = shown[:lines] + [f"[... {len(text.splitlines()) - lines} more lines; --lines 0 for all]"]
        print("\n".join(shown))
        results.append((f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})", classify(text), time.monotonic() - t0))
        return text

    try:
        for name, args in calls:
            text = await call(name, args)
            if name == "get_fittings" and classify(text) == "OK":
                fit = first_fitting_name(text)
                if fit:
                    await call("price_fitting", {"fitting": fit})
    finally:
        await services.esi.aclose()

    print("\n===== SUMMARY =====")
    for label, status, secs in results:
        print(f"{status:4}  {secs:5.1f}s  {label}")
    fails = sum(1 for _, s, _ in results if s == "FAIL")
    warns = sum(1 for _, s, _ in results if s == "WARN")
    print(f"\n{len(results)} calls: {len(results) - fails - warns} OK, {warns} WARN, {fails} FAIL")
    return 1 if fails else 0


def main() -> int:
    # Windows consoles default to cp1252; tool output uses ×, …, —, →.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser()
    p.add_argument("--public", action="store_true", help="public/static tools only (no login needed)")
    p.add_argument("--structure", help="player structure name/alias/ID to test get_structure_market")
    p.add_argument("--lines", type=int, default=15, help="max lines per tool output (0 = all)")
    args = p.parse_args()
    configure_logging("WARNING")
    return asyncio.run(run(args.public, args.structure, args.lines))


if __name__ == "__main__":
    sys.exit(main())
