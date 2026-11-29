"""Shared plumbing: config, database pool, HTTP client, telemetry."""
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import asyncpg
import httpx
import yaml
from fastapi import FastAPI, Request
from opentelemetry import propagate, trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SERVICE = os.environ["SERVICE"]
CONFIG = yaml.safe_load((Path("config") / f"{SERVICE}.yaml").read_text())
URLS = {n: f"http://{n}:8000" for n in ("catalog", "cart", "checkout", "payments")}
log = logging.getLogger("shop")
tracer = trace.get_tracer("shop")


class OtlpLogs(logging.Handler):
    """Forward log records to the collector with the active trace id."""

    def __init__(self, provider):
        super().__init__(logging.INFO)
        self.logger = provider.get_logger("shop")

    def emit(self, record):
        from opentelemetry._logs import SeverityNumber
        severity = {"INFO": SeverityNumber.INFO, "WARNING": SeverityNumber.WARN}.get(
            record.levelname, SeverityNumber.ERROR)
        self.logger.emit(timestamp=time.time_ns(), severity_text=record.levelname,
                         severity_number=severity, body=record.getMessage())


def setup_telemetry():
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    resource = Resource.create({
        "service.name": SERVICE,
        "deployment.environment": os.environ.get("DEPLOY_ENV", "dev"),
        "service.version": os.environ.get("REVISION", "unknown"),
    })
    provider = TracerProvider(resource=resource)
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk._logs import LoggerProvider
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor

        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(), schedule_delay_millis=500))
        logs = LoggerProvider(resource=resource)
        logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(), schedule_delay_millis=500))
        log.addHandler(OtlpLogs(logs))
    trace.set_tracer_provider(provider)


def make_app(database=True):
    setup_telemetry()

    @asynccontextmanager
    async def lifespan(app):
        app.state.http = httpx.AsyncClient(limits=httpx.Limits(max_connections=200))
        app.state.pool = None
        if database:
            app.state.pool = await asyncpg.create_pool(
                os.environ["DATABASE_URL"], min_size=1, max_size=CONFIG["pool_max"], command_timeout=10)
        yield
        await app.state.http.aclose()
        if app.state.pool:
            app.state.pool.terminate()

    app = FastAPI(lifespan=lifespan)

    @app.middleware("http")
    async def traced(request: Request, call_next):
        if request.url.path == "/health":
            return await call_next(request)
        ctx = propagate.extract(dict(request.headers))
        name = f"{request.method} {request.url.path.split('/')[1 if SERVICE != 'gateway' else 2]}"
        with tracer.start_as_current_span(name, context=ctx, kind=trace.SpanKind.SERVER) as span:
            span.set_attribute("http.target", request.url.path)
            response = await call_next(request)
            span.set_attribute("http.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(trace.StatusCode.ERROR)
            return response

    @app.get("/health")
    async def health():
        return {"ok": True}

    return app


async def acquire(app):
    """Take a connection from the pool. Waiting time is visible in traces."""
    with tracer.start_as_current_span("db.acquire") as span:
        started = time.perf_counter()
        try:
            conn = await app.state.pool.acquire(timeout=CONFIG["acquire_timeout_s"])
        except TimeoutError:
            log.error("timed out waiting for a database connection")
            raise
        span.set_attribute("db.wait_ms", round((time.perf_counter() - started) * 1000, 1))
    return conn


@asynccontextmanager
async def db(app):
    conn = await acquire(app)
    try:
        yield conn
    finally:
        await app.state.pool.release(conn)


def query(name):
    return tracer.start_as_current_span(f"db.{name}", kind=trace.SpanKind.CLIENT)


async def call(app, method, service, path, timeout_s, **kwargs):
    """Call another service with trace propagation."""
    with tracer.start_as_current_span(f"call {service}", kind=trace.SpanKind.CLIENT) as span:
        span.set_attribute("peer.service", service)
        span.set_attribute("http.target", path)
        headers = {"content-type": "application/json"} if "content" in kwargs else {}
        propagate.inject(headers)
        try:
            response = await app.state.http.request(
                method, URLS[service] + path, headers=headers, timeout=timeout_s, **kwargs)
        except httpx.TimeoutException:
            log.warning("call to %s%s timed out after %ss", service, path, timeout_s)
            raise
        span.set_attribute("http.status_code", response.status_code)
        if response.status_code >= 500:
            span.set_status(trace.StatusCode.ERROR)
        return response
