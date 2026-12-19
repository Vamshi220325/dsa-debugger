"""Evaluate the agent against an LLM-only baseline on eval/cases.

Every claim is checked against GROUND TRUTH that the systems never see: each
case has its own correct reference solution and test generator.

    python eval/run_eval.py                      # agent + baseline, all cases
    python eval/run_eval.py --system agent --only knapsack_item_reused
    python eval/run_eval.py --llm reference      # offline smoke test, no API key

Metrics
- bug_found:    for "bug" cases, the system gave an input on which the code is
                REALLY wrong (re-run against the reference)
- slow_found:   for "slow" cases, the system said the code is too slow
- false_alarm:  for "correct" cases, the system claimed a bug
- fix_correct:  the suggested fix passes the reference on 500 random tests
                (and is fast enough, for slow cases)
- category_ok:  the bug category matches the label
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from dsa_debugger.agent.graph import run_debug  # noqa: E402
from dsa_debugger.compare import outputs_match  # noqa: E402
from dsa_debugger.complexity import probe  # noqa: E402
from dsa_debugger.executor import get_executor  # noqa: E402
from dsa_debugger.llm import LLM, ScriptedLLM, get_llm  # noqa: E402
from dsa_debugger.models import (  # noqa: E402
    BaselineAnswer, DebugRequest, Language, Problem, RunStatus,
)
from dsa_debugger.stress import stress_test  # noqa: E402

CASES = ROOT / "eval" / "cases"
RESULTS = ROOT / "eval" / "results"

BASELINE_PROMPT = """You are an expert competitive programmer. The student's code
below gets Wrong Answer or Time Limit Exceeded (or it may be correct). Decide if it
has a bug. If it does, give a complete failing test input, the correct output for
it, the bug category, an explanation and the fixed code."""


def load_cases(only: list[str] | None) -> list[dict]:
    cases = [json.loads(p.read_text()) for p in sorted(CASES.glob("*.json"))]
    return [c for c in cases if not only or c["id"] in only]


def request_of(case: dict) -> DebugRequest:
    return DebugRequest(
        problem=Problem(statement=case["statement"], samples=case["samples"], time_limit_s=case["time_limit_s"]),
        code=case["code"], language=case["language"],
    )


# ---- ground-truth checks ---------------------------------------------------
def failure_is_real(ex, case: dict, test_input: str) -> bool:
    if not test_input.strip():
        return False
    lang = Language(case["language"])
    ref = ex.run(Language.PYTHON, case["reference"], test_input, time_limit_s=10)
    if ref.status != RunStatus.OK:
        return False  # the input itself is probably invalid
    user = ex.run(lang, case["code"], test_input, time_limit_s=case["time_limit_s"] * 2)
    return user.status != RunStatus.OK or not outputs_match(ref.stdout, user.stdout)


def fix_is_correct(ex, case: dict, fixed: str | None) -> bool:
    if not fixed or not fixed.strip():
        return False
    lang = Language(case["language"])
    for s in case["samples"]:
        r = ex.run(lang, fixed, s["input"], time_limit_s=case["time_limit_s"] * 2)
        if r.status != RunStatus.OK or not outputs_match(s["output"], r.stdout):
            return False
    st = stress_test(ex, lang, fixed, [case["reference"]], case["generator"], total_tests=500, seed_base=31337)
    if st.counterexample is not None:
        return False
    if case["expected"] == "slow":
        est = probe(ex, lang, fixed, case["generator"], case["max_n"], case["time_limit_s"])
        return not est.too_slow
    return True


# ---- systems -----------------------------------------------------------------
def run_agent(case: dict, llm: LLM, ex) -> dict:
    t = time.time()
    rep = run_debug(request_of(case), llm, ex, thread_id=f"eval-{case['id']}-{t}")
    claimed_input = rep.counterexample.input if rep.counterexample else ""
    return {
        "verdict": rep.verdict,
        "claims_bug": rep.verdict not in ("NO_BUG_FOUND", "FAILED"),
        "claims_slow": rep.verdict == "TOO_SLOW",
        "failing_input": claimed_input,
        "category": rep.diagnosis.bug_category.value if rep.diagnosis else None,
        "fixed_code": rep.diagnosis.fixed_code if rep.diagnosis else None,
        "self_verified_fix": rep.fix_verified,
        "tests_run": rep.tests_run,
        "seconds": round(time.time() - t, 1),
    }


def run_baseline(case: dict, llm: LLM, ex) -> dict:
    t = time.time()
    user = f"PROBLEM:\n{case['statement']}\n\nSAMPLES:\n" + "\n".join(
        f"input:\n{s['input']}output:\n{s['output']}" for s in case["samples"]
    ) + f"\n\nSTUDENT CODE ({case['language']}):\n{case['code']}"
    ans = llm.structured(BaselineAnswer, BASELINE_PROMPT, user, "baseline")
    return {
        "verdict": "BUG" if ans.has_bug else "NO_BUG",
        "claims_bug": ans.has_bug,
        "claims_slow": ans.has_bug and ans.bug_category.value == "time_complexity",
        "failing_input": ans.failing_input,
        "category": ans.bug_category.value if ans.has_bug else None,
        "fixed_code": ans.fixed_code,
        "seconds": round(time.time() - t, 1),
    }


def score(case: dict, out: dict, ex) -> dict:
    exp = case["expected"]
    s = {"bug_found": None, "slow_found": None, "false_alarm": None, "fix_correct": None, "category_ok": None}
    if exp == "bug":
        s["bug_found"] = failure_is_real(ex, case, out["failing_input"])
    elif exp == "slow":
        s["slow_found"] = bool(out["claims_slow"])
    else:
        s["false_alarm"] = bool(out["claims_bug"])
    if exp in ("bug", "slow"):
        s["fix_correct"] = fix_is_correct(ex, case, out["fixed_code"])
        s["category_ok"] = out["category"] == case["bug_category"]
    return s


# ---- scripted LLM for the offline smoke test --------------------------------
def reference_llm(case: dict) -> ScriptedLLM:
    """Answers with the case's own reference/generator. Tests the harness only."""
    from langchain_core.messages import AIMessage

    def handler(tag, req):
        if tag == "parse_problem":
            return {"input_format": "-", "output_format": "-", "constraints": "-", "max_n": case["max_n"]}
        if tag in ("write_oracle", "write_oracle_2"):
            return {"code": case["reference"]}
        if tag == "write_generator":
            return {"code": case["generator"]}
        if tag == "diagnose_step":
            return AIMessage(content="done")
        if tag == "write_diagnosis":
            return {"bug_category": case["bug_category"] or "other", "summary": "-", "explanation": "-",
                    "hint_1": "-", "hint_2": "-", "fixed_code": case["code"], "confidence": 0.5}
        if tag == "baseline":
            return {"has_bug": True, "bug_category": "other", "failing_input": case["samples"][0]["input"],
                    "expected_output": "", "explanation": "-", "fixed_code": ""}
        raise ValueError(tag)

    return ScriptedLLM(handler)


