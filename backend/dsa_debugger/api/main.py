"""HTTP API.

    POST /api/debug          submit a job -> 202 {job_id}
    GET  /api/jobs/{job_id}  status, progress steps, and the report when done
    GET  /api/health         database / redis status and queue depth

A debug run takes 20-90 s, far too long to hold an HTTP request open, so the
API only stores the job; a separate worker process runs it.

Run: uvicorn dsa_debugger.api.main:app --reload
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..config import settings
from ..models import DebugRequest
from .cache import RateLimiter, connect
from .db import JobStore

MAX_CODE_CHARS = 50_000
MAX_STATEMENT_CHARS = 20_000


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.jobs = JobStore(settings.database_url)
    app.state.jobs.init_schema()
    app.state.redis = connect(settings.redis_url)
    app.state.limiter = RateLimiter(app.state.redis, settings.rate_limit_per_hour)
    yield
    app.state.jobs.pool.close()


app = FastAPI(title="DSA Debugger", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])


class Submitted(BaseModel):
    job_id: str
    status: str


def client_id(request: Request) -> str:
    # A real deployment would use the logged-in user id here.
    return request.headers.get("x-client-id") or (request.client.host if request.client else "anonymous")


@app.post("/api/debug", status_code=202, response_model=Submitted)
def submit(body: DebugRequest, request: Request):
    if len(body.code) > MAX_CODE_CHARS or len(body.problem.statement) > MAX_STATEMENT_CHARS:
        raise HTTPException(413, "Code or statement too long")
    if not body.code.strip() or not body.problem.statement.strip():
        raise HTTPException(422, "Statement and code are required")
    cid = client_id(request)
    ok, count, retry_after = request.app.state.limiter.allow(cid)
    if not ok:
        return JSONResponse(
            status_code=429,
            content={"detail": f"Rate limit: {settings.rate_limit_per_hour} debug runs per hour. "
                               f"Try again in {int(retry_after) + 1} s."},
            headers={"Retry-After": str(int(retry_after) + 1)},
        )
    job_id = str(uuid.uuid4())
    request.app.state.jobs.create(job_id, body.model_dump(mode="json"), cid)
    return Submitted(job_id=job_id, status="queued")


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str, request: Request):
    try:
        uuid.UUID(job_id)
    except ValueError:
        raise HTTPException(404, "Job not found") from None
    job = request.app.state.jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


@app.get("/api/health")
def health(request: Request):
    out = {"database": "ok", "redis": "ok"}
    try:
        out["queued_jobs"] = request.app.state.jobs.queue_depth()
    except Exception as exc:  # noqa: BLE001
        out["database"] = f"error: {exc}"
    try:
        request.app.state.redis.ping()
    except Exception as exc:  # noqa: BLE001
        out["redis"] = f"error: {exc}"
    return out
