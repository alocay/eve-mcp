"""ESI error types. Messages never include request headers or tokens."""

from __future__ import annotations


class EsiError(Exception):
    def __init__(self, status: int, message: str, path: str):
        self.status = status
        self.message = message
        self.path = path
        super().__init__(f"ESI error {status} on {path}: {message}")


class EsiNotFound(EsiError):
    pass


class EsiForbidden(EsiError):
    pass


class EsiUnauthorized(EsiError):
    pass


class EsiUnavailable(EsiError):
    pass


def error_for(status: int, message: str, path: str) -> EsiError:
    cls = {404: EsiNotFound, 403: EsiForbidden, 401: EsiUnauthorized}.get(status)
    if cls is None:
        cls = EsiUnavailable if status >= 500 else EsiError
    return cls(status, message, path)
