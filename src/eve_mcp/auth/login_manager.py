"""Login started by the agent: runs the browser login in the background and returns at once.

Agents time out on long tool calls, so `start()` returns as soon as the login URL exists; the
callback listener keeps running and the next tool call sees the new character.
"""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from typing import Callable, Literal

from eve_mcp.auth.login_flow import run_login
from eve_mcp.auth.sso import SsoError
from eve_mcp.config import Config

DEFAULT_AGENT_TIMEOUT = 300


def open_browser_quietly(url: str, platform: str | None = None) -> bool:
    """Open the user's graphical browser without letting it write to our stdout (the MCP channel while
    serving). Never falls back to console browsers: returns False and the agent shows the link instead."""
    platform = platform or sys.platform
    try:
        if platform == "win32":
            os.startfile(url)  # type: ignore[attr-defined]  # no console I/O
            return True
        cmd = ["open", url] if platform == "darwin" else None
        if cmd is None:
            opener = shutil.which("xdg-open")
            if not opener:
                return False
            cmd = [opener, url]
        subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
        )
        return True
    except OSError:
        return False


@dataclass
class LoginStart:
    url: str | None
    status: Literal["started", "pending", "unavailable"]
    message: str = ""


@dataclass
class LoginState:
    status: Literal["idle", "pending", "succeeded", "failed"]
    character: str | None = None
    error: str | None = None
    url: str | None = None


class LoginManager:
    def __init__(
        self,
        cfg: Config,
        store,
        sso,
        open_browser: Callable[[str], bool] = open_browser_quietly,
        port: int = 8765,
        timeout: float = DEFAULT_AGENT_TIMEOUT,
    ):
        self.cfg, self.store, self.sso = cfg, store, sso
        self.open_browser, self.port, self.timeout = open_browser, port, timeout
        self.state = LoginState("idle")
        self._task: asyncio.Task | None = None

    async def start(self) -> LoginStart:
        if self.cfg.client_id_is_placeholder():
            return LoginStart(
                None,
                "unavailable",
                "The shared EVE app client ID is not set in this build. Set EVE_MCP_CLIENT_ID or client_id in "
                f"{self.cfg.path} to your own EVE application's client ID.",
            )
        if self.state.status == "pending" and self._task and not self._task.done():
            return LoginStart(self.state.url, "pending", "A login is already waiting for you in the browser.")

        loop = asyncio.get_running_loop()
        url_ready: asyncio.Future[str] = loop.create_future()

        def announce(url: str) -> None:
            if not url_ready.done():
                url_ready.set_result(url)

        task = asyncio.create_task(
            run_login(self.cfg, self.store, self.sso, self.open_browser, self.port, self.timeout, announce)
        )
        await asyncio.wait({task, url_ready}, return_when=asyncio.FIRST_COMPLETED)
        if not url_ready.done():  # failed before a URL existed (e.g. port in use)
            exc = task.exception()
            msg = str(exc) if exc else "login ended unexpectedly"
            if "Could not listen" in msg:
                msg = (
                    f"Port {self.port} is in use: another login is in progress (in another app or terminal), "
                    f"or another program is using port {self.port}. Finish or close that, then try again."
                )
            return LoginStart(None, "unavailable", msg)

        self._task = task
        self.state = LoginState("pending", url=url_ready.result())
        task.add_done_callback(self._finished)
        return LoginStart(self.state.url, "started")

    def _finished(self, task: asyncio.Task) -> None:
        if task.cancelled():
            self.state = LoginState("idle")
            return
        exc = task.exception()
        if exc is None:
            self.state = LoginState("succeeded", character=task.result().name)
        else:
            self.state = LoginState("failed", error=str(exc) if isinstance(exc, SsoError) else type(exc).__name__)

    async def wait(self, seconds: float) -> LoginState:
        """Wait up to `seconds` for a pending login to finish; never cancels it."""
        task = self._task
        if task is not None and not task.done():
            try:
                await asyncio.wait_for(asyncio.shield(task), seconds)
            except (asyncio.TimeoutError, Exception):  # noqa: BLE001 - the outcome is in self.state
                pass
            await asyncio.sleep(0)  # let the done-callback record the outcome
        return self.state

    async def cancel(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
