from eve_mcp.config import Config
from eve_mcp.transports.stdio import build_services, open_static

from .static.test_repository_contract import build_sqlite


def test_open_static_none_without_db(tmp_path):
    cfg = Config(client_id="c", user_agent_contact="x", home=tmp_path)
    assert open_static(cfg) is None


def test_open_static_promotes_pending(tmp_path):
    cfg = Config(client_id="c", user_agent_contact="x", home=tmp_path)
    (tmp_path / "sde").mkdir()
    build_sqlite(tmp_path / "sde" / "static.next.db")
    repo = open_static(cfg)
    assert repo is not None and repo.type_name(34) == "Tritanium"
    assert not (tmp_path / "sde" / "static.next.db").exists()
    repo.close()


async def test_build_services_wires_static(tmp_path):
    cfg = Config(client_id="c", user_agent_contact="x", home=tmp_path)
    (tmp_path / "sde").mkdir()
    build_sqlite(tmp_path / "sde" / "static.db")
    svc = build_services(cfg)
    assert svc.static is not None and svc.names.static is svc.static
    await svc.esi.aclose()
    svc.static.close()
