"""Manual smoke test against live ESI. Prints tool outputs, never tokens.

    python scripts/smoke.py --public           # public market tools only (no login needed)
    python scripts/smoke.py                    # also wallet/orders for the default character
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from eve_mcp.app import build_app
from eve_mcp.config import load_config
from eve_mcp.logging_setup import configure_logging
from eve_mcp.transports.stdio import build_services

PUBLIC = [
    ("get_market_orders", {"type": "PLEX", "limit": 5}),
    ("get_market_depth", {"type": "Tritanium", "quantity": 1_000_000}),
    ("get_market_history", {"type": "Tritanium", "days": 7, "limit": 3}),
    ("get_market_orders", {"type": "Tritanium", "station": "Amarr 8", "limit": 3}),
    ("resolve_ids", {"names": ["Jita", "Tritanium", "The Forge", "Amamake"]}),
]
PRIVATE = [
    ("get_wallet_balance", {}),
    ("get_my_orders", {"limit": 10}),
    ("get_transactions", {"days": 7, "limit": 5}),
]


async def run(public_only: bool) -> None:
    cfg = load_config()
    if not cfg.user_agent_contact:
        cfg.user_agent_contact = "eve-mcp smoke test"
    services = build_services(cfg)
    app = build_app(services)
    calls = PUBLIC + ([] if public_only else PRIVATE)
    for name, args in calls:
        print(f"\n===== {name}({args}) =====")
        result = await app.call_tool(name, args)
        print("\n".join(c.text for c in result.content if getattr(c, "text", None)))
    await services.esi.aclose()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--public", action="store_true")
    args = p.parse_args()
    configure_logging("WARNING")
    asyncio.run(run(args.public))


if __name__ == "__main__":
    sys.exit(main())
