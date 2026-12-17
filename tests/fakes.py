"""Shared test doubles."""

from eve_mcp.auth.provider import Character, CharacterNotFound
from eve_mcp.config import SCOPES

DEX = Character(2112000001, "Dexter Roark")


class FakeProvider:
    def __init__(self, scopes=SCOPES, chars=(DEX,)):
        self.scopes = frozenset(scopes)
        self.chars = list(chars)

    def list_characters(self):
        return list(self.chars)

    def get_character(self, name):
        if not name:
            return self.chars[0]
        for c in self.chars:
            if c.name.lower() == str(name).lower():
                return c
        raise CharacterNotFound(name, [c.name for c in self.chars])

    async def get_access_token(self, character_id):
        return "test-access-token"

    async def granted_scopes(self, character_id):
        return self.scopes

    def invalidate(self, character_id):
        pass
