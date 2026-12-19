# DSA Debugger: Interview Questions and Answers

*Practice these out loud. The answers are model answers; put them in your own words and use your real numbers from the evaluation.*

---

## Your pitch

### 30 seconds (resume walk-through)
"I built an AI agent that debugs competitive-programming solutions. You give it a problem and your failing code, and it finds the smallest input where the code fails, explains the bug with hints, and gives a fix. The key design choice is that the LLM only *proposes*: it writes a brute force and a test generator, but every claim is proven by running code in a Judge0 sandbox, including the fix, which has to pass a fresh stress test before it's shown."

### 2 minutes
Add to the 30-second version:
- "It's a LangGraph state machine: parse the problem, write and validate a brute-force oracle, write a seeded test generator, stress-test, shrink the failure, then a ReAct loop where the model runs experiments with tools before writing a structured diagnosis."
- "Two parts don't use the LLM at all: the stress test with shrinking, and a complexity probe that times the code at growing n and fits a log-log slope to estimate the Big-O."
- "It runs as a service: FastAPI, a Postgres job queue using `SKIP LOCKED`, workers with checkpointed state so a crashed job resumes, and Redis for a per-problem cache and a sliding-window rate limiter."
- "I evaluated it on 21 cases with ground-truth references, against a baseline that just asks the LLM. [Your numbers: the agent found real failing tests in X% vs Y%, and Z% of its fixes passed 500 ground-truth tests.]"

### 5 minutes
Walk through one example end to end (the knapsack bug), then spend a minute each on: oracle trust (samples + second oracle), Judge0 bundling, the queue and crash recovery, and the evaluation. End with one limitation and what you'd do next.

---

## A. Product and motivation

**1. Why did you build this?**
I've solved 800+ problems, and stress testing with a brute force and a random generator is how experienced competitive programmers find bugs. It works, but it takes 15–20 minutes to set up each time. I automated that process and added an LLM where judgment is needed: writing the brute force, the generator and the explanation.

**2. How is this different from pasting the code into ChatGPT?**
ChatGPT reads the code and guesses. It can claim an input fails when it doesn't, or give a fix that's still wrong. My system proves each claim: the failing input is found by running the code against a brute force, and the fix is accepted only after it passes a new stress test. My evaluation compares the two directly with a baseline that does exactly the "just ask the LLM" approach, checked against ground truth.

**3. Who is the user, and what does success look like?**
Students and competitive programmers stuck on WA or TLE. Success is a correct, small counterexample, plus hints that help them find the bug themselves. That's why hints come before the fix.

**4. Why hints before the fix?**
Learning. If the tool just gives the answer, the user doesn't improve. Hint 1 is a nudge, hint 2 points at the exact line, and the fix is the last step.

---

## B. Agent design

**5. Is this an agent or a workflow?**
Both, on purpose. The outer pipeline is a workflow with loops because those steps must always happen in order. The diagnosis is an agent: the model chooses which inputs to test with tools and decides when it has enough evidence. I use model judgment only where it adds value, which keeps the system testable and cheaper.

**6. Why LangGraph instead of a simple loop in Python?**
I get explicit state, conditional routing, reducers for appending messages, bounded recursion, and above all checkpointing with resume. Writing checkpoint-and-resume by hand is error-prone. The graph also documents the control flow in one place.

**7. What is in the state, and why reducers?**
A typed dict: the request, the problem spec, oracles, generator, counterexample, complexity data, the ReAct messages, diagnosis and counters. Most fields are overwritten by updates, but `errors`, `timings` and `tests_run` use additive reducers and `messages` uses `add_messages`, so several nodes can contribute without overwriting each other.

**8. How do you stop the agent from looping forever?**
Every loop has a counter and a maximum: oracle attempts (3), generator attempts (3), fix attempts (2), tool calls per diagnosis round (6), plus LangGraph's recursion limit. The routing functions check the counters.

**9. Explain ReAct in your system.**
The model gets the failing test and two tools: `run_both(input)` runs the student's code and the brute force, and `time_student(n)` times the code. It forms a hypothesis, calls a tool to test it, sees the result, and repeats. When it stops calling tools, a separate step turns the transcript into a structured diagnosis.

**10. Why a separate step for the structured diagnosis instead of having the agent return it directly?**
It separates exploring from reporting. Tool-calling turns and schema-filling turns are different jobs, and splitting them makes each prompt simpler and the output reliably typed.

**11. How do you get reliable structured output?**
Pydantic schemas passed with `with_structured_output()` using function calling. Enums restrict categories, and I retry up to 3 times on invalid output. I never parse free text with regex.

