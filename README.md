# DSA Debugger

**Your solution passes the samples but fails on the judge? This tool finds out why.**

Paste a problem and your code. DSA Debugger finds the **smallest input where your code gives the wrong answer**, shows you what it printed vs what it should print, and explains the bug step by step: Hint 1 → Hint 2 → Why it fails → Fixed code.

Every result is **proven by running code**, not guessed by AI.

---

## What it does

1. **Writes a brute-force solution.** The AI writes a slow but simple solution. It must pass your samples before it is trusted, and a second, separate brute force must agree with it.
2. **Generates random tests.** The AI writes a test generator that follows the problem's constraints.
3. **Stress tests your code.** Your code and the brute force run on 300 random small tests. When the answers differ, a bug is found.
4. **Shrinks the failing input.** It searches for the smallest input that still fails, so the bug is easy to see.
5. **Checks speed.** If your answers are all correct, it times your code on bigger inputs and estimates the complexity (for example O(n²)).
6. **Explains the bug.** The AI investigates by running its own experiments, then gives hints and a fix.
7. **Verifies the fix.** The fix is stress-tested again before you see it.

> **Rule of the project:** the AI proposes, execution decides.

---

## Tech stack

| Part | Technology |
|---|---|
| Frontend | React, Tailwind CSS, CodeMirror editor |
| Backend | Python, FastAPI |
| AI agent | LangGraph, Gemini |
| Job queue | PostgreSQL (`FOR UPDATE SKIP LOCKED`) |
| Cache and rate limit | Redis |
| Code sandbox | Judge0 |
| Setup | Docker Compose |

---

## Run it locally

**You need:** Docker Desktop and a free Gemini API key from [aistudio.google.com](https://aistudio.google.com) → *Get API key*.

**1. Clone the project**
```bash
git clone https://github.com/Vamshi220325/dsa-debugger.git
cd dsa-debugger
```

**2. Add your API key**
```bash
cp backend/.env.example backend/.env
```
Open `backend/.env` and set:
```
LLM_API_KEY=your-key-here
LLM_MODEL=gemini-3.5-flash
```

**3. Start everything**
```bash
docker compose up --build
```

**4. Open** http://localhost:8080 → click **Load example** → click **Debug**.

### On Windows or macOS
Judge0's sandbox does not work on Docker Desktop. Run your code in the worker container instead:
```powershell
$env:EXECUTOR="local"; docker compose up --build
```

### Common problems
| Problem | Fix |
|---|---|
| `port is already allocated` | Another Judge0 is running. Stop it with `docker ps` and `docker stop <name>`. |
| `Error code: 404` | The model name is wrong or retired. Change `LLM_MODEL` in `backend/.env`. |
| `Error code: 429` / "daily quota" | Gemini free-tier limit. Wait, or try `LLM_MODEL=gemini-3.5-flash-lite`. |
| `INTERNAL_ERROR` on every run | Judge0 can't run on your machine. Use `EXECUTOR=local` (see above). |

---

## How it is built

```
React UI  →  FastAPI  →  PostgreSQL job queue  →  Workers (x2)  →  LangGraph agent
                 │                                                    ├─ Judge0 (runs code)
                 └─ Redis (rate limit + cache)                        └─ Gemini (writes code)
```

- **Job queue:** jobs are stored in PostgreSQL. Workers pick them with `SKIP LOCKED`, so two workers never take the same job. If a worker crashes, another one takes over the job and resumes it from the last finished step.
- **Fast testing:** hundreds of tests are sent to Judge0 in a few batches (compile once, run many). This cut a full run from about 90 s to about 32 s.
- **Cache:** the brute force and generator for a problem are saved in Redis, so repeat runs on the same problem skip those AI calls.
- **Rate limit:** 20 requests per hour per user, using an atomic Redis script.

---

## Tests

```bash
cd backend
pip install -r requirements.txt
pytest -q
```

The agent tests use a scripted fake AI, so they run without an API key or internet.

## Evaluation

The `eval/` folder has 21 test cases with known answers: 14 buggy solutions, 2 slow ones, and 5 correct ones (to check for false alarms).

```bash
python eval/run_eval.py
```

This compares the agent against a plain "ask the AI" baseline.

---

## Project structure

```
backend/      FastAPI app, LangGraph agent, workers, tests
frontend/     React app
eval/         test cases and evaluation scripts
judge0/       sandbox configuration
docs/         full guide (PDF) and interview questions
```

## Limitations

- Problems that accept several correct answers are not supported yet.
- Random tests can miss rare worst cases, so "no bug found" is not a proof.
- The problem must be solvable by brute force on small inputs (n ≤ 10).
