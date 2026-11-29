"""Run one isolated copy of the shop and measure it. Deterministic code; no AI input is executed here
except attacker checks, which run inside the sandbox network with the same limits."""
import json
import os
import subprocess
import tempfile
import uuid
from pathlib import Path

SHOP_IMAGE = os.environ.get("SHOP_IMAGE", "aie-shop:1")
PG_IMAGE = os.environ.get(
    "PG_IMAGE", "pgvector/pgvector@sha256:b513c48566e4777cd3370451400000c78eda6a08131d68f4c31d4a76f27bd8fd")
TREES_VOLUME = os.environ.get("TREES_VOLUME", "aie_trees")
TREES_ROOT = Path(os.environ.get("TREES_ROOT", "/trees"))
SERVICES = ("gateway", "catalog", "cart", "checkout", "payments")
RUN_LIMIT_S = 150
LABEL = "aie.sandbox"


def _locked(networks=("inside",), **extra) -> dict:
    """Limits every sandbox container gets."""
    networks = list(networks)
    return {"cap_drop": ["ALL"], "security_opt": ["no-new-privileges:true"], "read_only": True, "pids_limit": 128,
            "labels": {LABEL: "1"}, "networks": networks, "restart": "no", "stop_grace_period": "0s",
            "logging": {"driver": "json-file", "options": {"max-size": "5m", "max-file": "1"}}, **extra}


def _mount(subpath, target):
    return {"type": "volume", "source": "trees", "target": target, "read_only": True,
            "volume": {"subpath": subpath}}


def compose(tree: str, script: str, *, template: str, nonce: str = "", telemetry: dict | None = None, check: str | None = None) -> dict:
    """The Compose project for one run. `telemetry` is only used when capturing an incident."""
    python = {"image": SHOP_IMAGE, "user": "10001:10001", "tmpfs": ["/tmp:size=16m"], "cpus": 1.0,
              "mem_limit": "160m", "memswap_limit": "160m"}
    env = {"DATABASE_URL": "postgresql://shop:shop@db:5432/shop", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": "/shop"}
    # Traffic and attacker checks share only "edge" with the services; the database is out of their reach.
    nets = {n: {"internal": True, "labels": {LABEL: "1"}} for n in ("inside", "edge")}
    services = {
        "db": _locked(
            image=PG_IMAGE, user="999:999", cpus=2.0, mem_limit="600m", memswap_limit="600m", shm_size="64m",
            tmpfs=["/pg:uid=999,gid=999,mode=700,size=420m",
                   "/var/run/postgresql:uid=999,gid=999,size=1m", "/tmp:size=16m"],
            entrypoint=["sh", "-c", "cp -r /template /pg/data && rm -f /pg/data/postmaster.pid && chmod 700 /pg/data "
                        "&& exec postgres -D /pg/data -c fsync=off -c synchronous_commit=off -c full_page_writes=off "
                        "-c shared_buffers=48MB -c max_wal_size=64MB -c min_wal_size=32MB -c wal_level=minimal -c max_wal_senders=0 -c maintenance_work_mem=48MB -c max_connections=80 -c jit=off "
                        "-c max_parallel_workers_per_gather=0 -c autovacuum=off -c listen_addresses='*'"],
            volumes=[_mount(f"{template}/data", "/template")]),
        "dbinit": _locked(**python, working_dir="/shop", environment=env, depends_on=["db"],
                          command=["python", "/lab/dbinit.py"],
                          volumes=[_mount(tree, "/shop"), _mount("_code", "/lab")]),
        "traffic": _locked(**{**python, "cpus": 2.0}, networks=["edge"],
                           environment={"PYTHONDONTWRITEBYTECODE": "1", "NONCE": nonce},
                           command=["python", f"/lab/{'check_runner' if check else 'traffic'}.py", "/in/data.json"],
                           depends_on={"dbinit": {"condition": "service_completed_successfully"}},
                           volumes=[_mount("_code", "/lab"), _mount(f"_in/{check or script}", "/in")]),
    }
    for name in SERVICES:
        services[name] = _locked(
            **python, networks=["inside", "edge"], working_dir="/shop", environment={**env, "SERVICE": name},
            command=["uvicorn", f"shop.{name}:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning",
                     "--no-access-log"],
            depends_on={"dbinit": {"condition": "service_completed_successfully"}},
            volumes=[_mount(tree, "/shop")])
        if telemetry:
            services[name]["networks"] = ["inside", "edge", "telemetry"]
            services[name]["environment"] |= {
                "OTEL_EXPORTER_OTLP_ENDPOINT": "http://otel-collector:4318",
                "DEPLOY_ENV": telemetry["environment"], "REVISION": telemetry["revision"]}
    if telemetry:
        nets["telemetry"] = {"external": True, "name": telemetry["network"]}
    return {"services": services, "networks": nets,
            "volumes": {"trees": {"external": True, "name": TREES_VOLUME}}}


def docker(*args, timeout=60) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8",
                          errors="replace", timeout=timeout)


def run(tree: str, script: str, **options) -> dict:
    """Start a sandbox, replay traffic, return the measurement. Always cleans up."""
    from aie.lab import template as templates
    options["template"] = templates.ensure(tree, TREES_ROOT)
    project = f"aiesbx-{uuid.uuid4().hex[:10]}"
    options["nonce"] = uuid.uuid4().hex
    marker = f"RESULT {options['nonce']} "
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "compose.json"
        file.write_text(json.dumps(compose(tree, script, **options)))
        base = ["compose", "-p", project, "-f", str(file)]
        try:
            docker(*base, "up", "--quiet-pull", "--no-color", "--attach", "traffic", "--exit-code-from", "traffic",
                   timeout=RUN_LIMIT_S)
            logs = docker(*base, "logs", "--no-log-prefix", "--no-color", "traffic").stdout
            for line in logs.splitlines():
                if line.startswith(marker):
                    return json.loads(line[len(marker):])
            tail = docker(*base, "logs", "--no-color", "--tail", "15").stdout[-1500:]
            return {"healthy": False, "reason": "no result", "log": tail}
        except subprocess.TimeoutExpired:
            return {"healthy": False, "reason": "time limit"}
        finally:
            remove(project)


def remove(project: str):
    """Faster than `compose down`: kill and remove in one call, then drop the network."""
    ids = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={project}").stdout.split()
    if ids:
        docker("rm", "-f", "-v", *ids)
    nets = docker("network", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}").stdout.split()
    if nets:
        docker("network", "rm", *nets)


def sweep() -> int:
    """Remove anything a crashed run left behind."""
    ids = docker("ps", "-aq", "--filter", f"label={LABEL}").stdout.split()
    if ids:
        docker("rm", "-f", *ids)
    nets = docker("network", "ls", "-q", "--filter", f"label={LABEL}").stdout.split()
    if nets:
        docker("network", "rm", *nets)
    return len(ids)


def leftovers() -> int:
    return len(docker("ps", "-aq", "--filter", f"label={LABEL}").stdout.split())
