"""local-rag — homelab knowledge store MCP server.

pgvector-backed retrieval + a stage/approve pipeline for ingesting new
knowledge. Exposed over MCP (streamable HTTP) and wired into mcpproxy as
the `local-rag` server behind the `rag` profile (read-oriented agents:
robert rag-reader / rag-writer).

Design rules (match ~/robert/AGENTS.md):
  * Agents never write directly to the chunk store — they `rag_stage` a
    candidate; a human reviews (`rag_list_candidates`, max 10 per review)
    and decides via `rag_decide`. Only approved candidates become chunks.
  * Secrets (OpenRouter key, DB password) come from env only and are never
    logged or echoed.

Env:
  PGHOST               postgres host   (default: rag-postgres.infra.svc.cluster.local)
  PGPORT               postgres port   (default: 5432)
  PGDATABASE           database name   (default: rag)
  PGUSER / PGPASSWORD  credentials     (required)
  OPENROUTER_API_KEY   embeddings API key (required)
  EMBED_MODEL          default: bge-m3 (1024-dim, multilingual)
  EMBED_DIM            default: 1024 (must match model output)
  PORT                 HTTP listen port (default: 8080)
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Optional

import asyncpg
import httpx
from fastmcp import FastMCP

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("local-rag")

# --- configuration ---------------------------------------------------------

DOMAINS = (
    "homelab-core",
    "k8s-plajster",
    "proxmox",
    "network",
    "media",
    "home-assistant",
)

PGHOST = os.getenv("PGHOST", "rag-postgres.infra.svc.cluster.local")
PGPORT = int(os.getenv("PGPORT", "5432"))
PGDATABASE = os.getenv("PGDATABASE", "rag")
EMBED_MODEL = os.getenv("EMBED_MODEL", "bge-m3")
EMBED_DIM = int(os.getenv("EMBED_DIM", "1024"))
EMBED_URL = os.getenv("EMBED_URL", "https://openrouter.ai/api/v1/embeddings")
MAX_REVIEW_LIMIT = 10  # AGENTS.md: max 10 candidates per human review

_pool: Optional[asyncpg.Pool] = None

SCHEMA_DDL = [
    "CREATE EXTENSION IF NOT EXISTS vector",
    f"""CREATE TABLE IF NOT EXISTS chunks (
        id BIGSERIAL PRIMARY KEY,
        domain TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        embedding VECTOR({EMBED_DIM}) NOT NULL,
        meta JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX IF NOT EXISTS chunks_embedding_idx ON chunks USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX IF NOT EXISTS chunks_domain_idx ON chunks (domain)",
    f"""CREATE TABLE IF NOT EXISTS candidates (
        id BIGSERIAL PRIMARY KEY,
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
        domain TEXT NOT NULL DEFAULT 'homelab-core',
        source TEXT NOT NULL DEFAULT '',
        content TEXT NOT NULL,
        meta JSONB NOT NULL DEFAULT '{{}}'::jsonb,
        review_note TEXT,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        reviewed_at TIMESTAMPTZ
    )""",
    "CREATE INDEX IF NOT EXISTS candidates_status_idx ON candidates (status)",
    # idempotent migrations for already-deployed tables
    "ALTER TABLE candidates ADD COLUMN IF NOT EXISTS meta JSONB NOT NULL DEFAULT '{}'::jsonb",
    "ALTER TABLE chunks ADD COLUMN IF NOT EXISTS meta JSONB NOT NULL DEFAULT '{}'::jsonb",
]


def _check_domain(domain: str) -> str:
    d = (domain or "").strip().lower()
    if d not in DOMAINS:
        raise ValueError(f"unknown domain '{domain}'; valid: {', '.join(DOMAINS)}")
    return d


def _norm_str_list(vals: Optional[list[str]]) -> list[str]:
    """Trim, drop empties, dedupe case-insensitively (keep first spelling)."""
    out: list[str] = []
    seen: set[str] = set()
    for v in vals or []:
        v = (v or "").strip()
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out


def _build_meta(technologies: Optional[list[str]], repos: Optional[list[str]],
                mcp_servers: Optional[list[str]]) -> dict:
    """Structured breadcrumb metadata stored alongside every fact."""
    return {
        "technologies": _norm_str_list(technologies),
        "repos": _norm_str_list(repos),
        "mcp_servers": _norm_str_list(mcp_servers),
    }


_pool_lock = asyncio.Lock()


