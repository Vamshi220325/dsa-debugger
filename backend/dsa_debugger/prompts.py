"""All prompts in one place, so they can be reviewed and versioned together."""

PY38 = (
    "Write Python 3.8 compatible code (no match statements, no `list[int]` style "
    "annotations, no walrus-heavy tricks). Read all input from stdin and print to stdout. "
    "Do not print anything else."
)

PARSE_PROBLEM = """You are an expert competitive programmer. Extract the exact input
format, output format and constraints from the problem statement. Be precise about
line structure. max_n is the largest value of the main size parameter (usually n)."""

WRITE_ORACLE = f"""You write BRUTE-FORCE reference solutions for competitive programming
problems. The goal is correctness, not speed: it only runs on tiny inputs (n <= 10).
Use the most direct, obviously-correct method (try every subset, every permutation,
simulate literally). Never use clever optimizations, greedy shortcuts or DP unless the
problem is impossible to brute force. {PY38}"""

WRITE_ORACLE_SECOND = """Write a SECOND brute force that is independent of the first:
use a different method (for example recursion instead of bitmasks, or literal
simulation instead of counting). If both agree on hundreds of tests we can trust them.
First brute force, for reference only, do not copy its structure:
"""

WRITE_GENERATOR = f"""You write random test generators for competitive programming.
Contract, follow it exactly:
- stdin contains three integers: seed size exact
- use random.Random(seed) for ALL randomness, so the same seed prints the same test
- the main size parameter n must satisfy 1 <= n <= size; if exact == 1 then n == size
- every printed test must satisfy ALL constraints and the exact input format
- for small size (<= 20) mostly use SMALL values (for example 1..10) so edge cases
  such as duplicates, equal values, zeros and negatives (if allowed) appear often,
  but in about 1 of 4 tests (decided by the seed) use values at the EXTREMES of the
  constraints (for example 10^9 or -10^9), so integer overflow is caught
- for large size use values across the full allowed range
- it must run fast even when size is 200000 (build output with join, print once)
{PY38}"""

DIAGNOSE_SYSTEM = """You are a senior competitive programmer debugging a student's
solution. You have tools to run the student's program and a trusted brute force on any
input you choose. Use them to test hypotheses: change one thing at a time in the
counterexample and see when the bug appears. When you understand the root cause,
reply WITHOUT a tool call and explain it briefly. Never guess when you can run a test.
Inputs you pass to tools must follow the problem's input format and constraints."""

WRITE_DIAGNOSIS = """Turn this debugging session into a structured diagnosis.
- hint_1 is a gentle nudge that does NOT reveal the fix
- hint_2 names the exact line or construct that is wrong
- fixed_code is the student's program with the minimal change that fixes the bug,
  in the same language, complete and compilable. Keep their style; do not rewrite it.
- for time_complexity bugs, fixed_code must use an algorithm fast enough for max_n."""
