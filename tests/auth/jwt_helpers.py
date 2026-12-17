"""Test-only helpers: RSA key, JWKS document, and EVE-style JWT minting."""

import json
import time

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

KID = "JWT-Signature-Key"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def jwks() -> dict:
    jwk = json.loads(RSAAlgorithm.to_jwk(_KEY.public_key()))
    jwk.update({"kid": KID, "alg": "RS256", "use": "sig"})
    return {"keys": [jwk]}


def mint(
    character_id: int = 2112000001,
    name: str = "Dexter Roark",
    client_id: str = "client-abc",
    scopes=("esi-wallet.read_character_wallet.v1",),
    exp_in: int = 1200,
    iss: str = "https://login.eveonline.com",
    aud=None,
    now: float | None = None,
) -> str:
    now = now or time.time()
    claims = {
        "sub": f"CHARACTER:EVE:{character_id}",
        "name": name,
        "scp": list(scopes) if len(scopes) != 1 else scopes[0],
        "iss": iss,
        "aud": aud if aud is not None else [client_id, "EVE Online"],
        "exp": int(now + exp_in),
        "iat": int(now),
    }
    return jwt.encode(claims, _KEY, algorithm="RS256", headers={"kid": KID})
