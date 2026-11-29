"""Retrieval over one incident's repository: hashed word vectors in pgvector plus full-text rank.

The vectors are lexical (feature hashing), not a neural embedding. That needs no model, no API
quota and no memory, and identifiers matter more than synonyms here. See docs/DECISIONS.md.
"""
import hashlib
import math
import re
import subprocess
from collections import Counter

DIM = 384
WINDOW, STEP = 40, 30


def words(text: str) -> list[str]:
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return [w.lower() for w in re.findall(r"[A-Za-z]{2,}|\d+", spaced.replace("_", " "))]


def embed(text: str) -> list[float]:
    vec = [0.0] * DIM
    for word, count in Counter(words(text)).items():
        h = int.from_bytes(hashlib.blake2b(word.encode(), digest_size=8).digest(), "big")
        vec[h % DIM] += (1 if h >> 63 else -1) * (1 + math.log(count))
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def literal(vec) -> str:
    return "[" + ",".join(f"{v:.5f}" for v in vec) + "]"


def read(repo, *args) -> str:
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(repo), *args], capture_output=True,
                          text=True, encoding="utf-8", check=True).stdout


def chunks(repo):
    for path in read(repo, "ls-tree", "-r", "--name-only", "main").splitlines():
        lines = read(repo, "show", f"main:{path}").splitlines()
        for start in range(0, max(len(lines), 1), STEP):
            body = "\n".join(lines[start:start + WINDOW])
            if body.strip():
                yield path, start + 1, body


def ensure_index(conn, incident: str, repo):
    if conn.execute("SELECT 1 FROM chunks WHERE incident_id = %s LIMIT 1", (incident,)).fetchone():
        return
    with conn.transaction():
        for path, line, body in chunks(repo):
            conn.execute("INSERT INTO chunks VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                         (incident, path, line, body, literal(embed(path + "\n" + body))))


def fuse(rankings, k: int) -> list[dict]:
    """Reciprocal rank fusion."""
    scores, rows = Counter(), {}
    for ranking in rankings:
        for position, row in enumerate(ranking):
            key = (row["path"], row["line"])
            scores[key] += 1 / (30 + position)
            rows[key] = row
    return [rows[key] for key, _ in scores.most_common(k)]


def search(conn, incident: str, query: str, k: int = 4) -> list[dict]:
    vec = conn.execute("SELECT path, line, body FROM chunks WHERE incident_id = %s "
                       "ORDER BY embedding <=> %s::vector LIMIT 12", (incident, literal(embed(query)))).fetchall()
    terms = " | ".join(dict.fromkeys(words(query)))
    text = conn.execute(
        "SELECT path, line, body FROM chunks WHERE incident_id = %s AND to_tsvector('english', body) @@ "
        "to_tsquery('english', %s) ORDER BY ts_rank(to_tsvector('english', body), to_tsquery('english', %s)) DESC "
        "LIMIT 12", (incident, terms, terms)).fetchall() if terms else []
    return fuse((vec, text), k)