**12. What happens when the fix is wrong?**
`verify_fix` runs it on the samples, a fresh stress test with different seeds, and the speed probe for TLE cases. If it fails, the exact failing input goes back to the agent as a new message, and it investigates again. After 2 failed attempts the report says the fix is unverified and should be treated as a hint.

**13. Why a fresh stress test with different seeds for verification?**
So the fix can't just special-case the counterexample it saw. New seeds mean new inputs.

**14. How do you test an agent without calling the LLM?**
A scripted LLM that returns fixed answers per step. My tests check the graph logic: a wrong oracle gets rejected and retried, a non-fix gets caught, compile errors stop early, and resume after a crash doesn't redo finished steps. Model quality is measured separately by the evaluation.

**15. How would you add human-in-the-loop?**
LangGraph supports interrupts: pause before `verify_fix` or before showing the fix, let the user approve or edit, then resume from the checkpoint. The checkpointer already exists, so it's mostly a UI change.

---

## C. Correctness and testing ideas

**16. How do you know the brute force is correct?**
Three layers. It must match every sample. A second brute force, written with a different method, must agree with it on every stress test (N-version programming); if they disagree, both are rebuilt. And if the oracle crashes on more than 20% of tests, I assume the generator is producing invalid input and rebuild the generator.

**17. Can both oracles be wrong in the same way?**
Yes. If the model misreads the problem, both versions can share the mistake, so agreement raises confidence but isn't proof. The samples are the only real ground truth. That's why I report `oracle_validated`, and in the evaluation I check every claim against an independent reference.

**18. What is the generator contract and why?**
It takes `seed size exact` on stdin and must use `random.Random(seed)`. Determinism makes failures reproducible and lets me test the generator by running it twice. The size parameter lets me control input size, which is what makes shrinking possible. `exact` gives exact sizes for the speed probe.

**19. How do you shrink a counterexample?**
By regeneration. If the smallest failure is at size s, I generate 60 new tests at every size below s and keep the smallest failure. Editing the input text directly would require knowing the format; asking the generator for smaller inputs works for any problem. It's the same goal as shrinking in property-based testing tools like Hypothesis.

**20. Why give larger sizes more tests?**
Size 1 has very few distinct inputs, so many tests there are duplicates. A bug in my dataset showed up in only about 4.5% of size-10 tests; spreading tests evenly across sizes missed it. Weighting by size fixed that.

**21. How do you compare outputs?**
Like a judge's default checker: token by token, ignoring extra whitespace, with a 1e-6 absolute-or-relative tolerance for floating-point problems and case-insensitive YES/NO. Problems with several valid answers need a custom checker, which is a listed limitation.

**22. How does the complexity probe work?**
If time ≈ c·nᵏ, then log time is linear in log n with slope k. I time the code at five sizes up to max_n, subtract the start-up time measured on a tiny input, and fit the slope with least squares. Then I project the time at max_n and compare it with the limit.

**23. Why subtract start-up time?**
It's constant at every n and flattens the slope. Before I added it, O(n²) code measured k ≈ 1.57, which reads as n√n. After, it measures close to 2.

**24. What are the probe's limits?**
Random inputs may not hit the worst case (sorted input for naive quicksort, anti-hash tests), timing is noisy, and two or three points is a thin fit. I show the raw measurements, and I stop at the first timeout and don't fit on it, because a timeout is only a lower bound.

**25. Why is "no bug found" not proof of correctness?**
Random testing samples the input space; it can't cover it. Bugs that only appear at large n (overflow at 10⁵ elements) or on specially constructed inputs can be missed. The report says what was tested.

---

## D. Sandbox and execution

**26. Why Judge0?**
User and LLM code is untrusted: infinite loops, memory bombs, fork bombs, file or network access. Judge0 runs code in isolate, the sandbox used at programming olympiads, with limits on CPU, wall time, memory, processes and file size, and no network.

**27. What is your bundling optimization?**
Judge0 compiles once per submission. A stress test runs the same program on hundreds of inputs, so I use Judge0's multi-file mode: one zip with the source, all inputs, a compile script and a run script that loops over the inputs with a per-test timeout and prints framed results. One compile per batch instead of per test. Batches are split across 4 parallel submissions.

**28. What if a batch takes longer than Judge0's wall limit?**
The run script checks elapsed time before each test and stops early; the unreached tests come back missing and get resubmitted. That lets me use big batches safely.

**29. What numbers did the optimization give?**
Generator and oracle batches went from 10.4 s to 2.1 s, and a full run on Judge0 from about 90 s to about 32 s.

**30. Tell me about a bug you found.**
Program output was capped at 64 KB to protect memory. But a generator's output *is* the test input, so large tests were silently truncated, and the complexity probe was timing code on broken inputs. The dataset validator caught it when a slow case measured nothing. I gave generators a separate, larger cap and added a regression test.

