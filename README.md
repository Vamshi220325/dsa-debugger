# DSA Debugger

An AI agent that debugs competitive-programming solutions. Give it a problem
and your failing code (Wrong Answer or Time Limit Exceeded). It **finds the
smallest input where your code fails, proves it by running code in a sandbox,
explains the bug with tiered hints, and verifies its own fix** before showing it.

> The LLM proposes, execution decides. Every claim in the report (this input
> fails, this fix works, this code is O(n²)) is backed by a program run in
> Judge0, never by model confidence alone.

## What it does

| You give | You get |
|---|---|
| Problem statement + samples | Verdict: wrong answer / too slow / runtime error / no bug found |
| Your code (C++17 or Python) | The **smallest failing input**, expected vs your output |
| Time limit | Bug category (off-by-one, overflow, DP order, wrong greedy, …) |
| | Hint 1 (nudge), Hint 2 (exact line), then the **verified** fixed code |
| | For TLE: measured complexity (e.g. "≈ O(n²), 55 s projected at n = 10⁵") |

## How it works

```
parse_problem ─► run_samples ─► build_oracle ⟲ ─► build_generator ⟲ ─► stress (+ shrink)
   (LLM)          (exec)         (LLM + exec)       (LLM + exec)          (exec only)
                                                                              │
                     ┌──────────── bug found ◄───────────────────────────────┤
                     ▼                                                        ▼ no bug
     diagnose_agent ⇄ diagnose_tools (ReAct)                      complexity probe (exec only)
                     │                                               too slow │   fine
                     ▼                                                        │    └► NO_BUG_FOUND
              write_diagnosis ─► verify_fix ── fails ──► back to diagnose ◄───┘
                                     │ passes
                                     ▼
                                  report
```

1. **Brute-force oracle.** The LLM writes a slow, obviously correct solution. It must pass every sample before it is trusted, and a **second, independent** brute force must agree with it on every test (N-version programming). If they disagree, both are rebuilt.
2. **Test generator.** The LLM writes a seeded random generator that follows a strict contract (`seed size exact`). It is checked for determinism and validity.
3. **Stress test (no LLM).** Hundreds of tests at sizes 1–10, user code and oracles run in parallel, smallest failure kept.
4. **Shrinking (no LLM).** Fresh seeds at every smaller size, so the reported input is as small as possible ("shrink by regeneration", the idea behind property-based testing tools such as Hypothesis).
5. **Complexity probe (no LLM).** Times the code at growing n, subtracts start-up time, fits a log-log slope to estimate the exponent k in time ≈ n^k.
6. **ReAct diagnosis.** The LLM gets tools (`run_both(input)`, `time_student(n)`) and tests its own hypotheses before writing a structured diagnosis.
7. **Verification.** The fix must pass the samples, a fresh stress test, and (for TLE) the complexity probe. Otherwise the failure goes back to the agent (bounded retries).

## Architecture

```
React UI ──► FastAPI ──► Redis  (rate limit: sliding window in Lua · problem cache)
                │
                ▼
           PostgreSQL  (jobs table = queue: FOR UPDATE SKIP LOCKED + leases; LangGraph checkpoints)
                │
                ▼
         Worker × N ──► LangGraph agent ──► Judge0 (isolate sandbox, bundled submissions)
                                   └──────► LLM (Gemini via OpenAI-compatible API)
```

- **Job queue in Postgres.** Workers claim jobs with `SELECT … FOR UPDATE SKIP LOCKED`, so no job is taken twice. A lease (`locked_until`) lets another worker reclaim the job of a crashed worker.
- **Crash recovery.** Every graph step is checkpointed in Postgres with `thread_id = job id`, so a reclaimed job resumes from its last finished step.
- **Redis cache.** The validated spec, brute forces and generator depend only on the problem, so they are cached by a hash of the statement and samples. A repeat problem skips the 4 slowest LLM calls.
- **Rate limiting.** A sliding-window log in a Lua script, atomic under concurrency. Fails open if Redis is down.
- **Judge0 bundling.** One sandbox submission compiles the program once and runs up to 200 tests, instead of one compile per test. The script stops before Judge0's wall limit, and unfinished tests are resubmitted.

