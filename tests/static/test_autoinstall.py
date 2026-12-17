import asyncio
import shutil

import httpx
import respx

from eve_mcp.config import load_config
from eve_mcp.static.autoinstall import SdeState, acquire_lock, ensure_static, release_lock
from eve_mcp.static.updater import INDEX_URL, update
from eve_mcp.static.writer import SqliteWriter

from .test_updater import mock_sde


def _lock_is_free(path):
    h = acquire_lock(path)
    if h is None:
        return False
    release_lock(h)
    return True


class Names:
    static = None


class Svc:
    def __init__(self):
        self.static = None
        self.names = Names()
        self.sde_state = SdeState("missing")


def cfg_in(tmp_path):
    cfg = load_config(tmp_path / "home" / "config.toml")
    cfg.home = tmp_path / "home"
    return cfg


@respx.mock
async def test_autoinstall_installs_and_attaches(tmp_path):
    mock_sde()
    cfg, svc = cfg_in(tmp_path), Svc()
    async with httpx.AsyncClient() as http:
        await ensure_static(cfg, svc, http)
    assert svc.sde_state.status == "installed"
    assert svc.static is not None and svc.names.static is svc.static
    assert svc.static.type_name(34) == "Tritanium"
    assert _lock_is_free(cfg.home / "sde" / ".install.lock")
    svc.static.close()


async def test_second_process_waits_on_lock(tmp_path):
    ref = tmp_path / "ref" / "static.db"
    with respx.mock:
        mock_sde()
        async with httpx.AsyncClient() as http:
            await update(http, SqliteWriter(ref), progress=lambda s: None, workdir=tmp_path / "dl")
    cfg, svc = cfg_in(tmp_path), Svc()
    sde = cfg.home / "sde"
    sde.mkdir(parents=True)
    held = acquire_lock(sde / ".install.lock")  # another live process is installing
    assert held is not None

    async def other_process_finishes():
        await asyncio.sleep(0.3)
        assert svc.sde_state.status == "downloading"
        shutil.copy(ref, sde / "static.db")
        release_lock(held)

    with respx.mock(assert_all_called=False) as mock:
        routes = mock_sde()
        async with httpx.AsyncClient() as http:
            await asyncio.gather(ensure_static(cfg, svc, http, poll=0.05), other_process_finishes())
        assert mock.calls.call_count == 0 and all(r.call_count == 0 for r in routes.values())
    assert svc.sde_state.status == "installed" and svc.static.type_name(34) == "Tritanium"
    svc.static.close()


@respx.mock
async def test_failure_sets_failed_state(tmp_path):
    respx.get(INDEX_URL).mock(return_value=httpx.Response(503))
    cfg, svc = cfg_in(tmp_path), Svc()
    async with httpx.AsyncClient() as http:
        await ensure_static(cfg, svc, http)
    assert svc.sde_state.status == "failed" and "503" in svc.sde_state.detail
    assert svc.static is None
    assert _lock_is_free(cfg.home / "sde" / ".install.lock")


async def test_already_installed_is_noop(tmp_path):
    cfg, svc = cfg_in(tmp_path), Svc()
    svc.static = object()
    async with httpx.AsyncClient() as http:
        await ensure_static(cfg, svc, http)
    assert svc.sde_state.status == "installed"


@respx.mock
async def test_lock_file_left_by_killed_process_does_not_block(tmp_path):
    """A download killed mid-way leaves the lock file but no live lock: the next start installs at once."""
    mock_sde()
    cfg, svc = cfg_in(tmp_path), Svc()
    sde = cfg.home / "sde"
    sde.mkdir(parents=True)
    (sde / ".install.lock").write_text("pid 424242\n", encoding="utf-8")  # fresh mtime, owner gone
    async with httpx.AsyncClient() as http:
        await asyncio.wait_for(ensure_static(cfg, svc, http, poll=0.05), timeout=30)
    assert svc.sde_state.status == "installed"
    svc.static.close()
