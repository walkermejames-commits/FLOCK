"""Project-scoped, citation-aware notes for Stage 3."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any


KINDS = {"entity", "claim", "source_span", "revision", "decision", "task"}
STATUSES = {"author_confirmed", "source_observation", "suggestion", "superseded", "conflict", "invalidated"}
SENSITIVITIES = {"ordinary", "sensitive", "private"}
MAX_CONTENT = 20_000


class MemoryError(ValueError):
    pass


def ensure_schema(con: sqlite3.Connection) -> bool:
    """Create Stage 3 tables; return whether FTS5 is available."""
    con.executescript("""
    CREATE TABLE IF NOT EXISTS memory_sources(
      id TEXT PRIMARY KEY, project TEXT NOT NULL, path TEXT NOT NULL,
      origin_hash TEXT NOT NULL CHECK(length(origin_hash)=64), visibility TEXT NOT NULL,
      observed_at REAL NOT NULL, UNIQUE(project,path)
    );
    CREATE TABLE IF NOT EXISTS memory_nodes(
      id TEXT PRIMARY KEY, project TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('entity','claim','source_span','revision','decision','task')),
      content TEXT NOT NULL CHECK(length(content) BETWEEN 1 AND 20000), source_excerpt TEXT NOT NULL DEFAULT '',
      status TEXT NOT NULL CHECK(status IN ('author_confirmed','source_observation','suggestion','superseded','conflict','invalidated')),
      scope TEXT NOT NULL, sensitivity TEXT NOT NULL CHECK(sensitivity IN ('ordinary','sensitive','private')),
      source_path TEXT, origin_hash TEXT, quote_start INTEGER, quote_end INTEGER,
      created_at REAL NOT NULL, updated_at REAL NOT NULL,
      CHECK((quote_start IS NULL AND quote_end IS NULL) OR (quote_start >= 0 AND quote_end >= quote_start)),
      CHECK((source_path IS NULL AND origin_hash IS NULL) OR (source_path IS NOT NULL AND length(origin_hash)=64))
    );
    CREATE INDEX IF NOT EXISTS memory_nodes_scope ON memory_nodes(project,sensitivity,status,kind);
    CREATE TABLE IF NOT EXISTS memory_terms(
      node_id TEXT NOT NULL REFERENCES memory_nodes(id) ON DELETE CASCADE,
      project TEXT NOT NULL, sensitivity TEXT NOT NULL, term TEXT NOT NULL,
      PRIMARY KEY(node_id,term)
    );
    CREATE INDEX IF NOT EXISTS memory_terms_lookup ON memory_terms(project,sensitivity,term,node_id);
    CREATE TABLE IF NOT EXISTS memory_edges(
      id TEXT PRIMARY KEY, project TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES memory_nodes(id) ON DELETE CASCADE,
      target_id TEXT NOT NULL REFERENCES memory_nodes(id) ON DELETE CASCADE, relation TEXT NOT NULL,
      created_at REAL NOT NULL, UNIQUE(source_id,target_id,relation), CHECK(source_id<>target_id)
    );
    CREATE INDEX IF NOT EXISTS memory_edges_source ON memory_edges(project,source_id);
    CREATE INDEX IF NOT EXISTS memory_edges_target ON memory_edges(project,target_id);
    """)
    con.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(2,?)", (time.time(),))
    columns = {row["name"] for row in con.execute("PRAGMA table_info(memory_nodes)")}
    if "source_excerpt" not in columns:
        con.execute("ALTER TABLE memory_nodes ADD COLUMN source_excerpt TEXT NOT NULL DEFAULT ''")
    con.execute("INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(3,?)", (time.time(),))
    try:
        con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(node_id UNINDEXED, project UNINDEXED, content, tokenize='unicode61')")
        return True
    except sqlite3.OperationalError:
        return False


def _validate(project: str, kind: str, status: str, scope: str, sensitivity: str, content: str) -> None:
    if not project.strip() or len(project) > 120:
        raise MemoryError("Project must be 1-120 characters")
    if kind not in KINDS or status not in STATUSES:
        raise MemoryError("Unknown node kind or status")
    if sensitivity not in SENSITIVITIES or not scope.strip() or len(scope) > 120:
        raise MemoryError("Invalid sensitivity or scope")
    if not content.strip() or len(content) > MAX_CONTENT:
        raise MemoryError("Memory content must be 1-20000 characters")


def add(con: sqlite3.Connection, project: str, content: str, *, kind: str = "claim", status: str = "suggestion", scope: str = "project", sensitivity: str = "ordinary", source_path: str | None = None, source_text: str | None = None, quote: str | None = None) -> dict[str, Any]:
    """Add a claim; claims default to suggestion and never self-promote."""
    _validate(project, kind, status, scope, sensitivity, content)
    if status == "author_confirmed":
        raise MemoryError("Use the explicit confirm action to create author-confirmed canon")
    node_id = uuid.uuid4().hex
    now = time.time()
    origin_hash: str | None = None
    start = end = None
    source_excerpt = ""
    if source_path is not None:
        if source_text is None:
            raise MemoryError("A cited source path requires its observed source text")
        origin_hash = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
        previous = con.execute("SELECT origin_hash FROM memory_sources WHERE project=? AND path=?", (project, source_path)).fetchone()
        if previous is not None and previous["origin_hash"] != origin_hash:
            con.execute("UPDATE memory_nodes SET status='invalidated',updated_at=? WHERE project=? AND source_path=? AND origin_hash<>?", (now, project, source_path, origin_hash))
        if quote is not None:
            start = source_text.find(quote)
            if start < 0 or source_text.find(quote, start + 1) >= 0:
                raise MemoryError("Quoted source span must occur exactly once")
            end = start + len(quote)
            source_excerpt = quote
        con.execute("INSERT INTO memory_sources(id,project,path,origin_hash,visibility,observed_at) VALUES(?,?,?,?,?,?) ON CONFLICT(project,path) DO UPDATE SET origin_hash=excluded.origin_hash,visibility=excluded.visibility,observed_at=excluded.observed_at", (uuid.uuid4().hex, project, source_path, origin_hash, sensitivity, now))
    con.execute("INSERT INTO memory_nodes(id,project,kind,content,source_excerpt,status,scope,sensitivity,source_path,origin_hash,quote_start,quote_end,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (node_id, project, kind, content, source_excerpt, status, scope, sensitivity, source_path, origin_hash, start, end, now, now))
    _index(con, node_id, project, content)
    return {"id": node_id, "project": project, "kind": kind, "status": status, "source_path": source_path, "origin_hash": origin_hash, "quote_start": start, "quote_end": end}


def _index(con: sqlite3.Connection, node_id: str, project: str, content: str) -> None:
    row = con.execute("SELECT sensitivity,source_excerpt FROM memory_nodes WHERE id=?", (node_id,)).fetchone()
    sensitivity = row["sensitivity"]
    searchable = content + " " + row["source_excerpt"]
    words = {word.casefold() for word in re.findall(r"[\w-]+", searchable, flags=re.UNICODE)}
    con.executemany("INSERT OR IGNORE INTO memory_terms(node_id,project,sensitivity,term) VALUES(?,?,?,?)", ((node_id, project, sensitivity, word) for word in words))
    try:
        con.execute("INSERT INTO memory_fts(node_id,project,content) VALUES(?,?,?)", (node_id, project, searchable))
    except sqlite3.OperationalError:
        pass


def link(con: sqlite3.Connection, project: str, source_id: str, target_id: str, relation: str) -> str:
    if not relation.strip() or len(relation) > 100:
        raise MemoryError("Relationship must be 1-100 characters")
    rows = con.execute("SELECT id,project FROM memory_nodes WHERE id IN (?,?)", (source_id, target_id)).fetchall()
    if len(rows) != 2 or any(row["project"] != project for row in rows):
        raise MemoryError("Edges must connect two nodes in the same project")
    edge_id = uuid.uuid4().hex
    con.execute("INSERT INTO memory_edges(id,project,source_id,target_id,relation,created_at) VALUES(?,?,?,?,?,?)", (edge_id, project, source_id, target_id, relation, time.time()))
    return edge_id


def confirm(con: sqlite3.Connection, project: str, node_id: str) -> None:
    row = con.execute("SELECT status FROM memory_nodes WHERE id=? AND project=?", (node_id, project)).fetchone()
    if row is None:
        raise MemoryError("No such node in this project")
    if row["status"] in {"invalidated", "superseded"}:
        raise MemoryError("Invalidated or superseded claims cannot be confirmed")
    con.execute("UPDATE memory_nodes SET status='author_confirmed',updated_at=? WHERE id=? AND project=?", (time.time(), node_id, project))


def update_status(con: sqlite3.Connection, project: str, node_id: str, status: str) -> None:
    if status not in STATUSES or status == "author_confirmed":
        raise MemoryError("Use confirm for author-confirmed status")
    changed = con.execute("UPDATE memory_nodes SET status=?,updated_at=? WHERE id=? AND project=?", (status, time.time(), node_id, project)).rowcount
    if not changed:
        raise MemoryError("No such node in this project")


def search(con: sqlite3.Connection, project: str, query: str, *, visibility: str = "ordinary", limit: int = 10, include_status: tuple[str, ...] = ("author_confirmed", "source_observation", "suggestion", "conflict")) -> dict[str, Any]:
    if visibility not in SENSITIVITIES or not query.strip() or len(query) > 500 or not 1 <= limit <= 100:
        raise MemoryError("Invalid project, visibility, query or result limit")
    # Scope and visibility are filtered before relevance ranking.
    allowed = tuple(s for s in include_status if s in STATUSES)
    params: list[Any] = [project, visibility, *allowed]
    rows: list[sqlite3.Row] = []
    fts = False
    terms = re.findall(r"[\w-]+", query, flags=re.UNICODE)
    if terms:
        expression = " AND ".join('"' + term.replace('"', '""') + '"*' for term in terms)
        try:
            placeholders = ",".join("?" for _ in allowed)
            rows = con.execute(f"SELECT n.* FROM memory_nodes n JOIN memory_fts f ON f.node_id=n.id WHERE n.project=? AND n.sensitivity=? AND n.status IN ({placeholders}) AND memory_fts MATCH ? ORDER BY bm25(memory_fts), n.created_at DESC LIMIT ?", (*params, expression, limit * 4)).fetchall()
            fts = True
        except sqlite3.OperationalError:
            pass
    if not rows:
        placeholders = ",".join("?" for _ in allowed)
        if terms:
            term_marks = ",".join("?" for _ in terms)
            rows = con.execute(f"SELECT n.* FROM memory_nodes n JOIN memory_terms t ON t.node_id=n.id WHERE n.project=? AND n.sensitivity=? AND n.status IN ({placeholders}) AND t.project=? AND t.sensitivity=? AND t.term IN ({term_marks}) GROUP BY n.id HAVING COUNT(DISTINCT t.term)=? ORDER BY n.updated_at DESC LIMIT ?", (*params, project, visibility, *(term.casefold() for term in terms), len(set(term.casefold() for term in terms)), limit * 4)).fetchall()
        else:
            like = f"%{query}%"
            rows = con.execute(f"SELECT * FROM memory_nodes WHERE project=? AND sensitivity=? AND status IN ({placeholders}) AND content LIKE ? ORDER BY updated_at DESC LIMIT ?", (*params, like, limit * 4)).fetchall()
    qterms = {term.casefold() for term in terms}
    ranked = []
    for row in rows:
        words = {word.casefold() for word in re.findall(r"[\w-]+", row["content"], flags=re.UNICODE)}
        ranked.append((len(qterms & words), row["created_at"], row))
    ranked.sort(key=lambda x: (-x[0], -x[1]))
    results = [dict(row) for _, _, row in ranked[:limit]]
    return {"results": results, "engine": "FTS5" if fts else "indexed LIKE fallback", "project": project, "visibility": visibility}


def inspect(con: sqlite3.Connection, project: str, node_id: str, visibility: str = "ordinary") -> dict[str, Any]:
    row = con.execute("SELECT * FROM memory_nodes WHERE id=? AND project=? AND sensitivity=?", (node_id, project, visibility)).fetchone()
    if row is None:
        raise MemoryError("No visible node in this project")
    item = dict(row)
    item["edges"] = [dict(edge) for edge in con.execute("SELECT source_id,target_id,relation FROM memory_edges WHERE project=? AND (source_id=? OR target_id=?)", (project, node_id, node_id))]
    return item


def correct(con: sqlite3.Connection, project: str, node_id: str, content: str, *, source_path: str | None = None, source_text: str | None = None, quote: str | None = None) -> str:
    old = con.execute("SELECT * FROM memory_nodes WHERE id=? AND project=?", (node_id, project)).fetchone()
    if old is None:
        raise MemoryError("No such node in this project")
    _validate(project, old["kind"], "suggestion", old["scope"], old["sensitivity"], content)
    con.execute("UPDATE memory_nodes SET status='superseded',updated_at=? WHERE id=?", (time.time(), node_id))
    result = add(con, project, content, kind=old["kind"], status="suggestion", scope=old["scope"], sensitivity=old["sensitivity"], source_path=source_path, source_text=source_text, quote=quote)
    link(con, project, node_id, result["id"], "corrects")
    return result["id"]


def forget(con: sqlite3.Connection, project: str, node_id: str) -> None:
    row = con.execute("SELECT id FROM memory_nodes WHERE id=? AND project=?", (node_id, project)).fetchone()
    if row is None:
        raise MemoryError("No such node in this project")
    try:
        con.execute("DELETE FROM memory_fts WHERE node_id=?", (node_id,))
    except sqlite3.OperationalError:
        pass
    con.execute("DELETE FROM memory_terms WHERE node_id=?", (node_id,))
    con.execute("DELETE FROM memory_nodes WHERE id=? AND project=?", (node_id, project))


def rebuild(con: sqlite3.Connection, project: str) -> dict[str, Any]:
    """Revalidate cited spans and reconstruct derived FTS rows from base nodes."""
    invalidated = []
    for row in con.execute("SELECT id,source_path,origin_hash FROM memory_nodes WHERE project=? AND source_path IS NOT NULL", (project,)).fetchall():
        path = Path(row["source_path"])
        try:
            current = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            current = ""
        if current != row["origin_hash"]:
            con.execute("UPDATE memory_nodes SET status='invalidated',updated_at=? WHERE id=?", (time.time(), row["id"]))
            invalidated.append(row["id"])
    fts = False
    try:
        con.execute("DELETE FROM memory_fts WHERE project=?", (project,))
        con.executemany("INSERT INTO memory_fts(node_id,project,content) VALUES(?,?,?)", ((r["id"], project, r["content"] + " " + r["source_excerpt"]) for r in con.execute("SELECT id,content,source_excerpt FROM memory_nodes WHERE project=?", (project,))))
        fts = True
    except sqlite3.OperationalError:
        pass
    con.execute("DELETE FROM memory_terms WHERE project=?", (project,))
    for row in con.execute("SELECT id,sensitivity,content,source_excerpt FROM memory_nodes WHERE project=?", (project,)).fetchall():
        searchable = row["content"] + " " + row["source_excerpt"]
        con.executemany("INSERT INTO memory_terms(node_id,project,sensitivity,term) VALUES(?,?,?,?)", ((row["id"], project, row["sensitivity"], word) for word in {w.casefold() for w in re.findall(r"[\w-]+", searchable, flags=re.UNICODE)}))
    return {"project": project, "invalidated": invalidated, "derived_index": "FTS5 rebuilt" if fts else "plain indexed fallback; no derived FTS cache"}


def export_project(con: sqlite3.Connection, project: str) -> dict[str, Any]:
    nodes = [dict(row) for row in con.execute("SELECT * FROM memory_nodes WHERE project=? ORDER BY created_at,id", (project,))]
    edges = [dict(row) for row in con.execute("SELECT * FROM memory_edges WHERE project=? ORDER BY created_at,id", (project,))]
    return {"format": 1, "project": project, "nodes": nodes, "edges": edges}


def context_receipt(con: sqlite3.Connection, project: str, query: str, *, visibility: str = "ordinary", token_budget: int = 3000, output_reserve: int = 800, tool_reserve: int = 300, limit: int = 100) -> dict[str, Any]:
    if token_budget < 100 or output_reserve < 0 or tool_reserve < 0 or output_reserve + tool_reserve >= token_budget:
        raise MemoryError("Invalid context budget")
    available = token_budget - output_reserve - tool_reserve
    found = search(con, project, query, visibility=visibility, limit=limit)
    selected: list[dict[str, Any]] = []
    excluded: list[dict[str, str]] = []
    used = 0
    per_source: dict[str, int] = {}
    for row in found["results"]:
        source = row["source_path"] or f"node:{row['id']}"
        if per_source.get(source, 0) >= 2:
            excluded.append({"id": row["id"], "reason": "per-source duplication cap"})
            continue
        cost = max(1, (len(row["content"] + row["source_excerpt"]) + 3) // 4)
        if used + cost > available:
            excluded.append({"id": row["id"], "reason": "remaining input budget"})
            continue
        selected.append({"id": row["id"], "content": row["content"], "source_excerpt": row["source_excerpt"], "source": source, "status": row["status"], "estimated_tokens": cost, "reason": "project/visibility filter then lexical match"})
        per_source[source] = per_source.get(source, 0) + 1
        used += cost
    selected_ids = {item["id"] for item in selected}
    seeds = [item["id"] for item in selected]
    for seed in seeds:
        for related in graph_expand(con, project, seed, visibility=visibility, max_hops=2):
            row = related["node"]
            if row["id"] in selected_ids or row["status"] in {"invalidated", "superseded"}:
                continue
            source = row["source_path"] or f"node:{row['id']}"
            if per_source.get(source, 0) >= 2:
                excluded.append({"id": row["id"], "reason": "per-source duplication cap"})
                continue
            cost = max(1, (len(row["content"] + row["source_excerpt"]) + 3) // 4)
            if used + cost > available:
                excluded.append({"id": row["id"], "reason": "remaining input budget"})
                continue
            selected.append({"id": row["id"], "content": row["content"], "source_excerpt": row["source_excerpt"], "source": source, "status": row["status"], "estimated_tokens": cost, "reason": f"graph hop {related['hop']} via {related['relation']}"})
            selected_ids.add(row["id"])
            per_source[source] = per_source.get(source, 0) + 1
            used += cost
    return {"project": project, "visibility": visibility, "search_engine": found["engine"], "selected": selected, "excluded": excluded, "input_budget": available, "estimated_input_tokens": used, "output_reserve": output_reserve, "tool_reserve": tool_reserve, "remaining_reply_budget": output_reserve, "estimate": "4 characters per token; runtime counts unavailable"}


def graph_expand(con: sqlite3.Connection, project: str, node_id: str, *, visibility: str = "ordinary", max_hops: int = 2) -> list[dict[str, Any]]:
    if max_hops not in (0, 1, 2):
        raise MemoryError("Graph expansion is limited to two hops")
    allowed = {row["id"] for row in con.execute("SELECT id FROM memory_nodes WHERE project=? AND sensitivity=?", (project, visibility))}
    visited = {node_id}
    if node_id not in allowed:
        return []
    results = []
    frontier = {node_id}
    for hop in range(1, max_hops + 1):
        if not frontier:
            break
        marks = ",".join("?" for _ in frontier)
        rows = con.execute(f"SELECT * FROM memory_edges WHERE project=? AND (source_id IN ({marks}) OR target_id IN ({marks}))", (project, *frontier, *frontier)).fetchall()
        following = set()
        for edge in rows:
            other = edge["target_id"] if edge["source_id"] in frontier else edge["source_id"]
            if other in allowed and other not in visited:
                item = con.execute("SELECT * FROM memory_nodes WHERE id=? AND project=?", (other, project)).fetchone()
                if item:
                    results.append({"hop": hop, "relation": edge["relation"], "node": dict(item)})
                    following.add(other)
                    visited.add(other)
        frontier = following
    return results
