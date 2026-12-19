"""Output comparison, like an online judge's default checker."""

from __future__ import annotations


def _is_number(tok: str) -> bool:
    try:
        float(tok)
        return True
    except ValueError:
        return False


def outputs_match(expected: str, actual: str, float_tol: float | None = None) -> bool:
    """Token-wise comparison that ignores extra whitespace and blank lines.

    With float_tol, numeric tokens may differ by an absolute OR relative error
    of float_tol (the usual "1e-6" rule on Codeforces).
    """
    exp, act = expected.split(), actual.split()
    if len(exp) != len(act):
        return False
    for e, a in zip(exp, act):
        if e == a:
            continue
        if float_tol is not None and _is_number(e) and _is_number(a):
            fe, fa = float(e), float(a)
            if abs(fe - fa) <= float_tol * max(1.0, abs(fe)):
                continue
        # Case-insensitive YES/NO is accepted by most judges.
        if e.lower() == a.lower() and e.lower() in {"yes", "no"}:
            continue
        return False
    return True
