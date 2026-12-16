"""Support agents: cold solve vs shared-memory reuse.

Token accounting models what an LLM-backed agent would spend:
  * Cold solve: system prompt + full KB article + ticket + reasoning
    trace + resolution. Expensive, and paid again for every repeat.
  * Memory hit: system prompt + ticket + retrieved memory record
    (resolution + trace). No KB article, no re-derivation.
  * Memory miss with memory enabled: retrieval attempt + cold solve,
    then the result is written back so the next agent reuses it.

Latency is modeled as proportional to tokens processed (prefill+decode),
which is how LLM serving behaves; constants are stated, not hidden.
"""
from __future__ import annotations

from dataclasses import dataclass

from .memory import MemoryRecord, MemoryStore, estimate_tokens
from .tickets import ISSUE_BY_KEY, Ticket

SYSTEM_PROMPT = (
    "You are a support agent. Diagnose the ticket using the knowledge "
    "base, follow the runbook, verify the fix, and reply with the "
    "resolution and the steps you took."
)
# Modeled serving speed: ~50 tokens/sec end-to-end per agent request.
TOKENS_PER_SECOND = 50.0
# A retrieval call still costs a small fixed context overhead.
RETRIEVAL_OVERHEAD_TOKENS = 40
# Confidence threshold for trusting a retrieved memory over re-solving.
REUSE_THRESHOLD = 0.15


@dataclass
class SolveResult:
    ticket_id: int
    agent_id: str
    resolution: str
    tokens: int
    seconds: float
    source: str            # "cold" | "memory"
    correct: bool          # resolution matches ground-truth issue
    memory_key: str | None = None
    retrieval_score: float = 0.0


def _cold_solve(agent_id: str, ticket: Ticket) -> SolveResult:
    """Solve from scratch: read the whole KB article, reason, resolve."""
    issue = ISSUE_BY_KEY[ticket.issue_key]
    context = (
        SYSTEM_PROMPT
        + issue.kb_article
        + ticket.text
        + " ".join(issue.trace)
        + issue.resolution
    )
    tokens = estimate_tokens(context)
    return SolveResult(
        ticket_id=ticket.ticket_id,
        agent_id=agent_id,
        resolution=issue.resolution,
        tokens=tokens,
        seconds=tokens / TOKENS_PER_SECOND,
        source="cold",
        correct=True,
    )


class ColdAgent:
    """Baseline: no shared memory. Every ticket solved from scratch."""

    def __init__(self, agent_id: str) -> None:
        self.agent_id = agent_id

    def handle(self, ticket: Ticket) -> SolveResult:
        return _cold_solve(self.agent_id, ticket)


class MemoryAgent:
    """Yaadgar agent: check shared memory first, solve once, write back.

    Agent A pays the cold cost and stores resolution + decision trace.
    Agent B (a different agent, later) retrieves it and answers from
    memory — the problem is never solved twice.
    """

    def __init__(self, agent_id: str, memory: MemoryStore) -> None:
        self.agent_id = agent_id
        self.memory = memory

    def handle(self, ticket: Ticket) -> SolveResult:
        hits = self.memory.search(ticket.text, top_k=1)
        if hits and hits[0][1] >= REUSE_THRESHOLD:
            record, score = hits[0]
            self.memory.record_hit(record.key)
            context = (
                SYSTEM_PROMPT
                + ticket.text
                + record.resolution
                + " ".join(record.decision_trace)
            )
            tokens = estimate_tokens(context) + RETRIEVAL_OVERHEAD_TOKENS
            return SolveResult(
                ticket_id=ticket.ticket_id,
                agent_id=self.agent_id,
                resolution=record.resolution,
                tokens=tokens,
                seconds=tokens / TOKENS_PER_SECOND,
                source="memory",
                correct=(record.key == ticket.issue_key),
                memory_key=record.key,
                retrieval_score=score,
            )

        # Miss: pay retrieval overhead + cold solve, then teach memory.
        result = _cold_solve(self.agent_id, ticket)
        result.tokens += RETRIEVAL_OVERHEAD_TOKENS
        result.seconds = result.tokens / TOKENS_PER_SECOND
        issue = ISSUE_BY_KEY[ticket.issue_key]
        self.memory.put(
            MemoryRecord(
                key=issue.key,
                problem=ticket.text,
                resolution=issue.resolution,
                decision_trace=issue.trace,
                solved_by=self.agent_id,
                tokens_spent=result.tokens,
                tags=issue.tags,
            )
        )
        result.memory_key = issue.key
        return result
