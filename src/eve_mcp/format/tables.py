"""Markdown tables and number/time formatting."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Sequence

DASH = "—"


def isk(v: float | None) -> str:
    if v is None:
        return DASH
    s = f"{v:,.2f} ISK"
    if abs(v) >= 1e9:
        s += f" ({v / 1e9:.2f}b)"
    return s


def num(v: float | int | None) -> str:
    if v is None:
        return DASH
    if isinstance(v, float) and not v.is_integer():
        return f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{int(v):,}"


def pct(v: float) -> str:
    s = f"{v * 100:.3f}".rstrip("0").rstrip(".")
    return f"{s}%"


def parse_dt(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def dt(value: str | datetime | None) -> str:
    d = parse_dt(value)
    if d is None:
        return DASH
    return d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def duration(seconds: float) -> str:
    if seconds < 0:
        return "done"
    s = int(seconds)
    d, s = divmod(s, 86400)
    h, s = divmod(s, 3600)
    m = s // 60
    parts = []
    if d:
        parts.append(f"{d}d")
    if h:
        parts.append(f"{h}h")
    if m or not parts:
        parts.append(f"{m}m")
    return " ".join(parts)


def _cell(v: Any) -> str:
    s = DASH if v is None else str(v)
    return s.replace("|", "\\|").replace("\n", " ")


def table(
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
    limit: int | None = None,
    more_hint: str = "narrow with filter/limit",
) -> str:
    if not rows:
        return "_(none)_"
    shown = rows if limit is None else rows[:limit]
    lines = ["| " + " | ".join(_cell(h) for h in headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(_cell(c) for c in r) + " |" for r in shown]
    out = "\n".join(lines)
    hidden = len(rows) - len(shown)
    if hidden > 0:
        out += f"\n\n…{hidden} more not shown — {more_hint}"
    return out


def section(title: str, body: str) -> str:
    return f"### {title}\n\n{body}"
