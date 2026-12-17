# eve-mcp

A small, local, **read-only** [MCP](https://modelcontextprotocol.io) server that lets any MCP-capable
AI agent or app see your EVE Online character's industry, trading and logistics data, plus public
market data — through CCP's official ESI API.

- Runs on your PC over stdio; your MCP client starts it.
- Read-only: it only ever *reads* from ESI. Nothing it does can change anything in game.
- Every ID in its output comes with a name (`Tritanium (34)`), so your agent never has to look things up.
- Tokens live in Windows Credential Manager and are never printed or logged.

## 1. Install

Requires Python 3.11+.

```powershell
cd B:\Code\eve-mcp
py -3 -m venv .venv
.venv\Scripts\python -m pip install -e .
```

## 2. Register an EVE application

1. Go to <https://developers.eveonline.com/applications> and log in.
2. **Create New Application**.
   - Name/description: anything (e.g. "My EVE MCP").
   - Connection type: **Authentication & API Access**.
   - **Callback URL:** `http://localhost:8765/callback`
   - **Permissions (scopes)** — tick exactly these (all read-only):

| Scope | Used for |
|---|---|
| `esi-assets.read_assets.v1` | `get_assets` |
| `esi-wallet.read_character_wallet.v1` | wallet balance, journal, transactions |
| `esi-markets.read_character_orders.v1` | `get_my_orders` |
| `esi-industry.read_character_jobs.v1` | `get_industry_jobs` |
| `esi-characters.read_blueprints.v1` | `get_blueprints`, BPC runs in assets |
| `esi-markets.structure_markets.v1` | player-structure markets (e.g. Amamake) |
| `esi-universe.read_structures.v1` | names of citadels in assets/orders |
| `esi-fittings.read_fittings.v1` | `get_fittings`, `price_fitting` |
| `esi-skills.read_skills.v1` | trade fee calculation |
| `esi-skills.read_skillqueue.v1` | `get_skill_queue` |
| `esi-characters.read_standings.v1` | trade fee calculation |
| `esi-contracts.read_character_contracts.v1` | `get_contracts` |
| `esi-industry.read_character_mining.v1` | `get_mining_ledger` |
| `esi-planets.manage_planets.v1` | `get_planets` (only read routes are used, despite the name) |
| `esi-characters.read_loyalty.v1` | `get_loyalty_points` |
| `esi-location.read_location.v1` | `get_location` |
| `esi-search.search_structures.v1` | "did you mean" suggestions for misspelled names |

3. Save, then copy the **Client ID**. (There is a secret key too; this app does **not** need it —
   it uses PKCE.)

## 3. Configure

Create `%APPDATA%\eve-mcp\config.toml`:

```toml
client_id = "your-client-id-here"
user_agent_contact = "you@example.com"   # sent to CCP in the User-Agent, as ESI asks
default_character = "Dexter Roark"

# Optional: short names for player structures you trade in.
# broker_fee is the structure owner's broker fee (ESI does not expose it), used by get_trade_fees.
[structures]
"Amamake market" = { id = 1035466617946, broker_fee = 0.01 }
```

Environment overrides: `EVE_MCP_CLIENT_ID`, `EVE_MCP_CONTACT`, `EVE_MCP_HOME` (folder),
`EVE_MCP_CONFIG` (file).

## 4. Log in (once per character)

```powershell
.venv\Scripts\python -m eve_mcp login
```

Your browser opens EVE's login page; pick the character and approve. The refresh token is stored in
Windows Credential Manager (entry `eve-mcp`). Run `login` again to add another character or to
re-grant scopes. Other commands:

```powershell
.venv\Scripts\python -m eve_mcp whoami      # characters, granted scopes (never tokens)
.venv\Scripts\python -m eve_mcp logout      # delete stored login(s)
```

## 5. Install static game data (SDE)

ESI no longer serves static universe data (stations, systems, security, blueprints...), so the
server keeps a local copy of the parts it needs from CCP's official Static Data Export:

```powershell
.venv\Scripts\python -m eve_mcp sde update    # downloads ~220 MB once, keeps a ~15 MB database
.venv\Scripts\python -m eve_mcp sde status    # installed vs latest build
```

It is stored in `%APPDATA%\eve-mcp\sde\static.db`. Re-run `sde update` after game patches; tool
output tells you when a newer build is out (the server checks CCP's build number at startup and never
downloads on its own). Without it, the server still works but cannot map stations to regions, show
system security, blueprint materials, reprocessing, PI schematic names or asset categories.

## 6. Connect your MCP client

Any client that supports local (stdio) MCP servers can use it. It needs two things:

- **Command:** the venv's Python, e.g. `C:\path\to\eve-mcp\.venv\Scripts\python.exe`
- **Arguments:** `-m eve_mcp serve`

Most clients take a JSON entry like this (Claude Desktop's `claude_desktop_config.json`, Cursor's
`mcp.json` and others use this shape):

```json
{
  "mcpServers": {
    "eve": {
      "command": "C:\\path\\to\\eve-mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "eve_mcp", "serve"]
    }
  }
}
```

Command-line agents usually have an add command, e.g. Claude Code:

```powershell
claude mcp add eve -- C:\path\to\eve-mcp\.venv\Scripts\python.exe -m eve_mcp serve
```

Restart or reload your client, then try: *"What are my open sell orders and how do they compare to
Jita prices?"*

## Tools

Authenticated tools take an optional `character` (defaults to `default_character`). Names or IDs
are accepted everywhere; `Jita 4-4`, `Amarr 8`, `Dodixie`, `Rens`, `Hek` and your configured
structure aliases work as station names.

**Character — trading**
- `get_wallet_balance`, `get_wallet_journal(days=30)`, `get_transactions(days=30)`
- `get_my_orders(include_history=false)` — open orders; optionally filled/expired/cancelled history
- `get_trade_fees(station)` — your sales tax and broker fee (skills + standings; structures from config)
- `get_contracts(status="outstanding", type?)`

**Character — industry & assets**
- `get_assets(filter_name?, location?, category?, group?)` — grouped by location, containers resolved, BPC runs, m³
- `get_blueprints(filter_name?)` — BPO/BPC, runs, ME/TE, location
- `get_industry_jobs(include_completed=false)`
- `get_mining_ledger(days=30)`, `get_planets()` (PI colonies, extractor expiry)

**Character — other**
- `get_fittings(filter_name?)`, `price_fitting(fitting, station=Jita 4-4)`
- `get_loyalty_points()`, `get_skill_queue()`, `get_location()`

**Public market & industry**
- `get_market_orders(type, region="The Forge", station="Jita IV - Moon 4 - Caldari Navy Assembly Plant", side="all", limit=20)` — `station="all"` for the whole region; PLEX automatically uses the global PLEX market
- `get_market_depth(type, quantity, side="sell")` — cost to buy / proceeds to sell a quantity now
- `get_market_history(type, region="The Forge", days=30)`
- `get_structure_market(structure, type?)` — player-structure markets you can access
- `get_adjusted_prices(types)`, `get_cost_indices(systems)` — job fee inputs
- `get_lp_offers(corporation, filter_name?, limit=20)` — LP store ranked by ISK/LP: estimated from CCP average
  prices, then the top offers priced exactly at Jita (shown ISK/LP is exact)
- `get_route(origin, destination, preference="shortest|safer|less_secure")` — jumps, security, recent kills

**Static data (needs `sde update`)**
- `get_blueprint_materials(blueprint, runs=1, me?, te?, material_bonus=0)` — exact materials (ME and
  structure bonus applied), job time, skills; uses your best owned ME/TE by default
- `get_reprocessing(type, quantity=1, yield_pct?)`

**Helpers**
- `list_characters`, `resolve_ids(names)`, `resolve_names(ids)`

## Troubleshooting

- **Server not showing up in your client:** check the client's MCP log (most clients capture each
  server's stderr). The server logs to stderr only; tokens are redacted. To test it by hand, run
  `python -m eve_mcp serve`: it should wait silently for MCP messages on stdin.
- **"Missing client_id, user_agent_contact"**: fill in `config.toml` (step 3).
- **"Login expired or missing for <name>"**: run `python -m eve_mcp login` again (happens if you
  changed your password, revoked the app, or haven't used it in a long time).
- **"<name>'s login lacks scope …"**: you logged in before that scope was added to the app; tick it
  at developers.eveonline.com and run `login` again.
- **"Structure <id> (no access)" / "No market access"**: your character has no docking/market access
  to that citadel, or the structure scopes were not granted.
- **Keyring unavailable warning**: tokens are stored in `%APPDATA%\eve-mcp\tokens.json`
  instead, readable only by your Windows user.
- **Slow answers / pauses**: the server backs off when ESI's error or rate limits get low (HTTP
  420/429). That's deliberate, to keep your IP from being blocked.
- **"Static data not installed" / "SDE outdated"**: run `python -m eve_mcp sde update`. If the server is
  running, the new data is staged and applied the next time the server starts.
- **Station shown in the wrong region / no orders**: install static data (step 5).
- **Fee numbers look off**: formulas are in `src/eve_mcp/core/fees.py` (one place); CCP occasionally
  changes them.
- **Login sits waiting / EVE shows "The requested '…' scope is not valid"**: that scope isn't enabled
  on your app. Tick it at developers.eveonline.com, save, wait a few minutes, retry. Press Ctrl+C to
  stop waiting (login gives up by itself after 2 minutes; `--timeout <seconds>` to change).
- **Port 8765 in use during login**: close whatever uses it (or a stuck previous login) and retry.

## Development

```powershell
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

Live smoke test against real ESI (public tools only, no login needed): `python scripts/smoke.py --public`.

Design: `docs/superpowers/specs/2026-12-17-eve-mcp-design.md`.

### Hosted mode (not built)

The tool layer is separated from the transport so a remote MCP server can be added later:
`src/eve_mcp/transports/http.py` documents the plan (Streamable HTTP with OAuth on the MCP endpoint,
per-user character provider, encrypted token store, Postgres static data, shared cache).
