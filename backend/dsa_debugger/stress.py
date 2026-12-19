"""Stress testing and shrinking. No LLM in this file: everything is decided
by running code.

Generator contract (the LLM writes the generator to follow it):
    stdin:  "<seed> <size> <exact>"
    stdout: one valid test input
    - the same seed and size must always print the same test (deterministic)
    - the main size parameter n satisfies 1 <= n <= size
    - when exact == 1, n == size (used by the complexity probe)

Strategy:
1. Generate tests at several sizes (1..10) in one batch, run the user's
   program and the trusted oracles on all of them in parallel, and compare.
   Among the failures, keep the one with the smallest size.
2. Shrink: if that failure has size s > 1, try many fresh seeds at every size
   1..s-1 (again one batch) and keep the smallest failure found.
   Small failing tests are far easier to understand. This "shrink by
   regeneration" idea is how property-testing tools like Hypothesis find
   minimal examples without knowing the input format.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from .compare import outputs_match
from .executor.base import GENERATOR_OUTPUT_BYTES, Executor
from .models import Counterexample, Language, RunStatus

DEFAULT_SIZES = [1, 2, 3, 4, 5, 6, 8, 10]
STRESS_TL = 1.0  # stress inputs are small, so 1s is generous


@dataclass
class StressResult:
    counterexample: Counterexample | None
    tests_run: int
    generator_errors: list[str] = field(default_factory=list)
    oracle_errors: list[str] = field(default_factory=list)
    oracle_disagreement: str | None = None


def generate_inputs(
    executor: Executor, generator_code: str, seeds_sizes: list[tuple[int, int]], exact: bool = False
) -> tuple[list[tuple[int, int, str]], list[str]]:
    """Run the generator for each (seed, size). Returns (tests, errors)."""
    stdins = [f"{seed} {size} {int(exact)}\n" for seed, size in seeds_sizes]
    results = executor.run_many(Language.PYTHON, generator_code, stdins, time_limit_s=5, memory_mb=1024,
                               max_output_bytes=GENERATOR_OUTPUT_BYTES)
    tests, errors = [], []
    for (seed, size), r in zip(seeds_sizes, results):
        if r.status != RunStatus.OK or not r.stdout.strip():
            errors.append(f"seed={seed} size={size}: {r.status.value} {r.stderr[-300:]}")
            continue
        tests.append((seed, size, r.stdout))
    return tests, errors


def check_generator(executor: Executor, generator_code: str) -> list[str]:
    """Validate the generator: it runs, prints something, and is deterministic."""
    plan = [(s, size) for size in (1, 3, 10) for s in (1, 2)]
    first, errors = generate_inputs(executor, generator_code, plan)
    if errors:
        return errors
    again, errors = generate_inputs(executor, generator_code, plan)
    if errors:
        return errors
    if [t[2] for t in first] != [t[2] for t in again]:
        return ["Generator is not deterministic: the same seed produced different tests."]
    return []


def _compare_batch(
    executor: Executor,
    language: Language,
    user_code: str,
    oracle_codes: list[str],
    tests: list[tuple[int, int, str]],
    float_tol: float | None,
) -> tuple[Counterexample | None, int | None, list[str], str | None]:
    """Run the user's code and every oracle on all tests, in parallel.

    Returns (smallest failure, its size, oracle errors, oracle disagreement).
    """
    inputs = [t[2] for t in tests]
    with ThreadPoolExecutor(1 + len(oracle_codes)) as pool:
        user_f = pool.submit(executor.run_many, language, user_code, inputs, STRESS_TL)
        oracle_fs = [pool.submit(executor.run_many, Language.PYTHON, oc, inputs, 5.0) for oc in oracle_codes]
        user = user_f.result()
        oracles = [f.result() for f in oracle_fs]
    oracle_errors: list[str] = []
    failures: list[tuple[int, Counterexample]] = []

    for i, (seed, size, text) in enumerate(tests):
        ref = oracles[0][i]
        if ref.status != RunStatus.OK:
            oracle_errors.append(f"oracle {ref.status.value} on seed={seed} size={size}: {ref.stderr[-200:]}")
            continue
        # N-version check: independent oracles must agree, or none is trusted.
        for other in oracles[1:]:
            if other[i].status != RunStatus.OK or not outputs_match(ref.stdout, other[i].stdout, float_tol):
                return None, None, oracle_errors, (
                    f"The two brute-force oracles disagree on this input:\n{text}\n"
                    f"oracle A: {ref.stdout.strip()[:200]}\noracle B: {other[i].stdout.strip()[:200]}"
                )
        u = user[i]
        if u.status == RunStatus.COMPILE_ERROR:
            break
        if u.status != RunStatus.OK or not outputs_match(ref.stdout, u.stdout, float_tol):
            failures.append(
                (size, Counterexample(input=text, expected=ref.stdout, actual=u.stdout, actual_status=u.status))
            )
    if not failures:
        return None, None, oracle_errors, None
    # Smallest size, then shortest text: the easiest failure for a human to read.
    size, cx = min(failures, key=lambda f: (f[0], len(f[1].input)))
    return cx, size, oracle_errors, None


def stress_test(
    executor: Executor,
    language: Language,
    user_code: str,
    oracle_codes: list[str],
    generator_code: str,
    total_tests: int = 300,
    sizes: list[int] | None = None,
    float_tol: float | None = None,
    seed_base: int = 1000,
) -> StressResult:
    """One batch over all sizes (fast on Judge0: few big submissions instead
    of many small ones), then one shrinking batch if a failure was found."""
    sizes = sizes or DEFAULT_SIZES
    # Bigger sizes get more tests: size 1 has few distinct inputs, size 10 has many.
    weight = sum(sizes)
    plan = [(seed_base + size * 10_000 + k, size)
            for size in sizes for k in range(max(5, total_tests * size // weight))]
    tests, gen_errors = generate_inputs(executor, generator_code, plan)
    if not tests:
        return StressResult(None, 0, gen_errors)
    cx, size, oracle_errors, disagreement = _compare_batch(
        executor, language, user_code, oracle_codes, tests, float_tol
    )
    if disagreement or cx is None:
        return StressResult(None, len(tests), gen_errors, oracle_errors, disagreement)
    cx, extra = shrink(executor, language, user_code, oracle_codes, generator_code, cx, size, float_tol)
    return StressResult(cx, len(tests) + extra, gen_errors, oracle_errors)


def shrink(
    executor: Executor,
    language: Language,
    user_code: str,
    oracle_codes: list[str],
    generator_code: str,
    found: Counterexample,
    found_size: int,
    float_tol: float | None,
    seeds_per_size: int = 60,
) -> tuple[Counterexample, int]:
    """Try many fresh seeds at every size below the failing one, in one batch.

    Returns (smallest counterexample, number of extra tests run)."""
    if found_size <= 1:
        return found, 0
    plan = [(77_000 + size * 1000 + k, size) for size in range(1, found_size) for k in range(seeds_per_size)]
    tests, _ = generate_inputs(executor, generator_code, plan)
    if not tests:
        return found, 0
    cx, size, _, disagreement = _compare_batch(executor, language, user_code, oracle_codes, tests, float_tol)
    if cx is not None and not disagreement and size < found_size:
        cx.shrunk_from_size = found_size
        return cx, len(tests)
    return found, len(tests)
