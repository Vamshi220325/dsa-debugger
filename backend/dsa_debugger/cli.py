"""Command line: debug one case from a JSON file.

    python -m dsa_debugger.cli ../eval/cases/knapsack_reuse.json
    python -m dsa_debugger.cli case.json --executor judge0 --json

The JSON needs: statement, samples [{input, output}], code, language
("cpp" or "python"), and optionally time_limit_s and reported_verdict.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .agent.graph import run_debug
from .executor import get_executor
from .llm import get_llm
from .models import DebugReport, DebugRequest, Problem


def load_request(path: str) -> DebugRequest:
    data = json.loads(Path(path).read_text())
    return DebugRequest(
        problem=Problem(statement=data["statement"], samples=data.get("samples", []),
                        time_limit_s=data.get("time_limit_s", 2.0)),
        code=data["code"], language=data.get("language", "cpp"),
        reported_verdict=data.get("reported_verdict"),
    )


def print_report(rep: DebugReport, hints: int = 2) -> None:
    line = "=" * 70
    print(f"\n{line}\nVERDICT: {rep.verdict}\n{rep.message}\n{line}")
    if rep.counterexample:
        c = rep.counterexample
        shrunk = f" (shrunk from size {c.shrunk_from_size})" if c.shrunk_from_size else ""
        print(f"\nSmallest failing input{shrunk}:\n{c.input.rstrip()}")
        print(f"\nExpected:\n{c.expected.rstrip()}\nYour output ({c.actual_status.value}):\n{c.actual.rstrip() or '(empty)'}")
    if rep.complexity:
        x = rep.complexity
        pts = ", ".join(f"n={n}: {t:.0f}ms" for n, t in x.points)
        print(f"\nSpeed: {x.label} (exponent {x.exponent})  [{pts}]")
    if rep.diagnosis:
        d = rep.diagnosis
        print(f"\nBug type: {d.bug_category.value}  (confidence {d.confidence:.0%})\n{d.summary}")
        print(f"\nHint 1: {d.hint_1}")
        if hints >= 2:
            print(f"Hint 2: {d.hint_2}")
        if hints >= 3:
            tag = "verified by stress test" if rep.fix_verified else "NOT verified"
            print(f"\nFixed code ({tag}):\n{d.fixed_code}")
    total = sum(t.ms for t in rep.timings) / 1000
    print(f"\n{rep.tests_run} tests run, {rep.llm_calls} LLM calls, {total:.1f}s")
    for e in rep.errors:
        print("error:", e.splitlines()[0])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="DSA Debugger")
    ap.add_argument("case", help="path to a case JSON file")
    ap.add_argument("--executor", choices=["local", "judge0"], default=None)
    ap.add_argument("--hints", type=int, default=2, choices=[1, 2, 3], help="3 also prints the fixed code")
    ap.add_argument("--json", action="store_true", help="print the raw report as JSON")
    args = ap.parse_args(argv)

    req = load_request(args.case)
    start = time.time()
    rep = run_debug(req, get_llm(), get_executor(args.executor),
                    on_step=lambda s: print(f"  [{time.time() - start:5.1f}s] {s}", file=sys.stderr))
    if args.json:
        print(rep.model_dump_json(indent=2))
    else:
        print_report(rep, args.hints)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
