"""Guard: the server must never be able to change anything in game."""

import re
from pathlib import Path

from eve_mcp.esi.client import _LOOKUP_POSTS, is_allowed_post

SRC = Path(__file__).parent.parent / "src" / "eve_mcp"
WRITE_CALL = re.compile(r"""\.(post|put|patch|delete)\(|["'](POST|PUT|PATCH|DELETE)["']""")
ALLOWED_FILES = {
    "esi/client.py",  # post_lookup: allow-listed lookup POSTs only
    "auth/sso.py",  # OAuth token endpoint (login.eveonline.com), not ESI
}


def test_no_write_http_calls():
    offenders = []
    for path in SRC.rglob("*.py"):
        rel = path.relative_to(SRC).as_posix()
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            local_token_store = "store.delete(" in line  # deletes a saved login locally, not HTTP
            if WRITE_CALL.search(line) and rel not in ALLOWED_FILES and not local_token_store:
                offenders.append(f"{rel}:{n}: {line.strip()}")
    assert offenders == []


def test_client_has_no_generic_write_methods():
    from eve_mcp.esi.client import EsiClient

    public = {n for n in dir(EsiClient) if not n.startswith("_")}
    assert {"post", "put", "patch", "delete", "request"}.isdisjoint(public)


def test_post_lookup_allowlist_exact():
    assert [p.pattern for p in _LOOKUP_POSTS] == [
        r"^/universe/names/$",
        r"^/universe/ids/$",
        r"^/characters/\d+/assets/names/$",
        r"^/route/\d+/\d+/?$",
    ]
    for bad in ("/characters/1/fittings/", "/ui/autopilot/waypoint/", "/characters/1/mail/", "/universe/names/x"):
        assert not is_allowed_post(bad)


def test_sso_only_posts_to_token_endpoint():
    text = (SRC / "auth" / "sso.py").read_text(encoding="utf-8")
    posts = re.findall(r"\.post\(\s*([A-Z_]+)", text)
    assert posts == ["TOKEN_URL"]
