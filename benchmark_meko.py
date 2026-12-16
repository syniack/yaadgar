#!/usr/bin/env python3
"""Yaadgar benchmark against REAL Meko (yaadgar datapack via MCP).

Same 48-ticket queue and same token accounting as benchmark.py, but
retrieval/write-back go to the live Meko datapack. A unique namespace
per run isolates records so repeats from earlier runs cannot leak in.
Wall-clock time includes real MCP round-trips.
"""
import sys
import time
import uuid

from benchmark import run_arm
from yaadgar.agents import ColdAgent, MemoryAgent
from yaadgar.memory import MekoMemoryStore
from yaadgar.tickets import ISSUES, build_tickets

import os
DATAPACK_ID = os.environ.get("MEKO_DATAPACK_ID", "")  # set to your datapack UUID


def main() -> None:
    namespace = sys.argv[1] if len(sys.argv) > 1 else f"bench-{uuid.uuid4().hex[:8]}"
    tickets = build_tickets()
    print(f"Real-Meko benchmark: {len(tickets)} tickets, {len(ISSUES)} issues, "
          f"namespace={namespace}")

    baseline = run_arm(
        "Baseline (no memory)",
        [ColdAgent(f"agent-{c}") for c in "ABC"],
        tickets,
    )

    store = MekoMemoryStore(DATAPACK_ID, namespace=namespace)
    t0 = time.time()
    yaadgar = run_arm(
        "Yaadgar (real Meko)",
        [MemoryAgent(f"agent-{c}", store) for c in "ABC"],
        tickets,
    )
    wall = time.time() - t0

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
    print(f"\nToken saving : {token_saving:.1%} "
          f"({baseline['tokens'] - yaadgar['tokens']:,} tokens not spent)")
    print(f"Real-Meko wall time: {wall:.1f}s for {len(tickets)} tickets "
          f"({wall / len(tickets):.1f}s/ticket incl. MCP round-trips)")
    records = store.all()
    print(f"Memory records in datapack (namespace {namespace}): {len(records)}")
    for record in sorted(records, key=lambda r: -r.hits):
        print(f"  {record.key:<26} solved by {record.solved_by}, "
              f"reused {record.hits}x")
    wrong = [r for r in yaadgar["results"] if not r.correct]
    if wrong:
        print("Incorrect retrievals:")
        for r in wrong:
            print(f"  ticket {r.ticket_id}: got {r.memory_key} "
                  f"score {r.retrieval_score:.3f}")


if __name__ == "__main__":
    main()