## Run it

Requirements: Docker Desktop, plus an LLM API key (Gemini has a free tier: aistudio.google.com → *Get API key*).

```bash
git clone https://github.com/Vamshi220325/dsa-debugger.git "DSA Debugger" && cd "DSA Debugger"
cp backend/.env.example backend/.env      # then put your key in LLM_API_KEY
docker compose up --build
```

Open http://localhost:8080, click **Load example**, then **Debug my code**.

On Linux hosts with cgroup v2, Judge0 1.13 needs cgroup v1: add
`systemd.unified_cgroup_hierarchy=0` to the kernel command line, or run
everything with `EXECUTOR=local` for development (no sandbox).

**Windows / macOS (Docker Desktop):** Docker Desktop uses cgroup v2, so Judge0
runs return `INTERNAL_ERROR`. Start the stack with the local executor instead
(PowerShell: `$env:EXECUTOR="local"; docker compose up`). Code then runs in the
worker container with resource limits, but not in a sandbox.

### Without Docker (development)

```bash
cd backend
python3.12 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
(cd ../judge0 && docker compose up -d)       # or EXECUTOR=local in .env
python -m dsa_debugger.cli ../eval/cases/knapsack_item_reused.json --hints 3
```

Service mode: `uvicorn dsa_debugger.api.main:app --reload`, `python -m dsa_debugger.api.worker`,
and `cd frontend && npm install && npm run dev` (http://localhost:5173).

## Tests

```bash
cd backend && pytest -q
```

22 tests. The agent tests use a **scripted LLM** (fixed answers per step), so
routing, retries, fix verification and checkpoint resume are tested without a
network or a key. Service tests run against real PostgreSQL and Redis and are
skipped if those are not running.

## Evaluation

`eval/cases/` holds 21 cases (14 wrong-answer bugs across 10 bug types, 2
too-slow, 5 correct solutions to measure false alarms). Each case has its own
**ground-truth reference solution and generator** that the agent never sees.

```bash
python eval/validate_cases.py          # check the dataset itself
python eval/run_eval.py                # agent vs LLM-only baseline (needs the API key)
python eval/run_eval.py --llm reference  # offline smoke test of the harness
```

Metrics: real failing test found (re-checked against the reference), too-slow
detected, false-alarm rate, fix passes 500 ground-truth tests, bug category
accuracy, plus time and LLM calls per case. Results go to `eval/results/`
(optionally MLflow with `--mlflow`).

**Results:** _run `python eval/run_eval.py` with your key and paste the summary table here._

To add your own real wrong submissions, copy a case JSON, paste your code,
and write a reference solution and generator; `validate_cases.py` checks them.

## Project layout

```
backend/dsa_debugger/
  agent/graph.py      LangGraph state machine (all nodes and routing)
  agent/state.py      typed state + reducers
  stress.py           stress test, oracle agreement, shrinking   (no LLM)
  complexity.py       empirical Big-O probe                      (no LLM)
  compare.py          judge-style output comparison
  executor/           Judge0 (bundled) and local executors
  llm.py, prompts.py  LLM interface (+ scripted test LLM), all prompts
  api/                FastAPI app, Postgres queue, Redis cache + limiter, worker
  cli.py              command-line runner
eval/                 dataset, validator, evaluation runner
frontend/             React + Tailwind UI
judge0/               self-hosted Judge0 config
docs/                 guide (PDF) and interview questions
```

## Limitations

- Problems with several valid answers need a custom checker, which is not supported yet.
- Random tests may miss worst-case inputs (e.g. anti-hash tests), so a "no bug found" is evidence, not proof.
- The brute force needs the problem to be solvable by brute force on n ≤ 10.
- The local executor is not a security sandbox; use Judge0 for untrusted code.
