"""Service tests against real PostgreSQL and Redis (skipped if they are not running).

    TEST_DATABASE_URL=postgresql://dsa:dsa@localhost:5432/dsa_debugger
    TEST_REDIS_URL=redis://localhost:6379/15
"""

import os
import threading
import uuid

import pytest

from dsa_debugger.executor.local import LocalExecutor

from . import fixtures as fx
from .test_agent import knapsack_llm, knapsack_request

DB_URL = os.getenv("TEST_DATABASE_URL", "postgresql://dsa:dsa@localhost:5432/dsa_debugger")
REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")


def _available() -> bool:
    try:
        import psycopg
        import redis

        psycopg.connect(DB_URL, connect_timeout=2).close()
        redis.Redis.from_url(REDIS_URL, socket_timeout=1).ping()
        return True
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _available(), reason="PostgreSQL / Redis not running")


@pytest.fixture()
def store():
    from dsa_debugger.api.db import JobStore

    s = JobStore(DB_URL)
    s.init_schema()
    with s.pool.connection() as c:
        c.execute("TRUNCATE jobs")
    yield s
    s.pool.close()


@pytest.fixture()
def rds():
    from dsa_debugger.api.cache import connect

    r = connect(REDIS_URL)
    r.flushdb()
    yield r
    r.flushdb()


def test_skip_locked_never_gives_a_job_to_two_workers(store):
    ids = [str(uuid.uuid4()) for _ in range(30)]
    for i in ids:
        store.create(i, {"x": 1}, "c")
    claimed, lock = [], threading.Lock()

    def worker():
        while (job := store.claim()) is not None:
            with lock:
                claimed.append(str(job["id"]))

    threads = [threading.Thread(target=worker) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(claimed) == sorted(ids)  # every job exactly once


def test_expired_lease_is_reclaimed(store):
    jid = str(uuid.uuid4())
    store.create(jid, {"x": 1}, "c")
    assert str(store.claim()["id"]) == jid
    assert store.claim() is None  # leased: nobody else can take it
    with store.pool.connection() as c:  # the worker "died": its lease runs out
        c.execute("UPDATE jobs SET locked_until = now() - interval '1 second' WHERE id = %s", (jid,))
    again = store.claim()
    assert str(again["id"]) == jid and again["attempts"] == 2


def test_rate_limiter_is_exact_under_concurrency(rds):
    from dsa_debugger.api.cache import RateLimiter

    rl = RateLimiter(rds, limit=5, window_s=60)
    results, lock = [], threading.Lock()

    def hit():
        ok, _, _ = rl.allow("user-1")
        with lock:
            results.append(ok)

    threads = [threading.Thread(target=hit) for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results.count(True) == 5  # the Lua script makes check-and-add atomic
    ok, _, retry_after = rl.allow("user-1")
    assert not ok and 0 < retry_after <= 60
    assert rl.allow("user-2")[0]  # limits are per client


def test_cache_skips_llm_work_for_a_repeated_problem(rds):
    from dsa_debugger.agent.graph import run_debug
    from dsa_debugger.api.cache import ArtifactCache

    cache, ex = ArtifactCache(rds, 600), LocalExecutor()
    first = knapsack_llm()
    r1 = run_debug(knapsack_request(), first, ex, cache=cache)
    second = knapsack_llm()
    r2 = run_debug(knapsack_request(fx.KNAPSACK_BUGGY_CPP.replace("long long v", "long long  v")), second, ex, cache=cache)
    assert r1.verdict == r2.verdict == "WRONG_ANSWER"
    assert not r1.cache_hit and r2.cache_hit
    for tag in ("parse_problem", "write_oracle", "write_generator"):
        assert tag in first.log and tag not in second.log
    assert second.calls < first.calls


def test_api_submit_poll_and_worker(store, rds, monkeypatch):
    from fastapi.testclient import TestClient

    monkeypatch.setenv("DATABASE_URL", DB_URL)
    from dsa_debugger.api import main as api
    from dsa_debugger.api.cache import ArtifactCache, RateLimiter
    from dsa_debugger.api.db import JobStore
    from dsa_debugger.api.worker import process

    with TestClient(api.app) as client:
        api.app.state.jobs = store
        api.app.state.redis = rds
        api.app.state.limiter = RateLimiter(rds, limit=2)
        body = knapsack_request().model_dump(mode="json")
        resp = client.post("/api/debug", json=body, headers={"x-client-id": "t"})
        assert resp.status_code == 202
        job_id = resp.json()["job_id"]
        assert client.get(f"/api/jobs/{job_id}").json()["status"] == "queued"
        assert client.post("/api/debug", json=body, headers={"x-client-id": "t"}).status_code == 202
        limited = client.post("/api/debug", json=body, headers={"x-client-id": "t"})
        assert limited.status_code == 429 and "Retry-After" in limited.headers

        # One worker iteration, with the scripted LLM.
        from langgraph.checkpoint.memory import InMemorySaver

        job = store.claim()
        process(job, store, InMemorySaver(), ArtifactCache(rds, 60), llm_factory=knapsack_llm, executor=LocalExecutor())
        done = client.get(f"/api/jobs/{job['id']}").json()
        assert done["status"] == "done"
        assert done["report"]["verdict"] == "WRONG_ANSWER"
        assert "stress" in done["progress"]
        assert client.get("/api/jobs/not-a-uuid").status_code == 404
        assert client.get("/api/health").json()["redis"] == "ok"
    assert isinstance(store, JobStore)
