# DSA Debugger: The Complete Guide

*Everything in the project explained: what each part does, why it exists, how it is built, and where to find it in the code.*

---

## How to use this guide

Read it in order the first time. Each chapter has the same shape:

- **The idea** in plain words
- **The problem it solves**, usually with a failure example
- **How this project does it**, with the file and function names
- **Trade-offs and pitfalls**, the part interviewers dig into
- **Read more**, outside resources to go deeper

Then read the code file named in the chapter, change something, and run the tests. The interview questions are in a separate section at the end.

---

# Part 1: The big picture

## 1. What the project is

A competitive programmer's most frustrating moment is "Wrong Answer on test 7" with no idea why. Experienced programmers handle it with a **stress test**: write a slow brute force that is obviously correct, write a random test generator, run both programs on thousands of small random inputs, and look at the first input where they disagree.

DSA Debugger automates that whole routine with an LLM agent:

1. It reads the problem and writes a brute-force solution (the **oracle**).
2. It writes a random **test generator**.
3. It runs your code against the oracle on hundreds of tests and finds the **smallest failing input**.
4. If there is no wrong answer, it measures your code's speed to detect **time-limit problems**.
5. It investigates the failure with tools, explains the bug and writes a fix.
6. It **verifies the fix** by stress-testing it before showing it to you.

### The one design rule

> **The LLM proposes; execution decides.**

LLMs are good at writing code and explaining things, and they also make confident mistakes. So every fact in the final report is proven by running code:

| Claim | Who proposes it | What proves it |
|---|---|---|
| "This brute force is correct" | LLM writes it | It passes all samples, and a second independent brute force agrees with it on every test |
| "Your code fails on this input" | The stress test finds it | Your output differs from the oracle's when run in the sandbox |
| "Your code is too slow" | The complexity probe | Timing measurements at growing n |
| "This fix works" | LLM writes it | It passes the samples plus a fresh stress test (and the speed probe) |

This rule is also your answer to the most common interview question about this project: *"How is this different from pasting my code into ChatGPT?"* ChatGPT guesses. This system proves.

## 2. Architecture

```
React UI ──► FastAPI ──► Redis      (rate limiting, problem cache)
                │
                ▼
           PostgreSQL               (jobs table used as the queue, agent checkpoints)
                │
                ▼
          Worker × N ──► LangGraph agent ──► Judge0 sandbox (runs all code)
                                    └──────► LLM (Gemini)
```

| Part | Technology | Job |
|---|---|---|
| UI | React + Tailwind | Paste problem and code, watch progress, reveal hints one by one |
| API | FastAPI | Accept a job, return its id at once, report status |
| Queue + storage | PostgreSQL | Jobs table, claimed by workers with `SKIP LOCKED` |
| Cache + rate limit | Redis | Reuse oracles per problem; limit runs per user |
| Worker | Python process | Takes jobs and runs the agent |
| Agent | LangGraph | State machine with loops, retries and checkpoints |
| Sandbox | Judge0 (isolate) | Runs untrusted code with CPU, memory and process limits |
| LLM | Gemini (OpenAI-compatible API) | Writes oracle, generator, diagnosis |

**Why the API doesn't run the agent itself:** one debugging run takes 20–90 seconds. Holding an HTTP request open that long is fragile (timeouts, lost connections) and ties up server threads. So the API only stores the job and returns `202 Accepted` with a job id; a worker does the work; the UI polls `GET /api/jobs/{id}`. This is the standard **asynchronous job** pattern.

---

# Part 2: Agentic AI concepts

## 3. Workflow vs agent

- A **workflow** is a fixed sequence of steps decided by the programmer: step A, then B, then C.
- An **agent** lets the model decide the next action, usually in a loop: think → act (call a tool) → observe the result → think again.

This project deliberately mixes both:

- The outer pipeline (parse → oracle → generator → stress → diagnose → verify) is a **workflow with loops**, because the steps are known and must run reliably.
- The diagnosis is an **agent**: the model chooses which inputs to try, observes the results and decides when it understands the bug.

**Why not make everything an agent?** Free-form agents are harder to test, cost more, and can wander. Use the model's judgment only where judgment is needed. Saying this in an interview shows maturity.

