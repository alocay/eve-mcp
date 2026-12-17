"""One-time browser login: PKCE authorize, local callback listener, token storage."""

from __future__ import annotations

import asyncio
import html
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse

from eve_mcp.auth.sso import CharacterIdentity, SsoError, authorize_url, make_pkce
from eve_mcp.config import SCOPES, CharacterEntry, Config, save_characters


class _CallbackResult:
    def __init__(self):
        self.code: str | None = None
        self.state: str | None = None
        self.error: str | None = None
        self.event = threading.Event()
        self.page = "Login received. You can close this tab."


def _make_handler(result: _CallbackResult):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            if u.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            result.code = q.get("code")
            result.state = q.get("state")
            result.error = q.get("error")
            result.event.set()
            # wait briefly for the main flow to finish so the page can show the outcome
            done = getattr(result, "done", None)
            if done is not None:
                done.wait(timeout=15)
            body = f"<html><body><h3>{html.escape(result.page)}</h3></body></html>".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):  # silence: never log query strings (contain the code)
            pass

    return Handler


async def run_login(
    cfg: Config,
    store,
    sso,
    open_browser: Callable[[str], bool] = webbrowser.open,
    port: int = 8765,
    timeout: float = 300,
    announce: Callable[[str], None] = lambda s: None,
) -> CharacterIdentity:
    verifier, challenge = make_pkce()
    state = secrets.token_urlsafe(24)
    url = authorize_url(sso.client_id, SCOPES, state, challenge)

    result = _CallbackResult()
    result.done = threading.Event()
    try:
        server = HTTPServer(("127.0.0.1", port), _make_handler(result))
    except OSError as exc:
        raise SsoError(f"Could not listen on 127.0.0.1:{port} ({exc.strerror}). Is another login running?") from None
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        announce(url)
        open_browser(url)
        got = await asyncio.to_thread(result.event.wait, timeout)
        if not got:
            raise SsoError(f"Login timed out after {int(timeout)}s waiting for the browser callback")
        try:
            if result.error:
                raise SsoError(f"EVE SSO returned error: {result.error}")
            if not result.state or not secrets.compare_digest(result.state, state):
                raise SsoError("Login state mismatch (possible stale or forged callback); try again")
            if not result.code:
                raise SsoError("Callback had no authorization code")
            tokens = await sso.exchange_code(result.code, verifier)
            ident = await sso.verify(tokens.access_token)
            store.set_refresh(ident.character_id, tokens.refresh_token)
            chars = [c for c in cfg.characters if c.id != ident.character_id]
            chars.append(CharacterEntry(ident.character_id, ident.name))
            save_characters(cfg, chars, default=None if cfg.default_character else ident.name)
            result.page = f"Logged in as {ident.name}. You can close this tab."
            return ident
        except SsoError as exc:
            result.page = f"Login failed: {exc}"
            raise
    finally:
        result.done.set()
        await asyncio.sleep(0.05)
        server.shutdown()
        server.server_close()
