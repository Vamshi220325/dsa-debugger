"""Empirical time-complexity estimate. No LLM: we measure.

If time(n) ~ c * n^k, then log(time) = log(c) + k * log(n), a straight line
on a log-log plot whose slope is k. We time the program at several sizes and
fit that slope with least squares. n log n looks like k ~ 1.1 at these sizes.

Limits worth knowing (good interview talking points):
- Random inputs may not hit the worst case (e.g. sorted input for a naive
  quicksort), so the estimate is for typical inputs.
- Start-up time (launching the process, booting Python) is the same at every
  n and flattens the slope, so we measure it on a tiny input and subtract it.
- Very fast runs (< ~5 ms after that) are mostly noise, so we drop them.
"""

from __future__ import annotations

import math

from .executor.base import Executor
from .models import ComplexityEstimate, Language, RunStatus
from .stress import generate_inputs

NOISE_FLOOR_MS = 5.0


def _label(k: float | None) -> str:
    if k is None:
        return "too fast to measure (likely fine)"
    if k < 0.5:
        return "≈ O(1) / O(log n)"
    if k < 1.35:
        return "≈ O(n) or O(n log n)"
    if k < 1.75:
        return "≈ O(n√n)"
    if k < 2.5:
        return "≈ O(n²)"
    if k < 3.5:
        return "≈ O(n³)"
    return "exponential or worse than O(n³)"


def fit_exponent(points: list[tuple[int, float]]) -> float | None:
    pts = [(n, t) for n, t in points if t >= NOISE_FLOOR_MS and n > 0]
    if len(pts) < 2:
        return None
    xs = [math.log(n) for n, _ in pts]
    ys = [math.log(t) for _, t in pts]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs)
    if den == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def probe(
    executor: Executor,
    language: Language,
    code: str,
    generator_code: str,
    max_n: int,
    time_limit_s: float,
    steps: int = 5,
) -> ComplexityEstimate:
    # Sizes max_n/2^(steps-1) ... max_n, but at least 10.
    sizes = sorted({max(10, max_n >> (steps - 1 - i)) for i in range(steps)})
    probe_tl = max(time_limit_s * 3, 2.0)
    points: list[tuple[int, float]] = []  # shown to the user, includes the TLE point
    measured: list[tuple[int, float]] = []  # used for the fit: a TLE is only a lower bound
    too_slow = False
    # Start-up cost (process launch, interpreter boot) is the same at every n,
    # and it flattens the slope. Measure it on a tiny input and subtract it.
    baseline = 0.0
    tiny, _ = generate_inputs(executor, generator_code, [(4242, 1)], exact=True)
    if tiny:
        b = executor.run(language, code, tiny[0][2], time_limit_s=probe_tl)
        if b.status == RunStatus.OK:
            baseline = b.time_ms
    for n in sizes:  # one size at a time, so we can stop at the first TLE
        tests, errors = generate_inputs(executor, generator_code, [(4242, n)], exact=True)
        if not tests:
            break
        r = executor.run(language, code, tests[0][2], time_limit_s=probe_tl, memory_mb=512)
        if r.status == RunStatus.TIME_LIMIT:
            points.append((n, probe_tl * 1000))
            too_slow = True
            break
        if r.status != RunStatus.OK:
            break
        points.append((n, r.time_ms))
        measured.append((n, max(r.time_ms - baseline, 0.0)))
        if r.time_ms > time_limit_s * 1000:
            too_slow = True

    k = fit_exponent(measured)
    projected = None
    if measured and k is not None:
        n0, t0 = measured[-1]
        projected = baseline + t0 * (max_n / n0) ** k
        if projected > time_limit_s * 1000:
            too_slow = True
    return ComplexityEstimate(
        points=points,
        exponent=round(k, 2) if k is not None else None,
        label=_label(k),
        too_slow=too_slow,
        projected_ms_at_max_n=round(projected, 1) if projected is not None else None,
    )