**Read more:** Anthropic, "Building effective agents" (anthropic.com/engineering/building-effective-agents). It's the clearest article on workflows vs agents.

## 4. LangGraph basics

LangGraph models an agent as a **graph**:

- **State:** one typed dictionary passed between steps (`DebugState` in `agent/state.py`).
- **Nodes:** Python functions that read the state and return updates (`parse_problem`, `stress`, …).
- **Edges:** which node runs next. **Conditional edges** call a routing function that looks at the state (`after_oracle`, `after_stress`, …).
- **Reducers:** how an update is merged into the state. Normally a value is replaced. With `Annotated[list, operator.add]` new items are **appended** (used for `errors` and `timings`). `add_messages` appends chat messages (used for the ReAct transcript).

Example from `agent/graph.py`:

```python
def after_oracle(state):
    if state.get("oracle_codes"):          # validated brute force exists
        return "stress" if state.get("generator_code") else "build_generator"
    if state["oracle_attempts"] < cfg.max_oracle_attempts:
        return "build_oracle"              # loop: try again with feedback
    return "diagnose_agent" if state.get("sample_failure") else "report"
```

Every loop has a **hard limit** (`max_oracle_attempts`, `max_fix_attempts`, `max_diagnose_tool_calls`, plus LangGraph's `recursion_limit`). An agent without limits can loop forever and burn money.

**Read more:** LangGraph docs, "Graph API" and "Persistence" (docs.langchain.com/oss/python/langgraph).

## 5. Checkpoints and resume

After every node, LangGraph saves the whole state (a **checkpoint**) under a `thread_id`. If the process dies, calling the graph again with the same `thread_id` continues from the last saved step.

In this project:

- `thread_id` = the job id.
- The worker uses `PostgresSaver`, so checkpoints live in the same Postgres database.
- `run_debug()` checks `graph.get_state(config).next`. If an unfinished run exists, it resumes instead of starting over.
- Test: `test_resume_from_checkpoint_after_crash` stops a run before `build_generator`, resumes it, and asserts that `parse_problem` and `write_oracle` were **not** called again.

**Why it matters:** LLM calls cost money and time. Without checkpoints, a crash at step 8 means paying for steps 1–7 again.

**Pitfall:** everything in the state must be serializable. The code stores state as plain JSON (`model_dump(mode="json")`), not Python objects, so checkpoints stay readable and safe to load.

## 6. Structured output

Instead of asking the model for free text and parsing it with regular expressions, every LLM step returns a **Pydantic model** (`models.py`): `ProblemSpec`, `GeneratedProgram`, `Diagnosis`. LangChain's `with_structured_output()` sends the schema to the model (as a function/tool definition) and validates the answer.

```python
class Diagnosis(BaseModel):
    bug_category: BugCategory     # enum, so only known categories are allowed
    summary: str
    hint_1: str                   # must not reveal the fix
    hint_2: str
    fixed_code: str
    confidence: float = Field(ge=0, le=1)
```

`LangChainLLM.structured()` in `llm.py` retries up to 3 times when the model returns invalid JSON.

**Why:** typed fields can be used directly in code (routing, UI). A missing field fails loudly instead of silently breaking later.

## 7. Tool calling and ReAct

**ReAct** = **Re**ason + **Act**. The model alternates between thinking and calling tools, and sees each tool's result before deciding the next step.

Tools in this project (`make_tools()` in `agent/graph.py`):

| Tool | What it does |
|---|---|
| `run_both(input)` | Runs the student's code and the trusted brute force on any input, says MATCH or MISMATCH |
| `time_student(n)` | Generates a test of size n and times the student's code |

The loop is two graph nodes:

```
diagnose_agent ──(model asked for tools)──► diagnose_tools ──► diagnose_agent
       └──(no tool call, or budget used)──► write_diagnosis
```

A typical session for the knapsack bug: the model sees the failing input `1 4 / 2 3` (one item of weight 2, capacity 4, expected 3, got 6). It hypothesizes "the item is counted twice" and calls `run_both("1 3\n2 3\n")` (capacity 3, so the item can't fit twice). The result is MATCH, which confirms the hypothesis.

**Guardrails on tools:** input length is capped (5,000 characters), every run goes through the sandbox, tool errors are returned to the model as text instead of crashing the graph, and there's a per-round call budget.

## 8. The scripted LLM, for testing agents without a model

`ScriptedLLM` in `llm.py` returns pre-written answers for each step (by tag: `parse_problem`, `write_oracle`, `diagnose_step`, …). The tests use it to check the **graph logic**: that a wrong oracle is rejected and retried, that a bad fix is caught and sent back, that compile errors stop early, and that resume works.

This separates two questions:

1. Does my system behave correctly given the model's answers? (unit tests with the scripted LLM)
2. How good are the real model's answers? (the evaluation, Chapter 15)

---

# Part 3: Running untrusted code safely

## 9. Why a sandbox

The user's code, and the LLM's code, are untrusted. Code can loop forever, allocate 50 GB, fork-bomb, delete files or open network connections. Running it directly on your server is dangerous.

**Judge0** is an open-source online-judge backend. It runs each program inside **isolate**, the sandbox used at programming olympiads, which uses Linux namespaces and cgroups to limit:

- CPU time and wall-clock time
- memory
- number of processes and threads
- file sizes
- network (disabled)

This project self-hosts Judge0 with Docker (`judge0/docker-compose.yml`). Judge0 needs `privileged: true` to create sandboxes, and version 1.13 needs **cgroup v1** on the host (see the README for cgroup v2 hosts).

## 10. The executor interface

```python
class Executor(ABC):
    def run_many(self, language, code, inputs, time_limit_s, memory_mb, max_output_bytes) -> list[RunResult]
```

- `Judge0Executor` (`executor/judge0.py`) is for production.
- `LocalExecutor` (`executor/local.py`) is for development and tests. It uses `subprocess` with `setrlimit` (CPU, memory, file size) and its own process group, so a timeout kills child processes too. **It is not a security sandbox.**

The agent only knows the interface, so the sandbox can be swapped without touching agent code. This is the **dependency inversion** principle.

`RunResult.status` is one of `OK`, `COMPILE_ERROR`, `RUNTIME_ERROR`, `TIME_LIMIT`, `MEMORY_LIMIT`, `INTERNAL_ERROR`.

## 11. Bundling: the main performance trick

**Problem:** Judge0 normally does one compile and one run per submission. A stress test runs the same program on 300 inputs, so 300 compiles of about 1 second each, for every program involved.

**Solution:** Judge0's "Multi-file program" language accepts a zip with a `compile` script and a `run` script. The bundle contains:

```
main.cpp            the program
compile             g++ -O2 -std=c++17 -o prog main.cpp   (runs once)
run                 loops over in/0.txt … in/N.txt with a per-test timeout
in/0.txt … in/N.txt the tests
```

The run script prints each result in a small framed format (`@@T index exit_code ms`, then base64 stdout and stderr), which `_parse()` reads back.

**Safety valve:** the script checks elapsed time before each test and stops before Judge0's wall-clock limit. Tests it didn't reach come back as "missing" and `_run_chunk()` resubmits them.

**Result:** generator and oracle batches went from 10.4 s to 2.1 s, and a full debugging run on Judge0 from about 90 s to about 32 s. Chunks are spread over 4 parallel submissions.

**A bug this project hit (good interview story):** stdout was capped at 64 KB to protect memory. But a *generator's* output **is** the test, so large tests were silently cut off, and the complexity probe was timing programs on truncated input. The fix is a separate, much larger limit for generators (`GENERATOR_OUTPUT_BYTES`), plus a regression test, `test_large_generated_inputs_are_not_truncated`.

---

# Part 4: Finding bugs without an LLM

## 12. The oracle (brute force) and how to trust it

The LLM is told to write the **most direct, obviously correct** method: try every subset, every permutation, simulate literally. It only runs on tiny inputs (n ≤ 10), so speed doesn't matter.

Trust comes from three checks:

1. **Samples:** it must reproduce every sample output (`_validate_oracle`). If not, the model gets the exact mismatch as feedback and tries again (`oracle_feedback`).
2. **N-version programming:** a *second* brute force is written with an instruction to use a *different method*. During the stress test, the two must agree on every input. If they disagree, neither is trusted and both are rebuilt with the disagreeing input as feedback.
3. **Crash check:** if the oracle crashes on more than 20% of the generated tests, the generator is probably producing invalid input, so the generator is rebuilt.

**Pitfall:** two oracles written by the same model can share the same misunderstanding of the problem, so agreement raises confidence but is not a proof. Samples are the only ground truth the system has.

## 13. The generator contract

```
stdin:  "<seed> <size> <exact>"
stdout: one valid test input
rules:  random.Random(seed) for all randomness (deterministic)
        1 <= n <= size;  n == size when exact == 1
```

Why each rule exists:

- **Deterministic seeds:** any failing test can be reproduced, and the generator can be checked (`check_generator` runs the same seeds twice and compares).
- **size:** the stress test controls input size, which is what makes shrinking possible.
- **exact:** the complexity probe needs inputs of an exact size.
- **Mostly small values, sometimes extreme values:** small values (1..10) make duplicates and equal elements common, which is where many bugs hide. Extreme values (10⁹) catch integer overflow. The prompt asks for both.

## 14. Stress testing and shrinking

`stress_test()` in `stress.py`:

1. Plans tests at sizes `[1, 2, 3, 4, 5, 6, 8, 10]`, with **more tests for bigger sizes** (size 1 has very few distinct inputs).
2. Runs the generator once for the whole plan.
3. Runs the user's code and the oracles **in parallel** on all inputs.
4. Compares outputs with `outputs_match()` (`compare.py`): token by token, ignoring whitespace, with optional float tolerance (1e-6 absolute or relative) and case-insensitive YES/NO, like a real judge's checker.
5. Among the failures, keeps the one with the **smallest size**, then the shortest text.

**Shrinking** (`shrink()`): if the smallest failure has size s > 1, it tries 60 fresh seeds at every size from 1 to s−1 in one batch and keeps the smallest failure found.

This is **shrinking by regeneration**. Property-based testing tools (Hypothesis, QuickCheck) shrink failing inputs to minimal ones. Instead of editing the input text, which would require knowing the format, we ask the generator for smaller inputs, which works for any problem.

**Why small counterexamples matter:** "n=1, W=4, item (2, 3): expected 3, got 6" is understood in seconds. A 50-line input isn't.

## 15. The complexity probe

`probe()` in `complexity.py` estimates Big-O by measurement.

If time(n) ≈ c · nᵏ, then log(time) = log(c) + k · log(n). That's a straight line on a log-log plot, and its **slope is k**. The probe:

1. Measures start-up time on a tiny input (process launch, Python boot) and **subtracts it**. Without this, O(n²) code measured as k ≈ 1.57, because the constant cost flattens the curve. With it, k ≈ 1.8–2.0.
2. Times the code at n = max_n/16, /8, /4, /2, max_n, stopping at the first timeout.
3. Fits k with least squares on the measured points. A timeout is only a *lower bound* on the time, so it isn't used in the fit. (Another bug found by the tests: including it pulled the slope down.)
4. Projects the time at max_n and flags `too_slow` if it exceeds the limit.

| k | Label |
|---|---|
| < 0.5 | ≈ O(1) / O(log n) |
| < 1.35 | ≈ O(n) or O(n log n) (n log n looks like k ≈ 1.1 at these sizes) |
| < 1.75 | ≈ O(n√n) |
| < 2.5 | ≈ O(n²) |
| < 3.5 | ≈ O(n³) |

**Limits:** random inputs may not trigger the worst case (sorted input for naive quicksort, anti-hash tests for `unordered_map`), and timing has noise. The report shows the raw measurements so the user can judge.

## 16. Diagnosis and the verification loop

When a failing test (or a too-slow result) exists, the ReAct agent investigates (Chapter 7), then `write_diagnosis` turns the transcript into a `Diagnosis`. `verify_fix` then checks the fixed code:

1. Compiles and passes every sample.
2. Passes a **fresh** stress test (different seeds, `seed_base=55_555`), so the fix can't just special-case the counterexample.
3. For TLE cases, passes the complexity probe.

If any check fails, the exact failure is added to the conversation as a new message ("VERIFICATION FAILED. Your fixed code still fails. INPUT: …") and the agent investigates again, up to `max_fix_attempts`. If it still fails, the report says *"the suggested fix did NOT pass verification; treat it as a hint"*. **The system never presents an unverified fix as correct.**

**Hints:** hint 1 nudges without revealing the fix, hint 2 points at the exact construct, and only then is the fix shown. The UI reveals them one at a time, so the tool teaches rather than just handing over the answer.

---

# Part 5: The service

## 17. FastAPI endpoints

`api/main.py`:

| Endpoint | Behavior |
|---|---|
| `POST /api/debug` | Validates the request (Pydantic, size limits), checks the rate limit, inserts a job, returns `202 {job_id}` |
| `GET /api/jobs/{id}` | Status (`queued`, `running`, `done`, `failed`), progress steps, report |
| `GET /api/health` | Database and Redis status, queue depth |

A request over the rate limit gets **HTTP 429** with a `Retry-After` header, the standard way to tell clients when to come back.

## 18. PostgreSQL as a job queue

The queue is simply the `jobs` table (`api/db.py`). A worker claims a job with one atomic statement:

```sql
UPDATE jobs SET status = 'running', attempts = attempts + 1,
       locked_until = now() + interval '10 minutes'
WHERE id = (
    SELECT id FROM jobs
    WHERE status = 'queued'
       OR (status = 'running' AND locked_until < now() AND attempts < 3)
    ORDER BY created_at
    FOR UPDATE SKIP LOCKED
    LIMIT 1
)
RETURNING id, request, attempts;
```

- **`FOR UPDATE`** locks the chosen row until the transaction ends.
- **`SKIP LOCKED`** makes other workers *skip* locked rows instead of waiting. So N workers each grab a different job at the same time with no blocking and no double processing. (Test: 30 jobs, 6 concurrent workers, every job claimed exactly once.)
- **Lease (`locked_until`):** if a worker dies, its lease expires and another worker reclaims the job. Each progress update extends the lease (a heartbeat).
- **Attempts:** after 3 attempts the job is marked failed, so one poison job can't loop forever.
- **Resume:** because checkpoints use the job id, a reclaimed job continues from its last step.

**Why not Redis or Kafka for the queue?** The database is already needed, Postgres gives transactions and durability, and at this load (tens of jobs a minute) it's more than enough. At much higher volume a dedicated broker is the right move. Saying when you'd switch is a good interview answer.

**At-least-once delivery:** a job can run twice if a worker dies after doing the work but before marking it done. That's acceptable here because a debugging run has no side effects (it's **idempotent**).

## 19. Redis: problem cache

The spec, brute forces and generator depend only on the **problem**, not on the user's code. Thousands of people get WA on the same problem, so caching them helps.

- **Key:** `artifacts:v1:` + SHA-256 of (statement + samples). The same problem from different users hits the same entry.
- **Value:** JSON with spec, oracle code, generator code.
- **TTL:** 7 days (`CACHE_TTL_S`), so entries expire on their own.
- **Invalidation:** bump `v1` to `v2` when prompts change, and all old entries are ignored. This is **versioned keys**, the simplest invalidation strategy.
- **Only validated artifacts are cached**, and only from runs that didn't fail.
- **Fail-open:** if Redis is down, `get` returns a miss and `set` is skipped. The cache only makes things faster; it must never break the service.

Effect (test `test_cache_skips_llm_work_for_a_repeated_problem`): the second submission for the same problem skips `parse_problem`, `write_oracle` and `write_generator`, the slowest and most expensive steps.

This is the **cache-aside** pattern: the application checks the cache, and on a miss computes the value and stores it.

## 20. Redis: rate limiting

Each run costs LLM money, so each client is limited (default 20 runs per hour).

| Algorithm | How it works | Weakness |
|---|---|---|
| Fixed window | Counter per hour, reset at :00 | Burst of 2× the limit across the boundary (20 at 10:59 + 20 at 11:00) |
| **Sliding window log** (used here) | Sorted set of request timestamps; count those in the last hour | Stores one entry per request (fine at this scale) |
| Sliding window counter | Weighted mix of the current and previous windows | Approximate |
| Token bucket | Tokens refill at a steady rate; each request takes one | Allows controlled bursts; needs two values per user |

The check runs as a **Lua script inside Redis** (`_SLIDING_WINDOW` in `api/cache.py`):

```
ZREMRANGEBYSCORE key 0 (now - window)   -- drop old timestamps
ZCARD key                                -- count the rest
if count >= limit: deny (and compute when the oldest entry expires)
ZADD key now member                      -- record this request
PEXPIRE key window                       -- clean up idle users
```

**Why Lua:** Redis runs a script atomically. Without it, two concurrent requests could both read "19 of 20" and both get through. Test: 25 concurrent requests with limit 5 → exactly 5 allowed.

**Fail-open vs fail-closed:** if Redis is down, the limiter allows requests (and logs it). For a paid API you might choose fail-closed. It's a business decision, and a good one to discuss.

## 21. The worker

`api/worker.py` loops: claim a job, run the agent, store the report. Details:

- **Graceful shutdown:** SIGTERM sets a flag; the worker finishes the current job, then exits. (Docker sends SIGTERM on `docker compose down`.)
- **Retries:** an exception puts the job back in the queue if attempts remain, otherwise marks it failed with the traceback.
- **Progress:** each finished graph node is appended to `jobs.progress`, which the UI shows live.
- **Scaling:** `deploy: replicas: 2` in `docker-compose.yml` runs two workers; `SKIP LOCKED` keeps them from colliding.

## 22. Docker Compose

`docker compose up --build` starts 10 containers: Postgres, Redis, the API, 2 workers, the nginx web server, and Judge0's server, workers, database and Redis. The root compose file `include`s `judge0/docker-compose.yml`, so all services share one network and the API reaches Judge0 at `http://judge0-server:2358`. nginx serves the built React app and proxies `/api/` to the API container.

---

# Part 6: Measuring quality

## 23. The evaluation

**Why evaluate:** without numbers you can't tell whether a prompt change helped, and you can't claim anything on your resume.

**The dataset** (`eval/cases/*.json`, 21 cases):

- 14 wrong-answer bugs across 10 types: DP loop order, all-negative edge case, int overflow, binary search off-by-one, self-pair counting, `upper_bound` vs `lower_bound`, missing reset between test cases, greedy coin change, interval scheduling sorted by start, prefix-sum off-by-one, negative modulo, blocked start cell, palindromes with odd centers only, BFS on a weighted graph.
- 2 too-slow solutions (O(n²) pair count, O(n·q) range sums).
- 5 correct solutions, to measure **false alarms**.

Every buggy submission **passes the samples**, like a real WA submission. Each case has a **ground-truth reference and generator the agent never sees**. `validate_cases.py` checks the dataset itself first: the reference passes the samples, every bug really fails, every correct solution never fails, slow ones are really slow. It caught three mistakes in the dataset when it was first written.

**Metrics** (`eval/run_eval.py`):

| Metric | How it's measured |
|---|---|
| Real failing test found | The claimed input is re-run against the ground-truth reference; it must really fail |
| Too-slow detected | Verdict on the slow cases |
| False alarm rate | Bug claimed on a correct solution (lower is better) |
| Fix correct | Fixed code passes samples + 500 ground-truth tests (+ speed check) |
| Category correct | Matches the labeled bug type |
| Cost | Seconds and LLM calls per case |

**The baseline:** one LLM call with the same problem and code, asking for a failing input, expected output and fix. Its claims are checked by exactly the same ground-truth code. The baseline-vs-agent comparison is the headline number for your resume.

**The smoke test** (`--llm reference`) feeds the agent the case's own reference and generator. It only checks that the harness works, and it shows the pipeline's ceiling: with a perfect oracle and generator, stress testing caught 14/14 bugs and 2/2 slow cases with 0 false alarms. **That is not a model result; don't quote it as one.**

**Adding your own cases:** take your real wrong submissions from Codeforces or LeetCode, write a reference and generator, and run the validator. "Evaluated on my own real bugs" is a strong line in interviews.

---

# Part 7: Running, testing, extending

## 24. Setup on your laptop

1. Install Docker Desktop (and Git).
2. Get a Gemini key: aistudio.google.com → *Get API key*.
3. Clone the repo into `Desktop/DSA Debugger`.
4. `cp backend/.env.example backend/.env`, then set `LLM_API_KEY=...`.
5. `docker compose up --build`, then open http://localhost:8080.
6. Run the evaluation: `cd backend && pip install -r requirements.txt`, then `python ../eval/run_eval.py`. Paste the table into the README.

**Judge0 on cgroup v2 (Ubuntu 22.04+, recent Docker Desktop):** if Judge0 submissions fail with an internal error, the host is using cgroup v2. Options: switch the host to cgroup v1 (`systemd.unified_cgroup_hierarchy=0`), or set `EXECUTOR=local` for development.

## 25. Tests

`cd backend && pytest -q` runs 22 tests:

- `test_core.py`: executor statuses, output comparison, generator checks, stress finds and shrinks the knapsack bug, the fixed code passes, oracle disagreement is detected, the slope fit, the complexity probe flags O(n²), large inputs are not truncated.
- `test_agent.py`: full graph with the scripted LLM: wrong answer found, diagnosed and fix verified; wrong oracle rejected and retried; bad fix caught and sent back; correct code reports no bug; compile error stops early; too-slow path; a failing sample is reported even without a brute force; resume after a crash.
- `test_service.py`: SKIP LOCKED with concurrent workers, lease expiry, the rate limiter under concurrency, the cache skipping LLM work, and the API → worker → report flow. Skipped if Postgres and Redis aren't running.

## 26. Ideas to extend it (and talk about)

- **Custom checkers** for problems with several valid answers (the LLM writes a checker; validate it on the samples).
- **Adversarial generators** for worst cases (sorted arrays, anti-hash tests).
- **More languages** (Java, Go): one more entry in the executor maps.
- **Streaming progress** with Server-Sent Events instead of polling.
- **Browser extension** that reads the problem from Codeforces/LeetCode.
- **Prompt regression in CI:** run the evaluation on every prompt change and block merges if the score drops.

## 27. Code map

| File | What to read it for |
|---|---|
| `agent/graph.py` | Every node and routing function; the heart of the project |
| `agent/state.py` | State fields and reducers |
| `stress.py` | Generator contract, parallel comparison, N-version oracles, shrinking |
| `complexity.py` | Log-log fit, start-up subtraction |
| `executor/judge0.py` | Bundling, early stop and resubmission |
| `executor/local.py` | `setrlimit`, process groups, compile cache |
| `llm.py`, `prompts.py` | LLM interface, scripted LLM, all prompts |
| `api/db.py` | SKIP LOCKED queue with leases |
| `api/cache.py` | Cache-aside, Lua sliding-window limiter |
| `api/worker.py` | Worker loop, graceful shutdown, retries |
| `eval/run_eval.py` | Ground-truth scoring and the baseline |

## 28. Further reading

- Anthropic, *Building effective agents*: anthropic.com/engineering/building-effective-agents
- ReAct paper: Yao et al., 2022, *ReAct: Synergizing Reasoning and Acting in Language Models* (arxiv.org/abs/2210.03629)
- LangGraph docs (graph API, persistence, human-in-the-loop): docs.langchain.com/oss/python/langgraph
- Judge0 docs and isolate: github.com/judge0/judge0, github.com/ioi/isolate
- Stress testing in competitive programming: search "Codeforces stress testing tutorial"
- Property-based testing and shrinking: hypothesis.readthedocs.io
- PostgreSQL `SKIP LOCKED` queues: postgresql.org/docs/current/sql-select.html (the locking clause)
- Redis rate limiting patterns: redis.io (search "rate limiting"), and the Lua scripting docs
- *Designing Data-Intensive Applications* (Kleppmann), chapters on transactions and stream processing
- Pydantic docs: docs.pydantic.dev
