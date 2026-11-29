"""Signed role tokens. The coordinator issues them; the MCP server is the only place they are trusted.

A token fixes role, incident and investigation. Tools read these from the token, so nothing a model
writes in its arguments can change who it is or which incident it can see.
"""
import base64
import hashlib
import hmac
import json
import os
import time

# What each role may call. Anything missing here is refused by the server.
PERMISSIONS = {
    "investigator": {"telemetry_schema", "run_sql", "search_code", "read_file", "git_log", "git_show"},
    "baseline": {"telemetry_schema", "run_sql", "search_code", "read_file", "git_log", "git_show", "read_contract"},
    "experimenter": {"git_log"},
    "fixer": {"read_file", "search_code", "git_show", "git_log"},
    "attacker": {"read_contract"},
}


def _key() -> bytes:
    key = os.environ["MCP_SIGNING_KEY"]
    if len(key) < 24:
        raise RuntimeError("MCP_SIGNING_KEY is too short")
    return key.encode()


def issue(role: str, incident: str, investigation: int, ttl: int = 6 * 3600) -> str:
    if role not in PERMISSIONS:
        raise ValueError("unknown role")
    body = base64.urlsafe_b64encode(json.dumps(
        {"role": role, "incident": incident, "investigation": investigation,
         "exp": int(time.time()) + ttl}).encode()).decode()
    return f"{body}.{hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()}"


def verify(token: str) -> dict | None:
    try:
        body, signature = token.split(".")
        if not hmac.compare_digest(signature, hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()):
            return None
        claims = json.loads(base64.urlsafe_b64decode(body))
    except (ValueError, TypeError):
        return None
    if claims["exp"] < time.time() or claims["role"] not in PERMISSIONS:
        return None
    return claims


def allowed(role: str, tool: str) -> bool:
    return tool in PERMISSIONS.get(role, set())


def telemetry_password(incident: str) -> str:
    return hmac.new(_key(), f"ch:{incident}".encode(), hashlib.sha256).hexdigest()


def telemetry_user(incident: str) -> str:
    return "ro_" + incident.replace("-", "_")
