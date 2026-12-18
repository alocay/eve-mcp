# eve-online-mcp

<!-- mcp-name: io.github.alocay/eve-online-mcp -->

[![CI](https://github.com/alocay/eve-mcp/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/alocay/eve-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/eve-online-mcp)](https://pypi.org/project/eve-online-mcp/)
[![Python](https://img.shields.io/badge/python-3.11%2B-blue)](https://pypi.org/project/eve-online-mcp/)

A local, **read-only** [MCP](https://modelcontextprotocol.io) server that lets your AI agent see your
EVE Online character's assets, blueprints, wallet, market orders, industry jobs and more, plus public
market data, through CCP's official ESI API.

- **Read-only.** It only ever *reads* from ESI. Nothing it does can change anything in the game.
- **Your login stays on your computer**, in your system's credential store. It is never sent anywhere
  except to CCP.
- Every ID in its output comes with a name (`Tritanium (34)`), so your agent never has to look things up.
- Works with any MCP client that runs local servers: Claude Desktop, Claude Code, Cursor, VS Code and others.

Unofficial community tool: not affiliated with or endorsed by CCP Games. EVE Online and ESI are CCP's.

## Quick start

1. **Install uv** (once). It runs eve-online-mcp and keeps it up to date.
   - Windows (PowerShell): `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`
   - macOS / Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`

   Then open a new terminal.
2. **Add eve-online-mcp to your MCP clients:**
   ```
   uvx eve-online-mcp install
   ```
   It finds Claude Desktop, Claude Code, Cursor and VS Code, shows what it will change, and asks
   before changing anything. Restart your client afterwards.
3. **Ask your agent: "log me into EVE".** Your browser opens EVE's login page; pick your character
   and approve. Then ask away: *"What are my open sell orders, and how do they compare to Jita?"*

The first start downloads CCP's static game data in the background (about a minute). Tools that need
it say so until it's ready.

## Other ways to install

**Claude Desktop bundle.** Download `eve-online-mcp-<version>.mcpb` from the
[latest release](https://github.com/alocay/eve-mcp/releases/latest) and open it. The bundle runs the
version it was built for; install a newer bundle to update.

**Command-line agents:**
```
claude mcp add --scope user --transport stdio eve-online -- uvx eve-online-mcp@latest serve
code --add-mcp "{\"name\":\"eve-online\",\"type\":\"stdio\",\"command\":\"uvx\",\"args\":[\"eve-online-mcp@latest\",\"serve\"]}"
```

**Any other client** (e.g. Windsurf): add a local (stdio) server with command `uvx` and arguments
`eve-online-mcp@latest serve`. In most JSON configs that looks like:
```json
{
  "mcpServers": {
    "eve-online": { "command": "uvx", "args": ["eve-online-mcp@latest", "serve"] }
  }
}
```
If the client can't find `uvx`, use its full path (`where uvx` on Windows, `which uvx` elsewhere).

**MCP Registry:** listed as `io.github.alocay/eve-online-mcp`, for clients that browse the
[MCP Registry](https://registry.modelcontextprotocol.io).

## Updates

Installs run `eve-online-mcp@latest`, so your client picks up new versions when it starts. To stay on one
version instead: `uvx eve-online-mcp install --version 0.1.0`. To remove eve-online-mcp: `uvx eve-online-mcp install --uninstall`.

## Privacy and what it can see

When you log in, EVE asks you to approve these read-only permissions:

| Scope | Used for |
|---|---|
| `esi-assets.read_assets.v1` | `get_assets` |
| `esi-wallet.read_character_wallet.v1` | wallet balance, journal, transactions |
| `esi-markets.read_character_orders.v1` | `get_my_orders` |
| `esi-industry.read_character_jobs.v1` | `get_industry_jobs` |
| `esi-characters.read_blueprints.v1` | `get_blueprints`, BPC runs in assets |
| `esi-markets.structure_markets.v1` | player-structure markets |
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

- Your login (an EVE refresh token) is stored in your system's credential store (Windows Credential
  Manager, macOS Keychain, or the Secret Service on Linux). If none is available, it goes in a file only
  your user can read. It is never printed or logged.
- The server talks only to CCP: `login.eveonline.com`, `esi.evetech.net` and `sde.evetech.net`.
- Ask your agent to **log you out**, or run `uvx eve-online-mcp logout`, to delete the stored login. You can
  also revoke access any time at <https://community.eveonline.com/support/third-party-applications/>.

Your data folder (settings, game data, fallback token file):
- Windows: `%USERPROFILE%\.eve-mcp`
- macOS: `~/Library/Application Support/eve-mcp`
- Linux: `$XDG_DATA_HOME/eve-mcp` (usually `~/.local/share/eve-mcp`)

## Settings (optional)

Nothing needs configuring. To add extras, create `config.toml` in your data folder:

```toml
default_character = "Your Main"            # used when you don't name a character
user_agent_contact = "you@example.com"     # optional: lets CCP contact you instead of the project

# Short names for player structures you trade in. broker_fee is the owner's broker fee
# (ESI does not expose it), used by get_trade_fees.
[structures]
"My market" = { id = 1035466617946, broker_fee = 0.01 }
```

Characters are added by logging in. Environment overrides: `EVE_MCP_CLIENT_ID`, `EVE_MCP_CONTACT`,
`EVE_MCP_HOME` (data folder), `EVE_MCP_CONFIG` (config file).

## Tools

Character tools take an optional `character` (defaults to your default character). Names or IDs are
accepted everywhere; `Jita 4-4`, `Amarr 8`, `Dodixie`, `Rens`, `Hek` and your structure nicknames
work as station names.

**Account**
- `login()`, `check_login()` (waits for the browser login to finish), `logout(character?)`, `list_characters()`, `server_status()`

**Character: trading**
- `get_wallet_balance`, `get_wallet_journal(days=30)`, `get_transactions(days=30)`
- `get_my_orders(include_history=false)`: open orders; optionally filled/expired/cancelled history
- `get_trade_fees(station)`: your sales tax and broker fee (skills + standings; structures from settings)
- `get_contracts(status="outstanding", type?)`

**Character: industry & assets**
- `get_assets(filter_name?, location?, category?, group?)`: grouped by location, containers resolved, BPC runs, m³
- `get_blueprints(filter_name?)`: BPO/BPC, runs, ME/TE, location; identical blueprints grouped with a count
- `get_industry_jobs(include_completed=false)`
- `get_mining_ledger(days=30)`, `get_planets()` (PI colonies, extractor expiry)

**Character: other**
- `get_fittings(filter_name?)`, `price_fitting(fitting, station=Jita 4-4)`
- `get_loyalty_points()`, `get_skill_queue()`, `get_location()`

**Public market & industry**
- `get_market_orders(type, region="The Forge", station="Jita IV - Moon 4 - Caldari Navy Assembly Plant", side="all", limit=20)`: `station="all"` for the whole region; PLEX automatically uses the global PLEX market
- `get_market_depth(type, quantity, side="sell")`: cost to buy / proceeds to sell a quantity now
- `get_market_history(type, region="The Forge", days=30)`
- `get_structure_market(structure, type?)`: player-structure markets you can access
- `get_adjusted_prices(types)`, `get_cost_indices(systems)`: job fee inputs
- `get_lp_offers(corporation, filter_name?, limit=20)`: LP store ranked by ISK/LP, estimated from CCP
  average prices, then the top offers priced exactly at Jita (shown ISK/LP is exact)
- `get_route(origin, destination, preference="shortest|safer|less_secure")`: jumps, security, recent kills

**Game data**
- `get_blueprint_materials(blueprint, runs=1, me?, te?, material_bonus=0)`: exact materials (ME and
  structure bonus applied), job time, skills; uses your best owned ME/TE by default
- `get_reprocessing(type, quantity=1, yield_pct?)`

**Helpers**
- `resolve_ids(names)`, `resolve_names(ids)`

## Troubleshooting

Ask your agent for **"eve server status"** first: it shows the version, data folder, logged-in
characters, where logins are stored, game data state, and the last login result.

- **eve-online doesn't show up in your client:** restart the client after installing. Check the client's MCP
  log (most clients capture each server's stderr; the server logs there only). If it says `uvx` was not
  found, run `uvx eve-online-mcp install` again (it writes uvx's full path), or put the full path in the config.
- **"Not logged in yet"**: ask your agent to log you in.
- **"Login expired or missing for <name>"**: log in again (happens if you changed your password,
  revoked the app, or haven't used it in a long time).
- **"Port 8765 is in use"**: another login is still waiting (in another app or terminal), or another
  program uses port 8765 (AnkiConnect uses it by default). Finish or close it and try again.
- **The login page shows an error, or nothing happens after approving:** ask again; the link works for
  5 minutes. `server_status` shows the last login error.
- **"Game data is downloading"**: wait a minute. **"Game data download failed"**: it retries on the next
  start, or run `uvx eve-online-mcp sde update` in a terminal.
- **"Game data outdated"**: run `uvx eve-online-mcp sde update`. If the server is running, the new data is
  applied the next time it starts.
- **"Structure <id> (no access)" / "No market access"**: your character has no docking/market access
  to that citadel.
- **The installer refused a config file ("not plain JSON")**: that file has comments; add the printed
  entry by hand.
- **Slow answers / pauses**: the server backs off when ESI's error or rate limits get low (HTTP
  420/429), to keep your IP from being blocked.
- **Fee numbers look off**: formulas are in `src/eve_mcp/core/fees.py` (one place); CCP occasionally
  changes them.

## Development

```
git clone https://github.com/alocay/eve-mcp
cd eve-mcp
python -m venv .venv
.venv/Scripts/python -m pip install -e ".[dev]"     # macOS/Linux: .venv/bin/python
.venv/Scripts/python -m pytest
```

Run your checkout from a client by pointing it at the venv's Python with arguments `-m eve_mcp serve`.

**Using your own EVE application** (instead of the shared one): register an app at
<https://developers.eveonline.com/applications> with connection type *Authentication & API Access*,
callback `http://localhost:8765/callback` and the scopes in the table above, then set its Client ID as
`client_id` in `config.toml` or `EVE_MCP_CLIENT_ID`. No secret key is needed: login uses PKCE.

Terminal commands: `eve-online-mcp login`, `eve-online-mcp whoami`, `eve-online-mcp logout`, `eve-online-mcp sde update|status`,
`eve-online-mcp install`, `eve-online-mcp --version`.

Live smoke test against real ESI (public tools only, no login needed): `python scripts/smoke.py --public`.

**Releasing:** on GitHub, Actions → Release → Run workflow (on `main`), and pick the version bump
(`none` releases the current version). It sets the version everywhere (`scripts/bump_version.py`), runs
the tests and builds, then waits for approval in the `pypi` environment. Once approved it commits the
version to `main`, tags `vX.Y.Z`, publishes to PyPI, attaches the `.mcpb` bundle to the GitHub release,
and updates the MCP Registry entry.

### Hosted mode (not built)

The tool layer is separated from the transport so a remote MCP server can be added later:
`src/eve_mcp/transports/http.py` documents the plan (Streamable HTTP with OAuth on the MCP endpoint,
per-user character provider, encrypted token store, Postgres static data, shared cache).
