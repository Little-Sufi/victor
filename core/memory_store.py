"""Durable, local memory store for VICTOR."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any


# Query words which occur in ordinary conversational questions but carry very
# little retrieval signal.  Keeping this local (rather than adding an NLP
# dependency) makes recall deterministic and usable while offline.
_STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could",
    "did", "do", "does", "for", "from", "had", "has", "have", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "please",
    "tell", "that", "the", "their", "them", "there", "this", "to", "was",
    "we", "what", "when", "where", "which", "who", "why", "with", "would",
    "you", "your",
}


def _tokenize(value: str) -> list[str]:
    """Return small, normalized terms suitable for weighted local matching."""
    terms: list[str] = []
    for raw in re.findall(r"[\w]+", value.casefold(), flags=re.UNICODE):
        if len(raw) < 2 or raw in _STOP_WORDS:
            continue
        # A deliberately conservative stemmer handles the common singular /
        # plural and gerund forms found in conversational recall queries.
        term = raw
        if len(term) > 5 and term.endswith("ing"):
            term = term[:-3]
        elif len(term) > 4 and term.endswith("ed"):
            term = term[:-2]
        elif len(term) > 5 and term.endswith(("xes", "zes", "ches", "shes")):
            term = term[:-2]
        elif len(term) > 3 and term.endswith("s"):
            term = term[:-1]
        if term and term not in _STOP_WORDS:
            terms.append(term)
    return terms


class MemoryStore:
    """Small SQLite-backed memory layer with deterministic recall."""

    def __init__(self, path: str | None = None) -> None:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.path = path or os.path.join(project_root, "data", "victor_memory.db")
        parent = os.path.dirname(os.path.abspath(self.path))
        os.makedirs(parent, exist_ok=True)
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def _initialize(self) -> None:
        with closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    """CREATE TABLE IF NOT EXISTS memories (
                    id TEXT PRIMARY KEY,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'general',
                    tags TEXT NOT NULL DEFAULT '[]',
                    importance REAL NOT NULL DEFAULT 0.5,
                    source TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    archived INTEGER NOT NULL DEFAULT 0,
                    embedding TEXT NOT NULL DEFAULT '[]',
                    trust_level TEXT NOT NULL DEFAULT 'user_trusted'
                )"""
                    )
                cols = {r[1] for r in conn.execute("PRAGMA table_info(memories)").fetchall()}
                if "embedding" not in cols:
                    conn.execute("ALTER TABLE memories ADD COLUMN embedding TEXT NOT NULL DEFAULT '[]'")
                if "trust_level" not in cols:
                    conn.execute("ALTER TABLE memories ADD COLUMN trust_level TEXT NOT NULL DEFAULT 'user_trusted'")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_memories_created ON memories(created_at)")

    def remember(
        self,
        content: str,
        *,
        category: str = "general",
        tags: list[str] | None = None,
        importance: float = 0.5,
        source: str = "user",
        trust_level: str | None = None,
    ) -> str:
        from core.provenance import can_persist_as_rule, classify_trust_level

        content = content.strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")
        clean_cat = category.strip() or "general"
        resolved_trust = trust_level or classify_trust_level(source)
        if clean_cat.lower() in {"rule", "directive", "policy"}:
            ok, reason = can_persist_as_rule(source, content)
            if not ok:
                raise ValueError(reason)
        now = datetime.now(timezone.utc).isoformat()
        memory_id = f"mem_{uuid.uuid4().hex[:16]}"
        with self._lock, closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    "INSERT INTO memories(id, content, category, tags, importance, source, created_at, updated_at, trust_level) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        memory_id,
                        content,
                        clean_cat,
                        json.dumps(tags or []),
                        max(0.0, min(float(importance), 1.0)),
                        source,
                        now,
                        now,
                        resolved_trust,
                    ),
                )
        return memory_id

    def recall(self, query: str = "", *, category: str = "", limit: int = 10) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 100))
        query = query.strip()
        category = category.strip()
        clauses = ["archived = 0"]
        params: list[Any] = []
        if category:
            clauses.append("category = ?")
            params.append(category)
        where = " AND ".join(clauses)

        query_terms = _tokenize(query)
        with self._lock, closing(self._connect()) as conn:
            # Do the inexpensive archived/category filtering in SQLite, then
            # score a bounded candidate set locally.  This avoids the old
            # whole-query LIKE behaviour while preventing an unbounded content
            # read for large memory vaults.
            rows = conn.execute(
                f"SELECT * FROM memories WHERE {where} ORDER BY importance DESC, updated_at DESC LIMIT ?",
                (*params, max(200, min(5000, limit * 50))),
            ).fetchall()

        memories = [self._row(row) for row in rows]
        if not query_terms:
            memories.sort(key=self._rank_without_query, reverse=True)
            return memories[:limit]

        ranked: list[tuple[float, dict[str, Any]]] = []
        query_set = set(query_terms)
        for memory in memories:
            content_terms = set(_tokenize(str(memory.get("content", ""))))
            tag_terms = set()
            for tag in memory.get("tags", []):
                tag_terms.update(_tokenize(str(tag)))
            content_hits = query_set & content_terms
            tag_hits = query_set & tag_terms
            if not content_hits and not tag_hits:
                continue

            # Tags are an explicit user signal, while content matches provide
            # the broader natural-language recall path.  Partial coverage is
            # useful for longer questions, with a small phrase bonus when all
            # meaningful terms are present.
            score = (len(content_hits) * 3.0) + (len(tag_hits) * 4.0)
            coverage = (len(content_hits | tag_hits) / len(query_set))
            score += coverage * 2.0
            if query_set <= (content_terms | tag_terms):
                score += 2.0
            score += self._recency_boost(memory.get("updated_at"))
            score += float(memory.get("importance", 0.5)) * 0.75
            ranked.append((score, memory))

        ranked.sort(key=lambda item: (item[0], self._rank_without_query(item[1])), reverse=True)
        exact_results = [memory for _, memory in ranked[:limit]]
        if len(exact_results) >= limit or not query:
            return exact_results

        # Localized trigram cosine similarity fallback for zero-API semantic/fuzzy recall
        seen_ids = {m["id"] for m in exact_results}
        q_trigrams = self._trigrams(query)
        if q_trigrams:
            fuzzy_ranked: list[tuple[float, dict[str, Any]]] = []
            for memory in memories:
                if memory["id"] in seen_ids:
                    continue
                doc_text = f"{memory.get('content', '')} {' '.join(memory.get('tags', []))}"
                d_trigrams = self._trigrams(doc_text)
                sim = self._jaccard(q_trigrams, d_trigrams)
                if sim >= 0.14:
                    score = sim * 5.0 + float(memory.get("importance", 0.5)) * 0.5
                    fuzzy_ranked.append((score, memory))
            fuzzy_ranked.sort(key=lambda item: item[0], reverse=True)
            for _, mem in fuzzy_ranked[: limit - len(exact_results)]:
                exact_results.append(mem)

        return exact_results

    @staticmethod
    def _trigrams(text: str) -> set[str]:
        norm = re.sub(r"\s+", " ", (text or "").casefold()).strip()
        if len(norm) < 3:
            return {norm} if norm else set()
        return {norm[i : i + 3] for i in range(len(norm) - 2)}

    @staticmethod
    def _jaccard(a: set[str], b: set[str]) -> float:
        if not a or not b:
            return 0.0
        inter = len(a & b)
        union = len(a | b)
        return inter / union if union else 0.0

    @staticmethod
    def _recency_boost(value: Any) -> float:
        try:
            timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
            if timestamp.tzinfo is None:
                timestamp = timestamp.replace(tzinfo=timezone.utc)
            age_days = max(0.0, (datetime.now(timezone.utc) - timestamp).total_seconds() / 86400)
            return 1.0 / (1.0 + age_days / 30.0)
        except (TypeError, ValueError, OverflowError):
            return 0.0

    @classmethod
    def _rank_without_query(cls, memory: dict[str, Any]) -> tuple[float, float, str]:
        return (
            float(memory.get("importance", 0.5)),
            cls._recency_boost(memory.get("updated_at")),
            str(memory.get("updated_at", "")),
        )

    def forget(self, memory_id: str) -> bool:
        with self._lock, closing(self._connect()) as conn:
            with conn:
                cursor = conn.execute("UPDATE memories SET archived = 1, updated_at = ? WHERE id = ?", (datetime.now(timezone.utc).isoformat(), memory_id.strip()))
                return cursor.rowcount > 0

    def record_turn(self, role: str, content: str, *, session_id: str = "") -> str:
        return self.remember(
            content,
            category="conversation",
            tags=[role, session_id] if session_id else [role],
            importance=0.2,
            source="conversation",
        )

    def summary(self, limit: int = 25) -> str:
        memories = self.recall(limit=limit)
        if not memories:
            return "Memory vault is empty."
        lines = [f"Memory vault contains {len(memories)} recent/high-importance entries:"]
        for item in memories:
            lines.append(f"- [{item['category']}] {item['content']}")
        return "\n".join(lines)

    @staticmethod
    def _row(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        try:
            data["tags"] = json.loads(data.get("tags", "[]"))
        except json.JSONDecodeError:
            data["tags"] = []
        return data

    def embed_with_ollama(self, text: str, model: str = "nomic-embed-text", host: str = "http://127.0.0.1:11434") -> list[float]:
        """Compute semantic vector embeddings locally via Ollama when available (zero cloud API)."""
        import urllib.request
        payload = json.dumps({"model": model, "input": text[:2000]}).encode("utf-8")
        try:
            req = urllib.request.Request(f"{host.rstrip('/')}/api/embed", data=payload, headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(req, timeout=4) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                embs = data.get("embeddings") or []
                return [float(x) for x in embs[0]] if embs else []
        except Exception:
            return []

    def index_markdown_vault(self, vault_path: str, *, category: str = "vault", max_files: int = 200) -> dict[str, Any]:
        """Index an Obsidian/Markdown knowledge vault into VICTOR's persistent Second Brain."""
        from pathlib import Path
        root = Path(vault_path).expanduser().resolve()
        if not root.is_dir():
            return {"indexed": 0, "error": f"Directory not found: {root}"}
        count = 0
        for md in sorted(root.rglob("*.md"))[:max_files]:
            try:
                raw = md.read_text(encoding="utf-8", errors="replace").strip()
                if not raw:
                    continue
                snippet = f"[{md.stem}] {raw[:800]}"
                tags = ["obsidian", md.parent.name.lower()] + [t.lower() for t in re.findall(r"#([A-Za-z0-9_-]{2,30})", raw)[:6]]
                mid = self.remember(snippet, category=category, tags=list(dict.fromkeys(tags)), importance=0.65, source="vault")
                vec = self.embed_with_ollama(snippet)
                if vec:
                    with self._lock, closing(self._connect()) as conn:
                        with conn:
                            conn.execute("UPDATE memories SET embedding = ? WHERE id = ?", (json.dumps(vec), mid))
                count += 1
            except Exception:
                continue
        return {"indexed": count, "vault_path": str(root)}

    def export_3d_graph(self, limit: int = 120) -> dict[str, Any]:
        """Export memory vault nodes and shared-tag/category edges for 3D Neural City visualization."""
        import math
        items = self.recall(limit=limit)
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, str]] = []
        cats = sorted({m.get("category", "general") for m in items})
        cat_index = {c: i for i, c in enumerate(cats)}

        for idx, m in enumerate(items):
            ci = cat_index.get(m.get("category", "general"), 0)
            angle = (ci / max(1, len(cats))) * 2 * math.pi + (idx * 0.45)
            radius = 12.0 + (idx % 5) * 4.5
            nodes.append({
                "id": m["id"],
                "label": str(m["content"])[:60],
                "category": m.get("category", "general"),
                "tags": m.get("tags", []),
                "importance": float(m.get("importance", 0.5)),
                "x": round(math.cos(angle) * radius, 2),
                "y": round(float(m.get("importance", 0.5)) * 18.0 + (idx % 4) * 1.8, 2),
                "z": round(math.sin(angle) * radius, 2),
            })

        tag_buckets: dict[str, list[str]] = {}
        for m in items:
            for t in m.get("tags", []):
                tag_buckets.setdefault(str(t).lower(), []).append(m["id"])
        seen_edges: set[tuple[str, str]] = set()
        for ids in tag_buckets.values():
            for i in range(min(len(ids) - 1, 6)):
                pair = (ids[i], ids[i + 1])
                if pair not in seen_edges:
                    seen_edges.add(pair)
                    edges.append({"source": pair[0], "target": pair[1]})

        return {"nodes": nodes, "edges": edges, "categories": cats}
