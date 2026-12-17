import io
import logging

from eve_mcp.logging_setup import RedactingFilter


def emit(msg, *args):
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(RedactingFilter())
    log = logging.getLogger("redact-test")
    log.handlers = [handler]
    log.propagate = False
    log.warning(msg, *args)
    return buf.getvalue()


def test_redacts_bearer():
    out = emit("header Authorization: Bearer abc.def-ghi")
    assert "abc.def-ghi" not in out and "[REDACTED]" in out


def test_redacts_json_tokens():
    out = emit('body %s', '{"access_token": "AAA111", "refresh_token": "zzz999"}')
    assert "AAA111" not in out and "zzz999" not in out


def test_redacts_form_refresh_token():
    out = emit("grant_type=refresh_token&refresh_token=QwErTy123&client_id=x")
    assert "QwErTy123" not in out
    assert "client_id=x" in out


def test_redacts_jwt_shapes():
    out = emit("got eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJDSEFS.c2lnbmF0dXJl end")
    assert "eyJhbGci" not in out and "[REDACTED]" in out
