"""Application database: durable steps, job queue, audit log."""
import os
from contextlib import contextmanager

import psycopg
import psycopg.sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

SCHEMA = """
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS incidents (
    id text PRIMARY KEY, status text NOT NULL DEFAULT 'new', signal jsonb, good text, head text,
    script text, before jsonb, after jsonb, commits jsonb, created_at timestamptz DEFAULT now());
CREATE TABLE IF NOT EXISTS investigations (
    id bigserial PRIMARY KEY, incident_id text REFERENCES incidents, mode text NOT NULL,
    status text NOT NULL DEFAULT 'queued', note text, model text, tokens_in bigint DEFAULT 0,
    tokens_out bigint DEFAULT 0, cost_usd numeric DEFAULT 0, llm_calls int DEFAULT 0, outcome jsonb,
    active_seconds double precision DEFAULT 0, batch text,
    created_at timestamptz DEFAULT now(), started_at timestamptz, finished_at timestamptz);
CREATE TABLE IF NOT EXISTS steps (
    investigation_id bigint REFERENCES investigations, key text, output jsonb,
    started_at timestamptz DEFAULT now(), finished_at timestamptz, PRIMARY KEY (investigation_id, key));
CREATE TABLE IF NOT EXISTS agent_events (
    investigation_id bigint, step text, seq int, kind text, payload jsonb, created_at timestamptz DEFAULT now(),
    PRIMARY KEY (investigation_id, step, seq));
CREATE TABLE IF NOT EXISTS hypotheses (
    id bigserial PRIMARY KEY, investigation_id bigint REFERENCES investigations, rank int, title text,
    mechanism text, prediction text, suspects jsonb, evidence jsonb, label text DEFAULT 'UNTESTED',
    UNIQUE (investigation_id, rank));
CREATE TABLE IF NOT EXISTS jobs (
    id bigserial PRIMARY KEY, investigation_id bigint, key text, kind text NOT NULL, request jsonb NOT NULL,
    status text NOT NULL DEFAULT 'queued', plan jsonb, output jsonb, error text, attempts int DEFAULT 0,
    created_at timestamptz DEFAULT now(), started_at timestamptz, finished_at timestamptz,
    UNIQUE (investigation_id, key));
CREATE TABLE IF NOT EXISTS runs (
    job_id bigint REFERENCES jobs, condition text, rep int, present boolean, value double precision,
    attempts int, tree text, result jsonb, created_at timestamptz DEFAULT now(),
    PRIMARY KEY (job_id, condition, rep));
CREATE TABLE IF NOT EXISTS fixes (
    id bigserial PRIMARY KEY, investigation_id bigint REFERENCES investigations, round int, kind text,
    summary text, diff text, request jsonb, verify jsonb, attacks jsonb, status text DEFAULT 'draft',
    branch text, pr_title text, pr_body text, decided_by text, decided_at timestamptz,
    UNIQUE (investigation_id, round));
CREATE TABLE IF NOT EXISTS audit (
    id bigserial PRIMARY KEY, at timestamptz DEFAULT now(), actor text, role text, incident_id text,
    investigation_id bigint, action text, allowed boolean, detail jsonb);
CREATE TABLE IF NOT EXISTS chunks (
    incident_id text, path text, line int, body text, embedding vector(384), PRIMARY KEY (incident_id, path, line));
ALTER TABLE investigations ADD COLUMN IF NOT EXISTS active_seconds double precision DEFAULT 0;
ALTER TABLE investigations ADD COLUMN IF NOT EXISTS batch text;
CREATE INDEX IF NOT EXISTS chunks_text ON chunks USING gin (to_tsvector('english', body));
"""


def url() -> str:
    return os.environ["AIE_DATABASE_URL"]


@contextmanager
def connect():
    with psycopg.connect(url(), row_factory=dict_row, autocommit=True) as conn:
        yield conn


def init(mcp_password: str | None = None):
    with connect() as c:
        c.execute("SELECT pg_advisory_lock(7)")
        c.execute(SCHEMA)
        if mcp_password:
            # The MCP process may only add audit rows and keep the search index.
            if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = 'mcp'").fetchone():
                c.execute("CREATE ROLE mcp LOGIN")
            c.execute(psycopg.sql.SQL("ALTER ROLE mcp PASSWORD {}").format(psycopg.sql.Literal(mcp_password)))
            c.execute("GRANT INSERT ON audit TO mcp; GRANT USAGE ON SEQUENCE audit_id_seq TO mcp; "
                      "GRANT SELECT, INSERT, DELETE ON chunks TO mcp; GRANT SELECT ON incidents TO mcp")
        c.execute("SELECT pg_advisory_unlock(7)")


def clean(value):
    """Postgres json cannot hold NUL characters, and untrusted text may contain them."""
    if isinstance(value, str):
        return value.replace(chr(0), "")
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items()}
    return [clean(v) for v in value] if isinstance(value, (list, tuple)) else value


def audit(conn, actor, action, *, role=None, incident=None, investigation=None, allowed=True, **detail):
    conn.execute("INSERT INTO audit (actor, role, incident_id, investigation_id, action, allowed, detail) "
                 "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                 (actor, role, incident, investigation, action, allowed, Jsonb(clean(detail))))


__all__ = ["Jsonb", "audit", "clean", "connect", "init"]
