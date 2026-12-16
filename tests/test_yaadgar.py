"""Yaadgar tests. Run: python3 -m pytest tests/ -q  (or python3 tests/test_yaadgar.py)"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from yaadgar.agents import ColdAgent, MemoryAgent  # noqa: E402
from yaadgar.memory import InMemoryStore, MekoMemoryStore, MemoryRecord, SQLiteStore  # noqa: E402
from yaadgar.tickets import ISSUES, Ticket, build_tickets  # noqa: E402


def test_ticket_queue_shape():
    tickets = build_tickets()
    assert len(tickets) == sum(len(i.reports) for i in ISSUES)
    assert len({t.issue_key for t in tickets}) == len(ISSUES)


def test_memory_roundtrip_and_search():
    store = InMemoryStore()
    store.put(MemoryRecord(
        key="k1", problem="password reset loop", resolution="fresh link",
        decision_trace=["checked KB"], solved_by="agent-A",
        tokens_spent=300, tags=["password", "reset"],
    ))
    hits = store.search("password reset keeps looping")
    assert hits and hits[0][0].key == "k1" and hits[0][1] > 0
    store.record_hit("k1")
    assert store.all()[0].hits == 1


def test_sqlite_store_persists(tmp_path=None):
    path = "/tmp/yaadgar_test.db"
    if os.path.exists(path):
        os.remove(path)
    store = SQLiteStore(path)
    store.put(MemoryRecord(
        key="k2", problem="webhook 401", resolution="raw body HMAC",
        decision_trace=["checked signature"], solved_by="agent-B",
        tokens_spent=280, tags=["webhook", "401"],
    ))
    reopened = SQLiteStore(path)
    assert [r.key for r in reopened.all()] == ["k2"]
    assert reopened.search("webhook signature 401")[0][0].key == "k2"


def test_agent_b_reuses_agent_a_solution():
    memory = InMemoryStore()
    agent_a = MemoryAgent("agent-A", memory)
    agent_b = MemoryAgent("agent-B", memory)
    first = agent_a.handle(Ticket(0, "Password reset link keeps sending me back to the login page", "password-reset-loop"))
    assert first.source == "cold"
    second = agent_b.handle(Ticket(1, "Forgot password flow never lets me set a new password, just loops", "password-reset-loop"))
    assert second.source == "memory"
    assert second.correct
    assert second.tokens < first.tokens
    record = memory.all()[0]
    assert record.solved_by == "agent-A" and record.hits == 1
    assert record.decision_trace  # trace stored for audit


def test_memory_arm_beats_baseline_on_tokens():
    tickets = build_tickets()
    cold = [ColdAgent(f"agent-{c}") for c in "ABC"]
    baseline_tokens = sum(cold[i % 3].handle(t).tokens for i, t in enumerate(tickets))
    memory = InMemoryStore()
    warm = [MemoryAgent(f"agent-{c}", memory) for c in "ABC"]
    results = [warm[i % 3].handle(t) for i, t in enumerate(tickets)]
    assert sum(r.tokens for r in results) < baseline_tokens
    assert all(r.correct for r in results)
    assert sum(1 for r in results if r.source == "memory") >= 30


def test_meko_store_record_roundtrip_offline():
    store = MekoMemoryStore("datapack-uuid", namespace="test-ns")
    record = MemoryRecord(
        key="k3", problem="sso redirect loop", resolution="fix ACS URL",
        decision_trace=["checked ACS"], solved_by="agent-A",
        tokens_spent=250, tags=["sso", "saml"],
    )
    parsed = store._parse_record(store._record_text(record))
    assert parsed is not None and parsed.key == "k3"
    assert parsed.resolution == "fix ACS URL"
    # Records from another namespace are isolated out.
    other = MekoMemoryStore("datapack-uuid", namespace="other-ns")
    assert other._parse_record(store._record_text(record)) is None


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
    print("All tests passed.")
