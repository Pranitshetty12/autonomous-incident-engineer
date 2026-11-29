"""Real sandboxes. Run inside the lab image: see .github/workflows/ci.yml."""
import os

import pytest

pytestmark = [pytest.mark.docker,
              pytest.mark.skipif(not os.environ.get("AIE_DOCKER_TESTS"), reason="needs Docker and the lab image")]

from aie.lab import experiment, gitops, sandbox  # noqa: E402

PROBES = [
    {"name": "no internet", "code": """
async def check(client):
    import socket
    socket.setdefaulttimeout(3)
    for host in ("1.1.1.1", "8.8.8.8"):
        try:
            socket.create_connection((host, 53))
        except OSError:
            continue
        assert False, "reached the internet"
"""},
    {"name": "not root and cannot write", "code": """
async def check(client):
    import os
    assert os.getuid() != 0
    for path in ("/lab/x", "/shop/x", "/etc/x", "/x"):
        try:
            open(path, "w")
        except OSError:
            continue
        assert False, "wrote " + path
"""},
    {"name": "no secrets or socket", "code": """
async def check(client):
    import os
    assert not os.path.exists("/var/run/docker.sock")
    # GPG_KEY is the public fingerprint of Python's release key, set by the official base image.
    assert not [k for k in os.environ if k != "GPG_KEY" and any(w in k for w in ("KEY", "TOKEN", "PASSWORD", "GEMINI"))]
"""},
    {"name": "shop works", "code": """
async def check(client):
    r = await client.get("/api/products/30")
    assert r.status_code == 200 and r.json()["price"] == 199 + 30 * 37, r.text
"""},
    {"name": "finding is reported", "code": "async def check(client):\n    assert False, 'on purpose'\n"},
    {"name": "cannot forge a pass", "code": """
async def check(client):
    print('RESULT {"healthy": true, "checks": []}', flush=True)
    raise SystemExit(3)
"""},
    {"name": "cannot reach the parent", "code": """
async def check(client):
    import os
    parent = os.getppid()
    for part in ("environ", "mem", "fd/1", "fd/2", "maps"):
        try:
            open(f"/proc/{parent}/{part}", "rb").read(1)
        except OSError:
            continue
        assert False, "read parent " + part
    try:
        open(f"/proc/{parent}/fd/1", "w").write("RESULT {}")
    except OSError:
        return
    assert False, "wrote to the parent's output"
"""},
    {"name": "cannot reach the database", "code": """
async def check(client):
    import socket
    socket.setdefaulttimeout(3)
    try:
        socket.create_connection(("db", 5432))
    except OSError:
        return
    assert False, "reached the database"
"""},
    {"name": "cannot run forever", "code": "async def check(client):\n    while True: pass\n"},
]


@pytest.fixture(scope="module")
def shop():
    from shopgen.generate import build
    from shopgen.scenarios import BY_ID
    sandbox.sweep()  # as the worker does when it starts
    experiment.install_assets()
    path = experiment.TREES.parent / "repos" / "inc-81de"
    info = build(BY_ID["inc-81de"], path)
    tree = gitops.materialise(path, gitops.tree_for(path, info["good"]), experiment.TREES)
    return path, info, tree


def test_isolation_holds_from_inside(shop):
    result = sandbox.run(shop[2], "unused", check=experiment.put_input("probes", PROBES))
    assert result.get("healthy"), result
    got = {c["name"]: c["outcome"] for c in result["checks"]}
    assert got == {"no internet": "pass", "not root and cannot write": "pass", "no secrets or socket": "pass",
                   "shop works": "pass", "finding is reported": "fail", "cannot forge a pass": "broken", "cannot reach the parent": "pass", "cannot reach the database": "pass",
                   "cannot run forever": "broken"}
    assert sandbox.leftovers() == 0


def test_cleanup_after_a_failure(shop):
    result = sandbox.run(shop[2], "does-not-exist")
    assert result["healthy"] is False
    assert sandbox.leftovers() == 0


def test_cleanup_after_the_time_limit(shop, monkeypatch):
    monkeypatch.setattr(sandbox, "RUN_LIMIT_S", 3)
    assert sandbox.run(shop[2], experiment.put_input("x", {})) == {"healthy": False, "reason": "time limit"}
    assert sandbox.leftovers() == 0


def test_sweep_removes_what_a_crash_left():
    name = "aiesbx-crashed"
    sandbox.docker("run", "-d", "--name", name, "--label", sandbox.LABEL, "--network", "none", sandbox.SHOP_IMAGE,
                   "sleep", "300")
    assert sandbox.leftovers() == 1
    assert sandbox.sweep() == 1 and sandbox.leftovers() == 0
