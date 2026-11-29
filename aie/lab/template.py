"""Seeded database template, built once and copied into every sandbox, so all runs share one seed."""
import hashlib
import shutil
import time
import uuid
from pathlib import Path

from aie.lab import sandbox

ASSETS = Path(__file__).parent / "assets"


def name_for(tables_sql: bytes) -> str:
    seed = (ASSETS / "seed.sql").read_bytes()
    return "_pg" + hashlib.sha256(tables_sql + b"\0" + seed).hexdigest()[:16]


def ensure(tree: str, trees_root: Path) -> str:
    """Return the template directory for this tree's base tables, building it if needed."""
    tables = (trees_root / tree / "migrations" / "001_tables.sql").read_bytes()
    name = name_for(tables)
    if (trees_root / name / "READY").exists():
        return name
    work = trees_root / name
    # Anything without READY is left over from an interrupted build.
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir()
    (work / "init.sql").write_bytes(tables + b"\n" + (ASSETS / "seed.sql").read_bytes() + b"\nVACUUM ANALYZE;\n")
    work.chmod(0o777)
    box = f"aiesbx-tpl-{uuid.uuid4().hex[:8]}"
    try:
        sandbox.docker("run", "-d", "--name", box, "--network", "none", "--user", "999:999", "--label",
                       sandbox.LABEL, "-e", "POSTGRES_USER=shop", "-e", "POSTGRES_PASSWORD=shop",
                       "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--memory", "800m", "--cpus", "2",
                       "--pids-limit", "128", "-e", "PGDATA=/out/data",
                       "--mount", f"type=volume,src={sandbox.TREES_VOLUME},dst=/out,volume-subpath={name}",
                       sandbox.PG_IMAGE)
        for _ in range(120):
            ready = sandbox.docker("exec", box, "psql", "-h", "127.0.0.1", "-U", "shop", "-c", "select 1")
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        loaded = sandbox.docker("exec", box, "psql", "-v", "ON_ERROR_STOP=1", "-U", "shop", "-d", "shop",
                                "-f", "/out/init.sql", timeout=120)
        if loaded.returncode:
            raise RuntimeError(f"could not build the database template: {loaded.stderr[-400:]}")
        sandbox.docker("stop", "-t", "30", box)
        (work / "READY").write_text("ok")
    finally:
        sandbox.docker("rm", "-f", box)
    return name
