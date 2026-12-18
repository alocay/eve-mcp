"""One-time browser login: PKCE authorize, local callback listener, token storage."""

from __future__ import annotations

import asyncio
import html
import secrets
import socket
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable
from urllib.parse import parse_qs, urlparse

from eve_mcp.auth.sso import CharacterIdentity, SsoError, authorize_url, make_pkce
from eve_mcp.config import CALLBACK_URL, SCOPES, CharacterEntry, Config, load_config, save_characters

DEFAULT_TIMEOUT = 120
POLL_SECONDS = 0.2


def _timeout_message(timeout: float) -> str:
    return (
        f"Login timed out after {int(timeout)}s without EVE redirecting back.\n"
        "Common causes:\n"
        "  - EVE showed an error page such as \"The requested '<scope>' scope is not valid\": that scope is not\n"
        "    enabled on your app at developers.eveonline.com (tick it, save, wait a few minutes, retry).\n"
        "  - client_id in config.toml belongs to a different app than the one you edited.\n"
        f"  - The app's callback URL is not exactly {CALLBACK_URL}\n"
        "  - The login page was closed or not finished."
    )


class _ExclusiveServer(HTTPServer):
    """Refuse to share the port. HTTPServer sets SO_REUSEADDR, which on Windows lets a second
    listener bind a port that is already in use, so two logins would silently race for the callback."""

    allow_reuse_address = False

    def server_bind(self):
        if sys.platform == "win32":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


class _CallbackResult:
    def __init__(self):
        self.code: str | None = None
        self.state: str | None = None
        self.error: str | None = None
        self.error_description: str | None = None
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
            result.error_description = q.get("error_description")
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
    timeout: float = DEFAULT_TIMEOUT,
    announce: Callable[[str], None] = lambda s: None,
    waiting: Callable[[str], None] = lambda s: None,
) -> CharacterIdentity:
    verifier, challenge = make_pkce()
    state = secrets.token_urlsafe(24)
    url = authorize_url(sso.client_id, SCOPES, state, challenge)

    result = _CallbackResult()
    result.done = threading.Event()
    try:
        server = _ExclusiveServer(("127.0.0.1", port), _make_handler(result))
    except OSError as exc:
        raise SsoError(f"Could not listen on 127.0.0.1:{port} ({exc.strerror}). Is another login running?") from None
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        announce(url)
        open_browser(url)
        waiting(
            f"Waiting up to {max(1, round(timeout / 60))} min for EVE to redirect back. "
            "If EVE shows an error page instead, press Ctrl+C."
        )
        # Poll instead of blocking a worker thread, so Ctrl+C / cancellation returns immediately.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not result.event.is_set():
            if loop.time() >= deadline:
                raise SsoError(_timeout_message(timeout))
            await asyncio.sleep(POLL_SECONDS)
        try:
            if result.error:
                detail = f": {result.error_description}" if result.error_description else ""
                raise SsoError(f"EVE SSO returned error {result.error}{detail}")
            if not result.state or not secrets.compare_digest(result.state, state):
                raise SsoError("Login state mismatch (possible stale or forged callback); try again")
            if not result.code:
                raise SsoError("Callback had no authorization code")
            tokens = await sso.exchange_code(result.code, verifier)
            ident = await sso.verify(tokens.access_token)
            store.set_refresh(ident.character_id, tokens.refresh_token)
            # Merge with the file as it is now: another client's eve-mcp may have logged in meanwhile.
            current = load_config(cfg.path).characters if cfg.path.exists() else cfg.characters
            chars = [c for c in current if c.id != ident.character_id]
            chars.append(CharacterEntry(ident.character_id, ident.name))
            save_characters(cfg, chars, default=None if cfg.default_character else ident.name)
            result.page = f"Logged in as {ident.name}. You can close this tab."
            return ident
        except SsoError as exc:
            result.page = f"Login failed: {exc}"
            raise
    finally:
        result.done.set()
        await asyncio.sleep(0.05)  # let the callback page render the outcome
        server.shutdown()
        server.server_close()
