"""PostgreSQL: job storage AND the job queue.

The queue is just the `jobs` table. A worker claims the oldest queued job with

    SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1

FOR UPDATE locks the row so no other worker can take it; SKIP LOCKED makes
other workers skip rows that are already locked instead of waiting, so many
workers can claim different jobs at the same time without blocking.

Crash safety: a claimed job gets `locked_until = now() + lease`. If the worker
dies, the lease expires and another worker reclaims the job. Because the
LangGraph checkpoint uses the job id as thread_id, the new worker resumes
from the last finished step instead of starting over.
"""

from __future__ import annotations

import json
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id           UUID PRIMARY KEY,
    status       TEXT NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    request      JSONB NOT NULL,
    report       JSONB,
    progress     TEXT[] NOT NULL DEFAULT '{}',
    client_id    TEXT NOT NULL,
    attempts     INT NOT NULL DEFAULT 0,
    error        TEXT,
    locked_until TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    started_at   TIMESTAMPTZ,
    finished_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS jobs_claim_idx ON jobs (status, created_at);
"""

MAX_ATTEMPTS = 3
LEASE = "10 minutes"


class JobStore:
    def __init__(self, url: str, min_size: int = 1, max_size: int = 10):
        self.pool = ConnectionPool(url, min_size=min_size, max_size=max_size,
                                   kwargs={"row_factory": dict_row, "autocommit": True}, open=True)

    def init_schema(self) -> None:
        with self.pool.connection() as conn:
            conn.execute(SCHEMA)

    def create(self, job_id: str, request: dict, client_id: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO jobs (id, status, request, client_id) VALUES (%s, 'queued', %s, %s)",
                (job_id, json.dumps(request), client_id),
            )

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self.pool.connection() as conn:
            return conn.execute(
                "SELECT id, status, report, progress, attempts, error, created_at, started_at, finished_at "
                "FROM jobs WHERE id = %s", (job_id,),
            ).fetchone()

    def claim(self) -> dict[str, Any] | None:
        """Atomically take one job: a fresh one, or one whose worker died."""
        with self.pool.connection() as conn:
            return conn.execute(
                f"""
                UPDATE jobs SET status = 'running', attempts = attempts + 1,
                       started_at = COALESCE(started_at, now()),
                       locked_until = now() + interval '{LEASE}'
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE status = 'queued'
                       OR (status = 'running' AND locked_until < now() AND attempts < {MAX_ATTEMPTS})
                    ORDER BY created_at
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                )
                RETURNING id, request, attempts
                """
            ).fetchone()

    def add_progress(self, job_id: str, step: str) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE jobs SET progress = array_append(progress, %s), "
                f"locked_until = now() + interval '{LEASE}' WHERE id = %s",  # heartbeat
                (step, job_id),
            )

    def finish(self, job_id: str, report: dict) -> None:
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'done', report = %s, finished_at = now(), locked_until = NULL WHERE id = %s",
                (json.dumps(report), job_id),
            )

    def fail(self, job_id: str, error: str, retry: bool) -> None:
        """retry=True puts the job back in the queue for another attempt."""
        with self.pool.connection() as conn:
            conn.execute(
                "UPDATE jobs SET status = %s, error = %s, locked_until = NULL, "
                "finished_at = CASE WHEN %s THEN NULL ELSE now() END WHERE id = %s",
                ("queued" if retry else "failed", error[-4000:], retry, job_id),
            )

    def queue_depth(self) -> int:
        with self.pool.connection() as conn:
            return conn.execute("SELECT count(*) AS n FROM jobs WHERE status = 'queued'").fetchone()["n"]
