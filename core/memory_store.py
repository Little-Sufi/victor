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
                    archived INTEGER NOT NULL DEFAULT 0
                )"""
                    )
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
    ) -> str:
        content = content.strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")
        now = datetime.now(timezone.utc).isoformat()
        memory_id = f"mem_{uuid.uuid4().hex[:16]}"
        with self._lock, closing(self._connect()) as conn:
            with conn:
                conn.execute(
                    "INSERT INTO memories(id, content, category, tags, importance, source, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        memory_id,
                        content,
                        category.strip() or "general",
                        json.dumps(tags or []),
                        max(0.0, min(float(importance), 1.0)),
                        source,
                        now,
                        now,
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
