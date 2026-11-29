"""MCP server: the only way agents reach telemetry, code and git. Read-only, role-checked, audited."""
import asyncio
import functools
import inspect
import os
import re
import subprocess
from pathlib import Path

import clickhouse_connect
import uvicorn
from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings

from aie import db, rag, security

REPOS = Path(os.environ.get("REPOS_ROOT", "/repos"))
MAX_TEXT = 6000
SHA = re.compile(r"^[0-9a-f]{7,40}$")
SCHEMA = """Tables (read-only, only this incident):
spans(ts DateTime64, phase 'before'|'after', trace_id, span_id, parent_id, service, name,
      kind 'Server'|'Client'|'Internal', duration_ms Float64, status 'Ok'|'Error'|'Unset',
      target String, peer String, http_status UInt16, wait_ms Float64)
logs(ts DateTime64, phase, trace_id, service, severity, body)
'before' is traffic on the last good revision, 'after' is the same traffic on the current deploy.
ClickHouse SQL. Useful: quantile(0.95)(duration_ms), countIf(status = 'Error')."""


class Denied(Exception):
    pass


class Verifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        claims = security.verify(token)
        if claims is None:
            return None
        return AccessToken(token="redacted", client_id=claims["role"], scopes=[], claims=claims)


def identity() -> dict:
    token = get_access_token()
    if token is None or not token.claims:
        raise Denied("not authenticated")
    return token.claims


class RoleServer(MCPServer):
    """Lists only the tools the caller's role may use."""

    async def list_tools(self):
        role = identity()["role"]
        return [t for t in await super().list_tools() if security.allowed(role, t.name)]


server = RoleServer(
    "incident-tools", token_verifier=Verifier(),
    auth=AuthSettings(issuer_url="http://coordinator", resource_server_url="http://mcp:8200/mcp",
                      validate_token_resource=False))


def log_call(claims, tool, allowed, args, error=None):
    with db.connect() as conn:
        db.audit(conn, "agent", f"tool:{tool}", role=claims.get("role"), incident=claims.get("incident"),
                 investigation=claims.get("investigation"), allowed=allowed,
                 args={k: str(v)[:800] for k, v in args.items()}, error=error)


def tool(fn):
    """Register a tool. Identity, permission and audit happen here, for every call."""
    @functools.wraps(fn)
    async def guarded(**kwargs):
        claims = identity()
        if not security.allowed(claims["role"], fn.__name__):
            await asyncio.to_thread(log_call, claims, fn.__name__, False, kwargs)
            raise Denied(f"role {claims['role']} may not use {fn.__name__}")
        error = None
        try:
            text = await asyncio.to_thread(fn, claims, **kwargs)
        except Exception as exc:
            error = text = f"error: {str(exc)[:600]}"
        await asyncio.to_thread(log_call, claims, fn.__name__, True, kwargs, error)
        return text if len(text) <= MAX_TEXT else text[:MAX_TEXT] + "\n... output cut"

    # The first parameter (claims) comes from the server and is hidden from the model.
    sig = inspect.signature(fn)
    guarded.__signature__ = sig.replace(parameters=list(sig.parameters.values())[1:])
    del guarded.__wrapped__
    guarded.__annotations__ = {k: v for k, v in fn.__annotations__.items() if k != "claims"}
    server.tool(description=fn.__doc__, structured_output=False)(guarded)
    return fn


def repo(claims) -> Path:
    path = (REPOS / claims["incident"]).resolve()
    if path.parent != REPOS.resolve():
        raise Denied("bad incident")
    return path


def git(claims, *args) -> str:
    out = subprocess.run(["git", "-c", "safe.directory=*", "-c", "core.hooksPath=/dev/null", "-C", str(repo(claims)),
                          *args], capture_output=True, text=True, timeout=20, encoding="utf-8",
                         env={"PATH": os.environ["PATH"], "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                              "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
    if out.returncode:
        raise ValueError(out.stderr.strip()[:300])
    return out.stdout


def clean_path(path: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or ".." in path or path.startswith(("/", "-")):
        raise ValueError("path must be relative to the repository")
    return path


@tool
def telemetry_schema(claims) -> str:
    """Describe the telemetry tables you can query."""
    return SCHEMA


@tool
def run_sql(claims, query: str) -> str:
    """Run one read-only ClickHouse SELECT over this incident's spans and logs. At most 60 rows return."""
    incident = claims["incident"]
    # Isolation is enforced by the database: a per-incident user with a row policy and readonly=1.
    client = clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "clickhouse"), database="telemetry",
        username=security.telemetry_user(incident), password=security.telemetry_password(incident),
        autogenerate_session_id=False)
    try:
        result = client.query(query)
    finally:
        client.close()
    rows = [" | ".join(result.column_names)] + [" | ".join(str(v)[:300] for v in r) for r in result.result_rows[:60]]
    return "\n".join(rows) + (f"\n({len(result.result_rows)} rows, 60 shown)" if len(result.result_rows) > 60 else "")


@tool
def search_code(claims, query: str) -> str:
    """Search code, configuration, migrations and runbooks of the current deploy."""
    with db.connect() as conn:
        rag.ensure_index(conn, claims["incident"], repo(claims))
        hits = rag.search(conn, claims["incident"], query)
    return "\n\n".join(f"{h['path']}:{h['line']}\n{h['body']}" for h in hits) or "no match"


@tool
def read_file(claims, path: str) -> str:
    """Read one file of the current deploy."""
    return git(claims, "show", f"main:{clean_path(path)}")


@tool
def read_contract(claims) -> str:
    """Read the service contract."""
    return git(claims, "show", "main:CONTRACT.md")


@tool
def git_log(claims) -> str:
    """List the commits in the deploy under investigation, newest first, with changed files."""
    with db.connect() as conn:
        row = conn.execute("SELECT good, head FROM incidents WHERE id = %s", (claims["incident"],)).fetchone()
    return git(claims, "log", "--format=%n%H %aI %an: %s", "--name-only", f"{row['good']}..{row['head']}")


@tool
def git_show(claims, sha: str) -> str:
    """Show one commit's message and diff."""
    if not SHA.match(sha):
        raise ValueError("sha must be a commit id")
    return git(claims, "show", "--format=%H%n%aI %an%n%s", sha)


def app():
    return server.streamable_http_app(
        stateless_http=True, json_response=True, host="0.0.0.0",
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))


if __name__ == "__main__":
    uvicorn.run(app(), host="0.0.0.0", port=8200, log_level="warning")
