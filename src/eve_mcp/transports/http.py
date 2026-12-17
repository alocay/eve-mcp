"""Placeholder for a future hosted (remote) MCP server over Streamable HTTP. NOT BUILT.

Intended design, reusing everything below `tools/` unchanged:

* Transport: `build_app(services).run("streamable-http")` (MCPServer supports it), behind
  HTTPS, with the MCP endpoint protected by OAuth 2.1 (MCPServer `auth=` / `token_verifier=`).
* RemoteCharacterProvider: implements `CharacterProvider`; maps the authenticated MCP user
  (from the OAuth token on each request) to *their* EVE characters only.
* EncryptedDbTokenStore: implements `TokenStore`; refresh tokens encrypted at rest
  (envelope encryption, key from a KMS/secret store), rows keyed by (user, character).
* PostgresStaticData: implements `StaticDataRepository` against a hosted DB, loaded by the
  same SDE reader via a Postgres `StaticDataWriter`.
* Shared caches: `ResponseCache` backed by Redis or similar; cache keys already include
  the character ID, so users never see each other's data.
* EVE SSO callback becomes a public HTTPS URL; login moves into a web flow.
"""

from __future__ import annotations


def run_http(*_args, **_kwargs) -> None:
    raise NotImplementedError("Hosted mode is not built yet; see eve_mcp.transports.http docstring")
