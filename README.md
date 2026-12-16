# Yaadgar — Never Solve It Twice

**ContextCon (Yugabyte, HackerEarth) entry** · Theme 02 *Agentic support:
"Never Solve It Twice"* + Theme 08 *Token efficiency* · Deadline
**17 Jan 2027, 11:59 PM PT** · Prize pool $10,000

![Yaadgar cover](cover.png)

Support queues repeat themselves. The same root cause arrives dozens of
times, worded differently, handled by different agents — and every time,
a stateless AI agent re-reads the runbook, re-derives the diagnosis, and
re-spends the tokens. Yaadgar (Urdu: *the one who remembers*) fixes that
with shared memory.

## How it works

1. **Agent A** gets a ticket, checks shared memory, misses, solves it
   cold — then writes back the **resolution + full decision trace**,
   tagged with provenance (who solved it, what it cost).
2. **Agent B** (a different agent, later) gets a paraphrased repeat,
   retrieves Agent A's record from shared memory, and answers from it.
   No runbook re-read, no re-derivation.
3. Every reuse is counted, so the memory **learns which knowledge
   actually pays** and the audit trail answers "why did the agent do
   that?" in seconds.

In production the shared memory is **Meko**, Yugabyte's context engine:
one governed datapack per project, reached over a single MCP endpoint,
with relevance-scored retrieval and decision tracing. Yaadgar codes
against a small `MemoryStore` interface, so the local stores in this
repo and `MekoMemoryStore` are interchangeable — the agents never change.

## Benchmark — local store (synthetic queue, stated token model)

48 tickets · 8 root-cause issues · 6 paraphrased reports each · 3 agents
round-robin. Token counts are estimated consistently (~4 chars/token)
from the exact context each arm would send an LLM; latency is modeled at
50 tokens/sec. Run it: `python3 benchmark.py`

| Arm | Tokens | Modeled latency | From memory | Correct |
|---|---|---|---|---|
| Baseline (no memory) | 17,175 | 343.5s (7.16s/ticket) | 0% | 48/48 |
| **Yaadgar (shared memory)** | **12,106** | **242.1s (5.04s/ticket)** | **75%** | **48/48** |

**29.5% fewer tokens and 29.5% less waiting**, at equal correctness,
from just 8 memory records reused 36 times. Savings grow with queue
repetition: every repeat after the first solve is nearly free.

## Benchmark — real Meko (live datapack, 2026-12-16)

Same 48 tickets, same token accounting, but retrieval and write-back
go to the live **yaadgar datapack** on Meko over MCP
(`benchmark_meko.py`, namespace-isolated per run). Smoke test first:
Agent A stored a resolution, a fresh Agent B instance retrieved it on
the first search (Meko score 0.317).

| Arm | Tokens | Modeled latency | From memory | Correct |
|---|---|---|---|---|
| Baseline (no memory) | 17,175 | 343.5s (7.16s/ticket) | 0% | 48/48 |
| **Yaadgar (real Meko)** | **13,244** | **264.9s (5.52s/ticket)** | **62% (30/48)** | **48/48** |

**22.9% fewer tokens at equal correctness on real Meko**, 8 records
written to the datapack, 185.8s wall time for 48 tickets including MCP
round-trips (3.9s/ticket).

Calibration finding, reported honestly: Meko's raw semantic scores for
wrong-issue matches (0.21–0.45) overlap correct ones, so trusting the
raw score at a 0.15 threshold gave 94% reuse but only 17/48 correct.
Yaadgar therefore re-ranks Meko candidates with a lexical tag/text
precision gate (local score ≥ 0.16) before reuse — that restored
48/48 correctness while keeping most of the saving. Local-store
numbers above (29.5%) are the optimistic bound; real-Meko 22.9% is
the number we stand behind.

Honest limits: tickets are synthetic; retrieval here is keyword/tag
scoring mirroring Meko's relevance contract, not embeddings; the token
model is an estimate, stated in `yaadgar/agents.py`, not a billing meter.

## Layout

```
yaadgar/
  memory.py    MemoryStore interface + InMemory/SQLite + real Meko MCP store
  agents.py    ColdAgent (baseline) vs MemoryAgent (check memory, write back)
  tickets.py   Synthetic queue: 8 issues x 6 paraphrased reports + KB articles
benchmark.py   Baseline vs Yaadgar (local store)
benchmark_meko.py  Same benchmark against the live Meko datapack
smoke_meko.py  Agent A stores, Agent B retrieves — real-Meko smoke test
tests/         6 tests: queue, stores, cross-agent reuse, savings, Meko roundtrip
PLAN.md        Submission requirements, judging map, remaining work
```

## Run

```bash
python3 benchmark.py          # local store, no dependencies, Python 3.10+
python3 smoke_meko.py         # real Meko (needs MCP client + API key)
python3 benchmark_meko.py     # 48 tickets against live Meko datapack
python3 tests/test_yaadgar.py # or: python3 -m pytest tests/ -q
```

## Real-Meko setup

Set `MEKO_DATAPACK_ID` to your datapack UUID and `MEKO_MCP_CLIENT` to an
MCP client script that calls https://mcp.mekodata.ai/mcp with your Bearer
API key (generate one at cloud.mekodata.ai → Settings → Security). No key
is stored in this repo.

## Screenshots

Cover image above; demo video/screenshots to be added before final submission.

## License

MIT — see `LICENSE`.