def summarize(rows: list[dict], system: str) -> dict:
    mine = [r for r in rows if r["system"] == system and "error" not in r]

    def rate(key):
        vals = [r["score"][key] for r in mine if r["score"][key] is not None]
        return (round(sum(vals) / len(vals), 3), len(vals)) if vals else (None, 0)

    return {
        "system": system,
        "bug_found": rate("bug_found"), "slow_found": rate("slow_found"),
        "false_alarm": rate("false_alarm"), "fix_correct": rate("fix_correct"),
        "category_ok": rate("category_ok"),
        "avg_seconds": round(sum(r["out"]["seconds"] for r in mine) / max(1, len(mine)), 1),
        "avg_llm_calls": round(sum(r["llm_calls"] for r in mine) / max(1, len(mine)), 1),
        "errors": sum(1 for r in rows if r["system"] == system and "error" in r),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", choices=["agent", "baseline", "both"], default="both")
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--llm", choices=["real", "reference"], default="real")
    ap.add_argument("--workers", type=int, default=1, help="cases in parallel (mind API rate limits)")
    ap.add_argument("--mlflow", action="store_true", help="also log the run to MLflow")
    args = ap.parse_args()

    ex = get_executor()
    cases = load_cases(args.only)
    systems = ["agent", "baseline"] if args.system == "both" else [args.system]
    jobs = [(c, s) for c in cases for s in systems]

    def job(item):
        case, system = item
        llm = reference_llm(case) if args.llm == "reference" else get_llm()
        try:
            out = (run_agent if system == "agent" else run_baseline)(case, llm, ex)
            row = {"case": case["id"], "expected": case["expected"], "system": system, "out": out,
                   "score": score(case, out, ex), "llm_calls": llm.calls,
                   "tokens": llm.input_tokens + llm.output_tokens}
        except Exception as exc:  # noqa: BLE001 - one bad case must not stop the run
            row = {"case": case["id"], "expected": case["expected"], "system": system, "error": repr(exc)}
        sc = row.get("score", {})
        flags = " ".join(f"{k}={v}" for k, v in sc.items() if v is not None) or row.get("error", "")
        print(f"{system:<8} {case['id']:<28} {flags}", flush=True)
        return row

    with ThreadPoolExecutor(args.workers) as pool:
        rows = list(pool.map(job, jobs))

    summary = [summarize(rows, s) for s in systems]
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = RESULTS / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps({"summary": summary, "rows": rows}, indent=2))

    lines = ["| metric | " + " | ".join(s["system"] for s in summary) + " |",
             "|---|" + "---|" * len(summary)]
    for key, label in [("bug_found", "Real failing test found (bug cases)"),
                       ("slow_found", "Too-slow detected (slow cases)"),
                       ("false_alarm", "False alarm (correct cases, lower is better)"),
                       ("fix_correct", "Fix passes ground truth"),
                       ("category_ok", "Bug category correct")]:
        cells = [f"{s[key][0]:.0%} (n={s[key][1]})" if s[key][0] is not None else "-" for s in summary]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines.append("| Avg seconds per case | " + " | ".join(str(s["avg_seconds"]) for s in summary) + " |")
    lines.append("| Avg LLM calls per case | " + " | ".join(str(s["avg_llm_calls"]) for s in summary) + " |")
    table = "\n".join(lines)
    (out_dir / "summary.md").write_text(table + "\n")
    print("\n" + table + f"\n\nSaved to {out_dir}")

    if args.mlflow:
        import mlflow

        mlflow.set_experiment("dsa-debugger-eval")
        with mlflow.start_run(run_name=stamp):
            mlflow.log_params({"llm": args.llm, "cases": len(cases)})
            for s in summary:
                for key in ("bug_found", "slow_found", "false_alarm", "fix_correct", "category_ok"):
                    if s[key][0] is not None:
                        mlflow.log_metric(f"{s['system']}_{key}", s[key][0])
            mlflow.log_artifacts(str(out_dir))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
