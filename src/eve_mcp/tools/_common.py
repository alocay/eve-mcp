"""Shared tool plumbing: read-only annotation, error-to-text conversion, scope checks."""

from __future__ import annotations

import functools
import logging
from typing import Any, Awaitable, Callable

from mcp.types import ToolAnnotations

from eve_mcp.auth.provider import Character, CharacterNotFound, MissingScope, NotLoggedIn, require_scope
from eve_mcp.core.names import UnknownName
from eve_mcp.esi.errors import EsiError
from eve_mcp.services import Services

log = logging.getLogger(__name__)

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)

USER_ERRORS = (NotLoggedIn, MissingScope, CharacterNotFound, UnknownName, EsiError, ValueError)


def tool_errors(fn: Callable[..., Awaitable[str]]) -> Callable[..., Awaitable[str]]:
    @functools.wraps(fn)
    async def wrapper(*args: Any, **kwargs: Any) -> str:
        try:
            return await fn(*args, **kwargs)
        except USER_ERRORS as exc:
            return str(exc)
        except Exception as exc:  # noqa: BLE001
            log.exception("Tool %s failed", fn.__name__)
            return f"Internal error in {fn.__name__}: {type(exc).__name__}. See server log."

    return wrapper


def tool(mcp):
    """Decorator: register as read-only MCP tool returning text, with friendly errors."""

    def deco(fn):
        return mcp.tool(annotations=READ_ONLY, structured_output=False)(tool_errors(fn))

    return deco


async def character_scope(svc: Services, character: str | None, scope: str) -> Character:
    ch = svc.provider.get_character(character)
    await require_scope(svc.provider, ch, scope)
    return ch


def with_notice(svc: Services, text: str) -> str:
    return f"{text}\n\n_{svc.sde_notice}_" if svc.sde_notice else text
