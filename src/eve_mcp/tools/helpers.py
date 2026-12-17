"""Helper tools: characters and name/ID resolution."""

from __future__ import annotations

from eve_mcp.core.names import UnknownName
from eve_mcp.format.tables import table
from eve_mcp.services import Services
from eve_mcp.tools._common import tool

ALL_CATEGORIES = [
    "inventory_type",
    "solar_system",
    "region",
    "station",
    "structure",
    "corporation",
    "character",
    "alliance",
    "faction",
]


def register(mcp, svc: Services) -> None:
    @tool(mcp)
    async def list_characters() -> str:
        """List the EVE characters this server can read (logged in via `python -m eve_mcp login`)."""
        chars = svc.provider.list_characters()
        if not chars:
            return "No characters logged in. Run `python -m eve_mcp login`."
        return "Characters:\n" + "\n".join(f"- {c.name} ({c.id})" for c in chars)

    @tool(mcp)
    async def resolve_ids(names: list[str], character: str | None = None) -> str:
        """Look up EVE IDs for names (items, systems, regions, stations, structures, corps, characters...).
        Usually unnecessary: every other tool accepts names directly."""
        ch = svc.provider.get_character(character) if svc.provider.list_characters() else None
        rows, problems = [], []
        for n in names[:100]:
            try:
                hit = await svc.names.resolve(n, ALL_CATEGORIES, ch)
                rows.append([hit.name, hit.id, hit.category])
            except UnknownName as exc:
                problems.append(f"- {exc}")
        out = table(["Name", "ID", "Category"], rows)
        return out + ("\n\n" + "\n".join(problems) if problems else "")

    @tool(mcp)
    async def resolve_names(ids: list[int], character: str | None = None) -> str:
        """Look up names for EVE IDs. Usually unnecessary: tool outputs already include names."""
        ch = svc.provider.get_character(character) if svc.provider.list_characters() else None
        named = await svc.names.names(ids[:1000], ch)
        return table(["ID", "Name", "Category"], [[i, named[i].name, named[i].category] for i in ids[:1000]])