async def pool() -> asyncpg.Pool:
    """Lazily create the connection pool and ensure the schema exists."""
    global _pool
    if _pool is not None:
        return _pool
    async with _pool_lock:
        if _pool is not None:
            return _pool
        p = await asyncpg.create_pool(
            host=PGHOST,
            port=PGPORT,
            database=PGDATABASE,
            min_size=1,
            max_size=4,
            command_timeout=30,
        )
        async with p.acquire() as conn:
            for ddl in SCHEMA_DDL:
                await conn.execute(ddl)
        _pool = p
        log.info("connected to %s/%s, schema ready", PGHOST, PGDATABASE)
        return _pool


# --- embeddings --------------------------------------------------------------


async def embed(texts: list[str]) -> list[list[float]]:
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY not configured")
    payload = {"model": EMBED_MODEL, "input": texts}
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=60) as client:
        for attempt in (1, 2):
            r = await client.post(EMBED_URL, headers=headers, json=payload)
            if r.status_code in (429, 500, 502, 503) and attempt == 1:
                await asyncio.sleep(2)
                continue
            r.raise_for_status()
            break
        data = r.json().get("data", [])
        vecs = [item["embedding"] for item in sorted(data, key=lambda x: x.get("index", 0))]
    if len(vecs) != len(texts):
        raise RuntimeError(f"embedding count mismatch: got {len(vecs)}, want {len(texts)}")
    for v in vecs:
        if len(v) != EMBED_DIM:
            raise RuntimeError(f"embedding dim {len(v)} != expected {EMBED_DIM} (model {EMBED_MODEL}?)")
    return vecs


# --- MCP server ---------------------------------------------------------------

mcp = FastMCP(
    name="local-rag",
    instructions=(
        "Homelab knowledge base (plajster cluster, Proxmox, QNAP, network, media, "
        "Home Assistant). Use rag_search to retrieve facts before answering "
        "infrastructure questions. New knowledge goes through rag_stage -> human "
        "review (rag_list_candidates) -> rag_decide; never insert directly."
    ),
)


@mcp.tool
async def rag_search(query: str, domain: Optional[str] = None, limit: int = 5) -> list[dict]:
    """Semantic search over the homelab knowledge base.

    Args:
        query: natural-language question or keyword phrase (Polish or English).
        domain: restrict to one domain (homelab-core, k8s-plajster, proxmox,
            network, media, home-assistant); omit to search all domains.
        limit: max results (1-20, default 5).

    Returns:
        List of {id, domain, source, score, content} ordered by relevance
        (score: cosine similarity, higher is better; < ~0.3 is usually noise).
    """
    limit = max(1, min(int(limit), 20))
    dom = _check_domain(domain) if domain else None
    qvec = (await embed([query]))[0]
    p = await pool()
    rows = await p.fetch(
        """SELECT id, domain, source, content, meta,
                  1 - (embedding <=> $1::vector) AS score
           FROM chunks
           WHERE ($2::text IS NULL OR domain = $2)
           ORDER BY embedding <=> $1::vector
           LIMIT $3""",
        json.dumps(qvec),
        dom,
        limit,
    )
    log.info("search domain=%s limit=%d hits=%d", dom, limit, len(rows))
    return [
        {
            "id": r["id"],
            "domain": r["domain"],
            "source": r["source"],
            "score": round(float(r["score"]), 4),
            "content": r["content"],
            "meta": json.loads(r["meta"]) if r["meta"] else {},
        }
        for r in rows
    ]


@mcp.tool
async def rag_domains() -> dict:
    """List knowledge domains with chunk counts and pending candidate counts."""
    p = await pool()
    rows = await p.fetch(
        """SELECT d.domain AS domain,
                  (SELECT COUNT(*) FROM chunks c WHERE c.domain = d.domain) AS chunks,
                  (SELECT COUNT(*) FROM candidates k
                    WHERE k.domain = d.domain AND k.status = 'pending') AS pending
           FROM (SELECT unnest($1::text[]) AS domain) d
           ORDER BY d.domain""",
        list(DOMAINS),
    )
    return {r["domain"]: {"chunks": r["chunks"], "pending_candidates": r["pending"]} for r in rows}


