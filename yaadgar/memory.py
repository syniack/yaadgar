"""Memory-layer abstraction for Yaadgar.

The production backend is Meko (Yugabyte's context engine), reached over a
single MCP endpoint: every project gets a governed, isolated "datapack"
shared by all agents, holding conversations, memory, knowledge, artifacts
and decision traces.

This module defines the interface Yaadgar codes against, plus:
  * InMemoryStore  - dict-backed, for tests/demos
  * SQLiteStore    - persistent local store with the same semantics
  * MekoMemoryStore - real Meko backend over the MCP endpoint
                      (memory_add / memory_search / memory_get_all)

Swapping backends is a one-line change in the agents; nothing else moves.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import sqlite3
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field

_WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def estimate_tokens(text: str) -> int:
    """Rough token estimate (~4 chars/token), consistent across arms."""
    return max(1, len(text) // 4)


@dataclass
class MemoryRecord:
    """One solved problem, as stored in shared memory / a Meko datapack."""
    key: str                      # canonical problem signature
    problem: str                  # original ticket text
    resolution: str               # what fixed it
    decision_trace: list[str]     # why: steps the solving agent took
    solved_by: str                # agent id (provenance / auditability)
    tokens_spent: int             # cost of the original solve
    created_at: float = field(default_factory=time.time)
    hits: int = 0                 # times reused instead of re-solved
    tags: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, raw: str) -> "MemoryRecord":
        return cls(**json.loads(raw))


class MemoryStore(ABC):
    """Shared context layer. In production this is Meko via MCP."""

    @abstractmethod
    def put(self, record: MemoryRecord) -> None:
        """Store a resolution + decision trace for other agents."""

    @abstractmethod
    def search(self, query: str, top_k: int = 3) -> list[tuple[MemoryRecord, float]]:
        """Relevance-scored retrieval. Returns (record, score 0..1)."""

    @abstractmethod
    def record_hit(self, key: str) -> None:
        """Mark a record as reused (learning signal / audit)."""

    @abstractmethod
    def all(self) -> list[MemoryRecord]:
        """Every record (for audit / dashboard)."""


def _score(query_tokens: set[str], record: MemoryRecord) -> float:
    """Jaccard overlap between query and stored problem+tags.

    Meko scores retrievals for relevance server-side; locally we mirror
    that contract so agents behave identically against either backend.
    """
    doc = tokenize(record.problem)
    tags = set(record.tags)
    if not query_tokens:
        return 0.0
    tag_score = len(query_tokens & tags) / max(1, len(tags))
    text_score = len(query_tokens & doc) / max(1, min(len(query_tokens), len(doc)))
    return 0.7 * tag_score + 0.3 * text_score


class InMemoryStore(MemoryStore):
    def __init__(self) -> None:
        self._records: dict[str, MemoryRecord] = {}

    def put(self, record: MemoryRecord) -> None:
        existing = self._records.get(record.key)
        if existing:
            record.hits = max(record.hits, existing.hits)
        self._records[record.key] = record

    def search(self, query: str, top_k: int = 3) -> list[tuple[MemoryRecord, float]]:
        q = tokenize(query)
        scored = [(r, _score(q, r)) for r in self._records.values()]
        scored = [(r, s) for r, s in scored if s > 0]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    def record_hit(self, key: str) -> None:
        if key in self._records:
            self._records[key].hits += 1

    def all(self) -> list[MemoryRecord]:
        return list(self._records.values())


class SQLiteStore(MemoryStore):
    """Persistent local datapack. Same semantics, survives restarts."""

    def __init__(self, path: str = "yaadgar_memory.db") -> None:
        self._db = sqlite3.connect(path)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS memory (key TEXT PRIMARY KEY, payload TEXT)"
        )
        self._db.commit()

    def put(self, record: MemoryRecord) -> None:
        self._db.execute(
            "INSERT OR REPLACE INTO memory VALUES (?, ?)",
            (record.key, record.to_json()),
        )
        self._db.commit()

    def search(self, query: str, top_k: int = 3) -> list[tuple[MemoryRecord, float]]:
        q = tokenize(query)
        scored = [(r, _score(q, r)) for r in self.all()]
        scored = [(r, s) for r, s in scored if s > 0]
        scored.sort(key=lambda pair: pair[1], reverse=True)
        return scored[:top_k]

    def record_hit(self, key: str) -> None:
        rows = self._db.execute(
            "SELECT payload FROM memory WHERE key = ?", (key,)
        ).fetchone()
        if rows:
            record = MemoryRecord.from_json(rows[0])
            record.hits += 1
            self.put(record)

    def all(self) -> list[MemoryRecord]:
        return [
            MemoryRecord.from_json(row[0])
            for row in self._db.execute("SELECT payload FROM memory")
        ]


class MekoMemoryStore(MemoryStore):
    """Production backend: Meko context engine over its MCP endpoint.

    Calls go through an MCP client script (path from the
    MEKO_MCP_CLIENT environment variable) that talks to
    https://mcp.mekodata.ai/mcp with a Bearer API key — no key ever
    lives in this repo. See README for setup. Each record is stored as a Meko memory whose text is
    human-readable (problem, resolution, decision trace, provenance)
    and ends with a machine-readable JSON payload so retrieval can
    reconstruct the exact MemoryRecord. A namespace tag isolates
    runs (smoke test vs benchmark) inside the shared datapack;
    search filters to the namespace after Meko's relevance ranking.
    """

    DEFAULT_CLIENT = os.environ.get("MEKO_MCP_CLIENT", "meko_mcp_client.py")
    MARKER = "YAADGAR_RECORD_JSON:"

    def __init__(
        self,
        datapack_id: str,
        conversation_id: str | None = None,
        namespace: str = "yaadgar",
        agent_id: str = "yaadgar",
        client_path: str | None = None,
    ) -> None:
        self.datapack_id = datapack_id
        self.conversation_id = conversation_id
        self.namespace = namespace
        self.agent_id = agent_id
        self.client_path = client_path or self.DEFAULT_CLIENT
        self._hits: dict[str, int] = {}
        self._cache: dict[str, MemoryRecord] = {}

    # -- MCP plumbing -------------------------------------------------
    def _call(self, tool: str, arguments: dict):
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False
        ) as fh:
            json.dump(arguments, fh)
            args_file = fh.name
        try:
            proc = subprocess.run(
                ["python3", self.client_path, "call-tool",
                 "--name", tool, "--arguments-file", args_file],
                capture_output=True, text=True, timeout=120,
            )
        finally:
            os.unlink(args_file)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Meko MCP {tool} failed: {proc.stderr.strip()[:300]}"
            )
        result = json.loads(proc.stdout)
        if result.get("isError"):
            raise RuntimeError(f"Meko MCP {tool} returned an error result")
        texts = [
            c.get("text", "") for c in result.get("content", [])
            if c.get("type") == "text"
        ]
        raw = "\n".join(texts)
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            return raw

    def _ensure_conversation(self) -> str:
        if not self.conversation_id:
            created = self._call("conversation_create", {
                "agent_id": self.agent_id,
                "title": f"Yaadgar ({self.namespace})",
                "datapack_id": self.datapack_id,
            })
            cid = created.get("id") if isinstance(created, dict) else None
            if not cid:
                raise RuntimeError(f"conversation_create gave no id: {created!r}")
            self.conversation_id = cid
        return self.conversation_id

    # -- record (de)serialisation --------------------------------------
    def _record_text(self, record: MemoryRecord) -> str:
        payload = asdict(record)
        payload["namespace"] = self.namespace
        trace = "\n".join(f"  - {step}" for step in record.decision_trace)
        return (
            f"[yaadgar:{self.namespace}] Support resolution "
            f"'{record.key}' solved by {record.solved_by}.\n"
            f"Problem: {record.problem}\n"
            f"Resolution: {record.resolution}\n"
            f"Decision trace:\n{trace}\n"
            f"Tags: {', '.join(record.tags)}\n"
            f"{self.MARKER} {json.dumps(payload)}"
        )

    def _parse_record(self, text: str) -> MemoryRecord | None:
        if not text or self.MARKER not in text:
            return None
        try:
            payload = json.loads(text.split(self.MARKER, 1)[1].strip())
        except json.JSONDecodeError:
            return None
        if payload.pop("namespace", None) != self.namespace:
            return None
        record = MemoryRecord(**payload)
        record.hits = max(record.hits, self._hits.get(record.key, 0))
        return record

    @staticmethod
    def _result_items(payload) -> list[dict]:
        if isinstance(payload, dict):
            for key in ("results", "memories", "items", "data"):
                if isinstance(payload.get(key), list):
                    return payload[key]
            return [payload]
        if isinstance(payload, list):
            return payload
        return []

    @staticmethod
    def _item_text(item: dict) -> str:
        for key in ("memory", "text", "content", "value"):
            if isinstance(item.get(key), str):
                return item[key]
        return ""

    @staticmethod
    def _item_score(item: dict) -> float:
        for key in ("score", "relevance", "similarity"):
            if isinstance(item.get(key), (int, float)):
                return float(item[key])
        return 1.0

    # -- MemoryStore interface -----------------------------------------
    def put(self, record: MemoryRecord) -> None:
        cid = self._ensure_conversation()
        self._call("memory_add", {
            "text": self._record_text(record),
            "conversation_id": cid,
            "agent_id": f"yaadgar:{record.solved_by}",
            "datapack_id": self.datapack_id,
            "metadata": json.dumps({
                "yaadgar_key": record.key,
                "namespace": self.namespace,
                "solved_by": record.solved_by,
            }),
        })
        # Decision trace as a conversation turn, for Meko trace/audit.
        self._call("conversation_add_message", {
            "conversation_id": cid,
            "agent_id": self.agent_id,
            "datapack_id": self.datapack_id,
            "input": record.problem,
            "output": record.resolution,
            "reasoning": " ".join(record.decision_trace),
        })
        self._cache[record.key] = record

    def search(self, query: str, top_k: int = 3) -> list[tuple[MemoryRecord, float]]:
        cid = self._ensure_conversation()
        payload = self._call("memory_search", {
            "query": query,
            "conversation_id": cid,
            "agent_id": self.agent_id,
            "datapack_id": self.datapack_id,
            "limit": 50,
        })
        # Precision gate: Meko's semantic scores for wrong-issue matches
        # overlap correct ones (measured 0.21-0.45 wrong vs 0.32 correct
        # on first real run), so candidates are re-ranked with the local
        # tag/text score and only lexical-verified matches are returned.
        # Returned score = local score + 0.1 * Meko score.
        query_tokens = tokenize(query)
        out: list[tuple[MemoryRecord, float]] = []
        seen: set[str] = set()
        for item in self._result_items(payload):
            if not isinstance(item, dict):
                continue
            record = self._parse_record(self._item_text(item))
            if record is None or record.key in seen:
                continue
            seen.add(record.key)
            local = _score(query_tokens, record)
            if local < 0.16:
                continue
            self._cache[record.key] = record
            out.append((record, local + 0.1 * self._item_score(item)))
        out.sort(key=lambda pair: pair[1], reverse=True)
        return out[:top_k]

    def record_hit(self, key: str) -> None:
        self._hits[key] = self._hits.get(key, 0) + 1
        if key in self._cache:
            self._cache[key].hits = self._hits[key]

    def all(self) -> list[MemoryRecord]:
        cid = self._ensure_conversation()
        payload = self._call("memory_get_all", {
            "conversation_id": cid,
            "agent_id": self.agent_id,
            "datapack_id": self.datapack_id,
            "page_size": 100,
        })
        records: dict[str, MemoryRecord] = {}
        for item in self._result_items(payload):
            if not isinstance(item, dict):
                continue
            record = self._parse_record(self._item_text(item))
            if record is not None:
                records[record.key] = record
        for key, record in self._cache.items():
            records.setdefault(key, record)
        return list(records.values())
