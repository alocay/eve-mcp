"""Refresh-token storage: Windows Credential Manager via keyring, user-only file fallback."""

from __future__ import annotations

import getpass
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Protocol

import keyring
import keyring.errors

log = logging.getLogger(__name__)

SERVICE = "eve-mcp"


class TokenStore(Protocol):
    def get_refresh(self, character_id: int) -> str | None: ...

    def set_refresh(self, character_id: int, token: str) -> None: ...

    def delete(self, character_id: int) -> None: ...


class KeyringTokenStore:
    kind = "Windows Credential Manager (keyring)"

    def __init__(self, service: str = SERVICE):
        self.service = service

    def _user(self, character_id: int) -> str:
        return f"refresh:{character_id}"

    def get_refresh(self, character_id: int) -> str | None:
        return keyring.get_password(self.service, self._user(character_id))

    def set_refresh(self, character_id: int, token: str) -> None:
        keyring.set_password(self.service, self._user(character_id), token)

    def delete(self, character_id: int) -> None:
        try:
            keyring.delete_password(self.service, self._user(character_id))
        except keyring.errors.PasswordDeleteError:
            pass


class FileTokenStore:
    kind = "user-only file"

    def __init__(self, path: Path):
        self.path = Path(path)

    def _load(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8") or "{}")

    def _save(self, data: dict[str, str]) -> None:
        """Write to a user-only temp file in the same folder, then atomically replace the real file."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.unlink(missing_ok=True)
        tmp.touch()
        _restrict_to_user(tmp)
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, self.path)

    def get_refresh(self, character_id: int) -> str | None:
        return self._load().get(str(character_id))

    def set_refresh(self, character_id: int, token: str) -> None:
        data = self._load()
        data[str(character_id)] = token
        self._save(data)

    def delete(self, character_id: int) -> None:
        data = self._load()
        if data.pop(str(character_id), None) is not None:
            self._save(data)


def _restrict_to_user(path: Path) -> None:
    try:
        if sys.platform == "win32":
            user = os.environ.get("USERNAME") or getpass.getuser()
            subprocess.run(
                ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
                check=True,
                capture_output=True,
            )
        else:
            os.chmod(path, 0o600)
    except Exception as exc:  # noqa: BLE001 - best effort, but tell the user
        log.warning("Could not restrict permissions on %s: %s", path, type(exc).__name__)


def default_token_store(home: Path) -> TokenStore:
    probe_user = "probe:eve-mcp"
    try:
        keyring.set_password(SERVICE, probe_user, "probe")
        ok = keyring.get_password(SERVICE, probe_user) == "probe"
        try:
            keyring.delete_password(SERVICE, probe_user)
        except Exception:  # noqa: BLE001
            pass
        if ok:
            return KeyringTokenStore()
    except (keyring.errors.KeyringError, RuntimeError, OSError) as exc:
        log.warning("Keyring unavailable (%s); storing tokens in a user-only file", type(exc).__name__)
    else:
        log.warning("Keyring unavailable (probe failed); storing tokens in a user-only file")
    return FileTokenStore(home / "tokens.json")
