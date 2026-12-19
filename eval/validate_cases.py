"""Sanity-check the dataset itself before trusting any evaluation number.

For every case: the reference passes the samples; a "bug" case really fails
against the reference on generated tests; a "correct" case never fails and is
fast; a "slow" case is correct but measured too slow.

    python eval/validate_cases.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from dsa_debugger.compare import outputs_match  # noqa: E402
from dsa_debugger.complexity import probe  # noqa: E402
from dsa_debugger.executor import get_executor  # noqa: E402
from dsa_debugger.models import Language, RunStatus  # noqa: E402
from dsa_debugger.stress import stress_test  # noqa: E402

CASES = Path(__file__).parent / "cases"


def validate(case: dict, ex) -> list[str]:
    problems = []
    ref = case["reference"]
    lang = Language(case["language"])
    for i, s in enumerate(case["samples"], 1):
        r = ex.run(Language.PYTHON, ref, s["input"], time_limit_s=10)
        if not outputs_match(s["output"], r.stdout):
            problems.append(f"reference fails sample {i}")
        u = ex.run(lang, case["code"], s["input"], time_limit_s=10)
        if u.status != RunStatus.OK or not outputs_match(s["output"], u.stdout):
            problems.append(f"submission fails sample {i} (cases should pass the samples)")
    st = stress_test(ex, lang, case["code"], [ref], case["generator"], total_tests=1000)
    if case["expected"] == "bug" and st.counterexample is None:
        problems.append("bug case: no failing test found with the ground-truth generator")
    if case["expected"] in ("correct", "slow") and st.counterexample is not None:
        problems.append(f"{case['expected']} case fails a test:\n{st.counterexample.input}")
    if case["expected"] in ("correct", "slow"):
        est = probe(ex, lang, case["code"], case["generator"], case["max_n"], case["time_limit_s"])
        if est.too_slow != (case["expected"] == "slow"):
            problems.append(f"speed mismatch: too_slow={est.too_slow} ({est.label}, {est.points})")
    return problems


def main() -> int:
    ex = get_executor()
    bad = 0
    for path in sorted(CASES.glob("*.json")):
        case = json.loads(path.read_text())
        problems = validate(case, ex)
        bad += bool(problems)
        print(f"{'OK ' if not problems else 'BAD'} {case['id']:<28} {case['expected']}")
        for p in problems:
            print("     -", p)
    print(f"\n{bad} invalid case(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