@mcp.tool
async def rag_stage(content: str, domain: str = "homelab-core", source: str = "",
                    technologies: Optional[list[str]] = None,
                    repos: Optional[list[str]] = None,
                    mcp_servers: Optional[list[str]] = None) -> dict:
    """Stage a knowledge candidate for human review (does NOT publish it).

    Writes to the review queue only. A human must approve via rag_decide
    before the fact becomes searchable. Keep each candidate one coherent
    fact; put credentials by location (host/path), never by value.

    Args:
        content: the fact/knowledge text (self-contained, no secrets).
        domain: one of the valid domains (see rag_domains).
        source: origin reference, e.g. 'incident-2026-12-05' or a doc path.
        technologies: tech the fact concerns, e.g.
            ["trident", "qnap-csi", "iscsi", "chap"].
        repos: repository breadcrumbs as "repo@path", e.g.
            ["rmikl/argo-local@apps/infra/rag/", "rmikl/docker@local_rag/"].
        mcp_servers: mcpproxy servers involved, e.g. ["kubernetes", "ssh"].

    Returns:
        {candidate_id, status} — show this to the user for approval.
    """
    dom = _check_domain(domain)
    content = (content or "").strip()
    if not content:
        raise ValueError("content must not be empty")
    meta = _build_meta(technologies, repos, mcp_servers)
    p = await pool()
    row = await p.fetchrow(
        "INSERT INTO candidates (domain, source, content, meta) VALUES ($1, $2, $3, $4::jsonb) RETURNING id",
        dom,
        (source or "").strip(),
        content,
        json.dumps(meta),
    )
    log.info("staged candidate %d domain=%s", row["id"], dom)
    return {"candidate_id": row["id"], "status": "pending", "next": "show to user; approve via rag_decide"}


@mcp.tool
async def rag_list_candidates(status: str = "pending", limit: int = MAX_REVIEW_LIMIT) -> list[dict]:
    """List review candidates (max 10 per call, per review policy).

    Args:
        status: pending | approved | rejected (default pending).
        limit: 1-10.
    """
    if status not in ("pending", "approved", "rejected"):
        raise ValueError("status must be pending|approved|rejected")
    limit = max(1, min(int(limit), MAX_REVIEW_LIMIT))
    p = await pool()
    rows = await p.fetch(
        """SELECT id, status, domain, source, content, meta, review_note, created_at, reviewed_at
           FROM candidates WHERE status = $1::text
           ORDER BY id LIMIT $2""",
        status,
        limit,
    )
    return [
        {
            "id": r["id"],
            "status": r["status"],
            "domain": r["domain"],
            "source": r["source"],
            "content": r["content"],
            "meta": json.loads(r["meta"]) if r["meta"] else {},
            "review_note": r["review_note"],
            "created_at": r["created_at"].isoformat(),
            "reviewed_at": r["reviewed_at"].isoformat() if r["reviewed_at"] else None,
        }
        for r in rows
    ]


@mcp.tool
async def rag_decide(candidate_id: int, decision: str, note: str = "") -> dict:
    """Approve or reject a staged candidate (human decision relayed by the agent).

    approve: computes the embedding and publishes the candidate into the
    searchable chunk store. reject: marks it rejected (kept for audit).

    Args:
        candidate_id: id from rag_stage / rag_list_candidates.
        decision: 'approve' or 'reject'.
        note: optional review note stored with the decision.
    """
    dec = (decision or "").strip().lower()
    if dec not in ("approve", "reject"):
        raise ValueError("decision must be approve|reject")
    p = await pool()
    async with p.acquire() as conn:
        async with conn.transaction():
            row = await conn.fetchrow(
                "SELECT id, status, domain, source, content, meta FROM candidates WHERE id = $1 FOR UPDATE",
                candidate_id,
            )
            if row is None:
                raise ValueError(f"candidate {candidate_id} not found")
            if row["status"] != "pending":
                raise ValueError(f"candidate {candidate_id} is already {row['status']}")
            if dec == "approve":
                vec = (await embed([row["content"]]))[0]
                await conn.execute(
                    """INSERT INTO chunks (domain, source, content, embedding, meta)
                       VALUES ($1, $2, $3, $4::vector, $5::jsonb)""",
                    row["domain"],
                    row["source"],
                    row["content"],
                    json.dumps(vec),
                    row["meta"] if row["meta"] else "{}",
                )
            await conn.execute(
                """UPDATE candidates SET status = $2, review_note = $3, reviewed_at = now()
                   WHERE id = $1""",
                candidate_id,
                "approved" if dec == "approve" else "rejected",
                (note or "").strip() or None,
            )
    log.info("candidate %d -> %s", candidate_id, dec)
    return {"candidate_id": candidate_id, "status": "approved" if dec == "approve" else "rejected"}


if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    log.info("local-rag starting on 0.0.0.0:%d (model=%s dim=%d)", port, EMBED_MODEL, EMBED_DIM)
    mcp.run(transport="http", host="0.0.0.0", port=port)
