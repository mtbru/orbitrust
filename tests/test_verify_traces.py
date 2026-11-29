"""
The Copernicus trace check of a record: every product asked again, a
few at a time over one connection; a fully positive answer is reused
for TRACE_REUSE_S, and only for the same products.
"""

import threading
import time

import pytest

from orbitrust import record, trace


def manifest(count, salt=""):
    return {
        "products": {
            f"P{i}{salt}": {"product": f"P{i}{salt}", "trace": {"hash": f"h{i}"}}
            for i in range(count)
        }
    }


@pytest.fixture
def traces(monkeypatch):
    """trace.recheck faked: 0.2 s each; `bad` products fail."""
    state = {"calls": 0, "bad": set(), "clients": set(), "busy": 0, "most": 0}
    lock = threading.Lock()

    def recheck(stored, client=None):
        with lock:
            state["calls"] += 1
            state["clients"].add(id(client))
            state["busy"] += 1
            state["most"] = max(state["most"], state["busy"])
        time.sleep(0.2)
        with lock:
            state["busy"] -= 1
        if stored["product"] in state["bad"]:
            return False, "the product hash changed"
        return True, "found, hash unchanged"

    monkeypatch.setattr(trace, "recheck", recheck)
    monkeypatch.setattr(record, "trace_answers", {})
    return state


def test_products_are_asked_a_few_at_a_time_over_one_connection(traces):
    started = time.monotonic()
    check = record.check_traces(manifest(16), online=True)
    assert check.ok is True and check.detail == "16 of 16 products found, hashes unchanged"
    assert traces["calls"] == 16
    assert time.monotonic() - started < 16 * 0.2 / 2
    assert traces["most"] <= record.TRACE_WORKERS
    assert len(traces["clients"]) == 1 and id(None) not in traces["clients"]


def test_a_positive_answer_is_reused_and_says_when_it_was_found(traces):
    first = record.check_traces(manifest(4), online=True)
    again = record.check_traces(manifest(4), online=True)
    assert traces["calls"] == 4
    assert again.ok is True
    assert again.detail.startswith(first.detail)
    assert "checked with Copernicus at" in again.detail

    record.check_traces(manifest(4, salt="x"), online=True)
    assert traces["calls"] == 8


def test_a_reused_answer_expires(traces, monkeypatch):
    record.check_traces(manifest(2), online=True)
    monkeypatch.setattr(record, "TRACE_REUSE_S", 0)
    record.check_traces(manifest(2), online=True)
    assert traces["calls"] == 4


def test_a_failure_is_never_reused(traces):
    traces["bad"] = {"P1"}
    first = record.check_traces(manifest(3), online=True)
    assert first.ok is False and first.detail.startswith("2 of 3 products found")
    assert "P1: the product hash changed" in first.detail
    record.check_traces(manifest(3), online=True)
    assert traces["calls"] == 6
