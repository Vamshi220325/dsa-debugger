"""Worker: claims jobs from Postgres and runs the agent on them.

Run one or many:  python -m dsa_debugger.api.worker

- Jobs are claimed with SELECT ... FOR UPDATE SKIP LOCKED, so several workers
  never take the same job.
- Each graph step is checkpointed in Postgres (thread_id = job id). If this
  process dies mid-job, the lease expires, another worker claims the job and
  the graph resumes from the last finished step.
- SIGTERM / Ctrl+C: finish the current job, then exit (graceful shutdown).
"""

from __future__ import annotations

import logging
import signal
import time
import traceback

from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection

from ..agent.graph import run_debug
from ..config import settings
from ..executor import get_executor
from ..llm import get_llm
from ..models import DebugRequest
from .cache import ArtifactCache, connect
from .db import MAX_ATTEMPTS, JobStore

log = logging.getLogger("worker")
_stop = False


def _request_stop(signum, frame):  # noqa: ARG001
    global _stop
    _stop = True
    log.info("stop requested: finishing the current job first")


def process(job: dict, store: JobStore, checkpointer, cache: ArtifactCache, llm_factory=get_llm, executor=None) -> None:
    job_id = str(job["id"])
    log.info("job %s attempt %s", job_id, job["attempts"])
    try:
        report = run_debug(
            DebugRequest.model_validate(job["request"]), llm_factory(), executor or get_executor(),
            thread_id=job_id, checkpointer=checkpointer, cache=cache,
            on_step=lambda step: store.add_progress(job_id, step),
        )
        store.finish(job_id, report.model_dump(mode="json"))
        log.info("job %s done: %s", job_id, report.verdict)
    except Exception:  # noqa: BLE001 - record and maybe retry
        err = traceback.format_exc()
        retry = job["attempts"] < MAX_ATTEMPTS
        store.fail(job_id, err, retry=retry)
        log.error("job %s failed (retry=%s): %s", job_id, retry, err.splitlines()[-1])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per Judge0 poll is too noisy
    signal.signal(signal.SIGTERM, _request_stop)
    signal.signal(signal.SIGINT, _request_stop)
    store = JobStore(settings.database_url, max_size=4)
    store.init_schema()
    cache = ArtifactCache(connect(settings.redis_url), settings.cache_ttl_s)
    with Connection.connect(settings.database_url, autocommit=True, prepare_threshold=0) as conn:
        checkpointer = PostgresSaver(conn)
        checkpointer.setup()
        log.info("worker ready (executor=%s, model=%s)", settings.executor, settings.llm_model)
        while not _stop:
            job = store.claim()
            if job is None:
                time.sleep(1.0)  # queue empty: poll again shortly
                continue
            process(job, store, checkpointer, cache)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