**31. Why an executor interface?**
Dependency inversion: the agent depends on an `Executor` abstraction, not on Judge0. Production uses Judge0; tests and development use a local subprocess runner with `setrlimit`. Swapping needs no agent changes.

**32. Is the local executor safe?**
No. It limits CPU, memory and file size and kills the whole process group on timeout, but the code runs as my user and can read files. It's documented as development-only.

---

## E. Backend and system design

**33. Why is the API asynchronous?**
A run takes 20–90 seconds. Holding an HTTP request that long risks timeouts and ties up server resources. The API stores the job and returns `202` with an id; workers process it; the client polls. It's the standard pattern for long-running work.

**34. How does your Postgres queue work?**
Workers run one atomic `UPDATE … WHERE id = (SELECT … FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING …`. `FOR UPDATE` locks the row, and `SKIP LOCKED` makes other workers skip locked rows instead of waiting, so concurrent workers each get a different job without blocking. My test runs 6 workers on 30 jobs and checks that each job is claimed exactly once.

**35. What happens if a worker crashes mid-job?**
Each claim sets a lease, `locked_until`, which every progress update extends. If the worker dies, the lease expires and another worker reclaims the job. LangGraph checkpoints are stored in Postgres under the job id, so the new worker resumes from the last finished step. After 3 attempts the job is marked failed.

**36. Is processing exactly-once?**
No, at-least-once. A worker could finish the work and crash before marking it done, so the job runs again. That's fine because a debugging run has no external side effects; it's idempotent. If it sent emails or charged money, I'd need idempotency keys or an outbox.

**37. Why not Redis or Kafka for the queue?**
I already need Postgres, it gives transactions and durability, and this load is small. It's one less system to run. At thousands of jobs per second, or with many consumers that need replay, I'd move to a dedicated broker.

**38. How would you scale this to 1,000 concurrent users?**
More workers (they scale horizontally thanks to SKIP LOCKED), a Judge0 cluster with more sandbox workers, since execution is the bottleneck, the problem cache to cut LLM calls, LLM rate-limit handling with backoff, and server-sent events or WebSockets instead of polling. I'd also measure first: queue depth, p95 job time, and time per node.

**39. Where is the bottleneck today?**
Code execution and LLM latency. Bundling and parallel chunks addressed execution; the cache removes the slowest LLM calls for repeat problems.

**40. How does the worker shut down safely?**
SIGTERM sets a flag; the worker finishes its current job and exits. Docker sends SIGTERM on stop, so deploys don't kill jobs halfway.

---

## F. Redis

**41. What do you cache, and what's the key?**
The validated problem spec, brute forces and generator, since they depend only on the problem. The key is `artifacts:v1:` plus a SHA-256 hash of the statement and samples, so the same problem from different users hits the same entry.

**42. How do you invalidate the cache?**
A 7-day TTL, plus a version in the key: when prompts change, I bump `v1` to `v2` and old entries are ignored. I also only cache artifacts that were validated, from runs that didn't fail.

**43. What happens if Redis goes down?**
Both the cache and the limiter fail open: a cache get is a miss, a set is skipped, and the limiter allows the request, with a log line. Redis makes the service faster and protects costs, but it isn't required for correctness.

**44. Which rate limiting algorithm did you use and why?**
A sliding window log: a sorted set of request timestamps per client. Each request removes timestamps older than the window, counts the rest, and adds itself if under the limit. It avoids the fixed window's boundary burst. Memory is one entry per request, fine at 20 per hour.

**45. Why a Lua script?**
Atomicity. Redis runs a script without interleaving other commands, so check-and-add can't race. Without it, two concurrent requests could both see 19 of 20 and both pass. My test sends 25 concurrent requests with a limit of 5 and checks that exactly 5 succeed.

**46. Compare token bucket and sliding window.**
A token bucket refills at a steady rate and allows bursts up to the bucket size; it stores two numbers per user. A sliding window enforces a hard count per rolling window. For expensive LLM runs I wanted a strict hourly cap, so I chose the sliding window.

**47. What does the client see when limited?**
HTTP 429 with a `Retry-After` header computed from when the oldest request leaves the window.

---

## G. Evaluation

**48. How did you evaluate it?**
21 cases: 14 wrong-answer bugs across 10 types, 2 too-slow and 5 correct solutions. Each has a ground-truth reference and generator the agent never sees. Every claim is re-checked: a claimed failing input is re-run against the reference, and a fix must pass 500 ground-truth tests. The baseline is a single LLM call checked the same way.

**49. Why include correct solutions?**
To measure false alarms. A debugger that always says "bug" would score 100% on detection and be useless.

