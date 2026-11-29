"""Copy captured telemetry into per-incident rows with database-enforced isolation."""
import os
import time

import clickhouse_connect

from aie import security

TABLES = """
CREATE DATABASE IF NOT EXISTS telemetry;
CREATE TABLE IF NOT EXISTS telemetry.spans (incident String, ts DateTime64(6), phase String, trace_id String,
  span_id String, parent_id String, service String, name String, kind String, duration_ms Float64, status String,
  target String, peer String, http_status UInt16, wait_ms Float64) ENGINE = MergeTree ORDER BY (incident, ts);
CREATE TABLE IF NOT EXISTS telemetry.logs (incident String, ts DateTime64(6), phase String, trace_id String,
  service String, severity String, body String) ENGINE = MergeTree ORDER BY (incident, ts);
"""
ENV = "ResourceAttributes['deployment.environment']"


def client():
    return clickhouse_connect.get_client(
        host=os.environ.get("CLICKHOUSE_HOST", "clickhouse"), username="admin",
        password=os.environ["CLICKHOUSE_PASSWORD"], autogenerate_session_id=False)


def prepare(ch, incident: str):
    for statement in TABLES.split(";"):
        if statement.strip():
            ch.command(statement)
    for table in ("spans", "logs"):
        ch.command(f"DELETE FROM telemetry.{table} WHERE incident = {{i:String}}", parameters={"i": incident})
    for table in ("otel_traces", "otel_logs"):
        if ch.command(f"EXISTS TABLE otel.{table}"):
            ch.command(f"DELETE FROM otel.{table} WHERE {ENV} = {{i:String}}", parameters={"i": incident})
    user = security.telemetry_user(incident)
    ch.command(f"CREATE USER OR REPLACE {user} IDENTIFIED BY '{security.telemetry_password(incident)}' "
               "SETTINGS readonly = 1, max_execution_time = 10, max_result_rows = 2000, "
               "max_memory_usage = 200000000, result_overflow_mode = 'break'")
    for table in ("spans", "logs"):
        ch.command(f"GRANT SELECT ON telemetry.{table} TO {user}")
        ch.command(f"CREATE ROW POLICY OR REPLACE p_{user} ON telemetry.{table} "
                   f"USING incident = '{incident}' TO {user}")
        # Without a policy for everyone else, the admin that loads data would see no rows.
        ch.command(f"CREATE ROW POLICY IF NOT EXISTS p_admin ON telemetry.{table} USING 1 TO admin")


def load(ch, incident: str):
    """Wait for the collector to finish writing, then copy."""
    last = -1
    for _ in range(40):
        now = ch.command(f"SELECT count() FROM otel.otel_traces WHERE {ENV} = {{i:String}}",
                         parameters={"i": incident}) if ch.command("EXISTS TABLE otel.otel_traces") else 0
        if now and now == last:
            break
        last = now
        time.sleep(3)
    p = {"i": incident}
    ch.command(f"""INSERT INTO telemetry.spans SELECT {{i:String}}, Timestamp, ResourceAttributes['service.version'],
        TraceId, SpanId, ParentSpanId, ServiceName, SpanName, SpanKind, Duration / 1e6, StatusCode,
        SpanAttributes['http.target'], SpanAttributes['peer.service'],
        toUInt16OrZero(SpanAttributes['http.status_code']), toFloat64OrZero(SpanAttributes['db.wait_ms'])
        FROM otel.otel_traces WHERE {ENV} = {{i:String}}""", parameters=p)
    ch.command(f"""INSERT INTO telemetry.logs SELECT {{i:String}}, Timestamp, ResourceAttributes['service.version'],
        TraceId, ServiceName, SeverityText, Body FROM otel.otel_logs WHERE {ENV} = {{i:String}}""", parameters=p)
    return ch.command("SELECT count() FROM telemetry.spans WHERE incident = {i:String}", parameters=p)
