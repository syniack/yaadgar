#!/usr/bin/env python3
"""Real-Meko smoke test: Agent A stores a resolution in the yaadgar
datapack, Agent B (fresh store instance) searches and retrieves it."""
import time

from yaadgar.memory import MekoMemoryStore, MemoryRecord

import os
DATAPACK_ID = os.environ.get("MEKO_DATAPACK_ID", "")  # set to your datapack UUID


def main() -> None:
    store_a = MekoMemoryStore(DATAPACK_ID, namespace="smoke-2026-12-16")
    record = MemoryRecord(
        key="smoke-printer-spooler",
        problem="Office printer queue stuck, jobs pending forever after a paper jam",
        resolution="Clear the jam, restart the print spooler service, "
                   "then re-send the oldest job first to verify.",
        decision_trace=[
            "Matched symptom: queue stuck after paper jam",
            "Checked spooler service state: running but wedged",
            "Cleared jam, restarted spooler, verified oldest job prints",
        ],
        solved_by="agent-A",
        tokens_spent=320,
        tags=["printer", "spooler", "queue", "jam"],
    )
    t0 = time.time()
    store_a.put(record)
    print(f"Agent A stored '{record.key}' in {time.time()-t0:.1f}s "
          f"(conversation {store_a.conversation_id})")

    # Fresh instance = a different agent process; same datapack+namespace.
    store_b = MekoMemoryStore(DATAPACK_ID, namespace="smoke-2026-12-16")
    for attempt in range(3):
        t0 = time.time()
        hits = store_b.search(
            "printer jobs stuck in queue after paper jam, nothing prints",
            top_k=3,
        )
        print(f"Agent B search attempt {attempt+1} ({time.time()-t0:.1f}s): "
              f"{[(r.key, round(s, 3)) for r, s in hits]}")
        if hits and hits[0][0].key == record.key:
            found = hits[0][0]
            print(f"RETRIEVED resolution: {found.resolution}")
            print(f"solved_by={found.solved_by} trace_steps={len(found.decision_trace)}")
            print("SMOKE TEST PASS")
            return
        time.sleep(5)  # allow indexing lag
    raise SystemExit("SMOKE TEST FAIL: Agent B did not retrieve Agent A's record")


if __name__ == "__main__":
    main()