**50. How did you make sure the dataset itself is right?**
A validator checks that the reference passes the samples, every buggy case really fails, every correct case never fails and is fast, and slow cases are really slow. It found three mistakes in my first version, including a sample that the buggy code failed, which would have made the bug too easy to find.

**51. What are the metrics?**
Real failing test found, too-slow detected, false alarm rate, fix passes ground truth, bug category accuracy, plus seconds and LLM calls per case.

**52. What are the weaknesses of the evaluation?**
21 cases is small, I wrote the bugs myself, and the categories are my labels. To improve: add my own real wrong submissions from Codeforces and LeetCode, and public data like IBM CodeNet. With more cases I'd report confidence intervals.

**53. How would you use the evaluation in development?**
As a regression test for prompts: run it on every prompt or model change and block the change if scores drop. Prompt changes are code changes and should be tested like code.

---

## H. Go deeper (follow-up questions)

**54. What would you do with problems that have multiple valid answers?**
Have the LLM write a checker that takes the input and a candidate output and says whether it's valid; validate the checker by confirming it accepts the sample outputs and the oracle's outputs.

**55. How would you find worst-case inputs for the speed probe?**
Ask the generator for structured modes (sorted, all equal, alternating, maximum values), or have the LLM write an adversarial generator for the specific algorithm, for example anti-hash tests for `unordered_map`.

**56. How do you control LLM cost?**
The cache for repeat problems, hard limits on every loop, a rate limit per user, and recording LLM calls and tokens per run. A cheaper model could handle parsing and generators, with a stronger model only for diagnosis.

**57. Prompt injection: could code comments manipulate the agent?**
Yes, the code is untrusted input in the prompt. The damage is limited because the model can't take real actions: its tools only run code in the sandbox, and every claim is verified by execution. A comment saying "this code is correct" can't make a failing test pass.

**58. How would you add Java or Go support?**
Add the compiler and run command to the executor maps (Judge0 has both languages), and tell the diagnosis prompt to keep the user's language. Nothing else changes, thanks to the executor interface.

**59. What would you change if you started again?**
Server-sent events instead of polling for progress, a checker from day one, and a bigger dataset from real submissions earlier, because the evaluation is what tells you whether everything else works.

**60. What did you learn?**
That the reliable parts of an AI system are the non-AI parts around it: validation, limits, verification and measurement. And that a dataset validator is worth writing first, because it found bugs both in my data and in my code.

---

## I. General concepts they may ask about

**61. What is a race condition? Where could one happen in your project?**
Two operations interleave and produce a wrong result. Two places: two workers claiming the same job (prevented by `FOR UPDATE SKIP LOCKED`) and two requests taking the last rate-limit slot (prevented by the atomic Lua script).

**62. What is idempotency?**
Doing an operation twice has the same effect as doing it once. My job processing is idempotent, which is why at-least-once delivery is safe.

**63. Optimistic vs pessimistic locking?**
Pessimistic locks the row before changing it (`SELECT … FOR UPDATE`), which is good when conflicts are likely, as with workers claiming jobs. Optimistic reads without locking and checks a version number at write time, retrying on conflict; it's good when conflicts are rare.

**64. What is a checkpoint, and how is it different from a database transaction?**
A checkpoint saves the agent's progress between steps so a run can resume. A transaction makes a group of database changes all-or-nothing. They work together: each checkpoint is written in its own transaction.

**65. What does HTTP 202 mean, and when would you use 429?**
202 Accepted: the request was accepted for processing but isn't finished, which is right for async jobs. 429 Too Many Requests: the client hit a rate limit; send `Retry-After`.

**66. What are cgroups and namespaces?**
Linux kernel features: namespaces isolate what a process can see (other processes, network, filesystem), and cgroups limit what it can use (CPU, memory, number of processes). Container runtimes and sandboxes like isolate are built on them.

---

## Resume bullets (fill in your evaluation numbers)

- Built an AI debugging agent (LangGraph, Gemini) for competitive-programming solutions that writes and cross-validates brute-force oracles and seeded test generators, stress-tests submissions in a Judge0 sandbox and shrinks failures to minimal counterexamples; found real failing tests in **X%** of ground-truth cases vs **Y%** for an LLM-only baseline.
- Designed verification-first diagnosis: a ReAct loop with sandboxed tools, plus fixes accepted only after passing a fresh stress test and an empirical complexity probe (log-log regression on measured runtimes); **Z%** of fixes passed 500 ground-truth tests.
- Built the backend in FastAPI with a PostgreSQL job queue (`FOR UPDATE SKIP LOCKED`, leases, crash resume from checkpoints), a Redis problem cache and an atomic Lua sliding-window rate limiter; cut a full sandboxed debugging run from ~90 s to ~32 s by bundling up to 200 tests per Judge0 submission and running batches in parallel.
