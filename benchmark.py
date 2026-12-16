#!/usr/bin/env python3
"""Yaadgar benchmark: shared memory vs no-memory baseline.

Same synthetic ticket queue, two arms:
  A) Baseline — agents with no shared memory re-solve every ticket.
  B) Yaadgar  — agents check shared memory first (Meko in production,
     local store here), solve once, write back resolution + trace.

Reports tokens, modeled latency, reuse rate and correctness for both.
Token counts are estimated consistently (~4 chars/token) from the exact
context each arm would send an LLM; latency is modeled at 50 tok/s.
"""
from __future__ import annotations

from yaadgar.agents import ColdAgent, MemoryAgent
from yaadgar.memory import InMemoryStore
from yaadgar.tickets import ISSUES, build_tickets


def run_arm(name: str, agents: list, tickets) -> dict:
    results = []
    for i, ticket in enumerate(tickets):
        agent = agents[i % len(agents)]  # round-robin: different agents
        results.append(agent.handle(ticket))
    total_tokens = sum(r.tokens for r in results)
    total_seconds = sum(r.seconds for r in results)
    memory_hits = sum(1 for r in results if r.source == "memory")
    correct = sum(1 for r in results if r.correct)
    return {
        "name": name,
        "tickets": len(results),
        "tokens": total_tokens,
        "seconds": total_seconds,
        "memory_hits": memory_hits,
        "correct": correct,
        "results": results,
    }


def main() -> None:
    tickets = build_tickets()
    print("=" * 68)
    print("Yaadgar benchmark — 'Never Solve It Twice'")
    print(f"Queue: {len(tickets)} tickets, {len(ISSUES)} root-cause issues, "
          f"3 agents round-robin")
    print("=" * 68)

    baseline = run_arm(
        "Baseline (no memory)",
        [ColdAgent(f"agent-{c}") for c in "ABC"],
        tickets,
    )

    memory = InMemoryStore()
    yaadgar = run_arm(
        "Yaadgar (shared memory)",
        [MemoryAgent(f"agent-{c}", memory) for c in "ABC"],
        tickets,
    )

    for arm in (baseline, yaadgar):
        print(f"\n{arm['name']}")
        print(f"  tickets handled : {arm['tickets']}")
        print(f"  total tokens    : {arm['tokens']:,}")
        print(f"  modeled latency : {arm['seconds']:.1f}s total, "
              f"{arm['seconds'] / arm['tickets']:.2f}s/ticket")
        print(f"  solved from memory: {arm['memory_hits']}"
              f" ({arm['memory_hits'] / arm['tickets']:.0%})")
        print(f"  correct         : {arm['correct']}/{arm['tickets']}")

    token_saving = 1 - yaadgar["tokens"] / baseline["tokens"]
    time_saving = 1 - yaadgar["seconds"] / baseline["seconds"]
    print("\n" + "-" * 68)
    print(f"Token saving : {token_saving:.1%} "
          f"({baseline['tokens'] - yaadgar['tokens']:,} tokens not spent)")
    print(f"Time saving  : {time_saving:.1%} "
          f"({baseline['seconds'] - yaadgar['seconds']:.1f}s not waited)")
    print(f"Memory records written: {len(memory.all())} "
          f"(one per root cause, reused "
          f"{sum(r.hits for r in memory.all())} times)")
    print("\nAudit trail (who solved what, reuse count):")
    for record in sorted(memory.all(), key=lambda r: -r.hits):
        print(f"  {record.key:<26} solved by {record.solved_by}, "
              f"reused {record.hits}x, trace steps {len(record.decision_trace)}")
    print("\nNote: synthetic tickets; token/latency model stated in "
          "yaadgar/agents.py. Production swaps InMemoryStore for "
          "MekoMemoryStore (MCP) — agents unchanged.")


if __name__ == "__main__":
    main()
