"""End-to-end agent tests with a scripted LLM (no network, no API key).

The scripted model returns fixed answers for each step, so these tests check
the graph's wiring: routing, retries, verification and resume from a
checkpoint. The real model is exercised by the evaluation script instead.
"""

import sqlite3

import pytest
from langchain_core.messages import AIMessage
from langgraph.checkpoint.sqlite import SqliteSaver

from dsa_debugger.agent.graph import build_graph, run_debug
from dsa_debugger.executor.local import LocalExecutor
from dsa_debugger.llm import ScriptedLLM
from dsa_debugger.models import BugCategory, DebugRequest, Language, Problem, Sample

from . import fixtures as fx

RECURSIVE_ORACLE = """\
import sys
d = sys.stdin.read().split(); n, W = int(d[0]), int(d[1])
it = [(int(d[2 + 2 * i]), int(d[3 + 2 * i])) for i in range(n)]
def go(i, cap):
    if i == n: return 0
    best = go(i + 1, cap)
    if it[i][0] <= cap: best = max(best, it[i][1] + go(i + 1, cap - it[i][0]))
    return best
print(go(0, W))
"""


def knapsack_request(code=fx.KNAPSACK_BUGGY_CPP):
    return DebugRequest(
        problem=Problem(statement=fx.KNAPSACK_STATEMENT, samples=[Sample(**s) for s in fx.KNAPSACK_SAMPLES]),
        code=code, language=Language.CPP,
    )


def knapsack_llm(oracle_answers=None, fixes=None):
    """oracle_answers / fixes: lists consumed in order, to script retries."""
    oracle_answers = list(oracle_answers or [fx.KNAPSACK_ORACLE_PY])
    fixes = list(fixes or [fx.KNAPSACK_FIXED_CPP])
    step = {"n": 0}

    def handler(tag, req):
        if tag == "parse_problem":
            return {"input_format": "n W, then n lines w v", "output_format": "one integer",
                    "constraints": "1<=n<=100", "max_n": 100}
        if tag == "write_oracle":
            return {"code": oracle_answers.pop(0) if len(oracle_answers) > 1 else oracle_answers[0]}
        if tag == "write_oracle_2":
            return {"code": RECURSIVE_ORACLE}
        if tag == "write_generator":
            return {"code": fx.KNAPSACK_GENERATOR_PY}
        if tag == "diagnose_step":
            step["n"] += 1
            if step["n"] == 1:
                return AIMessage(content="Test one item that fits twice.",
                                 tool_calls=[{"name": "run_both", "args": {"input": "1 4\n2 3\n"}, "id": "c1"}])
            return AIMessage(content="The upward loop lets one item be used twice.")
        if tag == "write_diagnosis":
            return {"bug_category": BugCategory.DP_STATE_OR_ORDER, "summary": "Item reused",
                    "explanation": "Upward loop reads dp values already updated by the same item.",
                    "hint_1": "Can one item be counted twice?", "hint_2": "Look at the inner loop direction.",
                    "fixed_code": fixes.pop(0) if len(fixes) > 1 else fixes[0], "confidence": 0.9}
        raise AssertionError(f"unexpected tag {tag}")

    return ScriptedLLM(handler)


@pytest.fixture(scope="module")
def ex():
    return LocalExecutor()


def test_wrong_answer_found_diagnosed_and_fix_verified(ex):
    llm = knapsack_llm()
    rep = run_debug(knapsack_request(), llm, ex)
    assert rep.verdict == "WRONG_ANSWER"
    assert rep.counterexample.input.startswith("1 ")  # shrunk to one item
    assert rep.fix_verified and rep.oracle_validated
    assert rep.diagnosis.bug_category == BugCategory.DP_STATE_OR_ORDER
    assert rep.tests_run > 10
    # The ReAct loop actually ran a tool before answering.
    assert llm.log.count("diagnose_step") == 2


def test_wrong_oracle_is_rejected_by_samples_then_retried(ex):
    wrong = fx.KNAPSACK_ORACLE_PY.replace("print(best)", "print(best + 1)")
    llm = knapsack_llm(oracle_answers=[wrong, fx.KNAPSACK_ORACLE_PY])
    rep = run_debug(knapsack_request(), llm, ex)
    assert rep.verdict == "WRONG_ANSWER"
    assert llm.log.count("write_oracle") == 2


def test_bad_fix_is_caught_and_sent_back(ex):
    still_buggy = fx.KNAPSACK_BUGGY_CPP  # "fix" that changes nothing
    llm = knapsack_llm(fixes=[still_buggy, fx.KNAPSACK_FIXED_CPP])
    rep = run_debug(knapsack_request(), llm, ex)
    assert rep.fix_verified
    assert llm.log.count("write_diagnosis") == 2


def test_correct_code_reports_no_bug(ex):
    rep = run_debug(knapsack_request(fx.KNAPSACK_FIXED_CPP), knapsack_llm(), ex)
    assert rep.verdict == "NO_BUG_FOUND" and rep.diagnosis is None


def test_compile_error_stops_early(ex):
    llm = knapsack_llm()
    rep = run_debug(knapsack_request("int main( {"), llm, ex)
    assert rep.verdict == "COMPILE_ERROR"
    assert llm.log == ["parse_problem"]


def test_too_slow_code_goes_to_complexity_diagnosis(ex):
    def handler(tag, req):
        if tag == "parse_problem":
            return {"input_format": "n k / array", "output_format": "count", "constraints": "n<=2e5", "max_n": 200_000}
        if tag in ("write_oracle", "write_oracle_2"):
            return {"code": fx.PAIRS_ORACLE_PY}
        if tag == "write_generator":
            return {"code": fx.PAIRS_GENERATOR_PY}
        if tag == "diagnose_step":
            return AIMessage(content="Nested loops are O(n^2).")
        if tag == "write_diagnosis":
            return {"bug_category": BugCategory.TIME_COMPLEXITY, "summary": "O(n^2)", "explanation": "nested loops",
                    "hint_1": "Can you avoid checking every pair?", "hint_2": "Use a hash map of seen values.",
                    "fixed_code": fx.PAIRS_FAST_CPP, "confidence": 0.9}
        raise AssertionError(tag)

    req = DebugRequest(problem=Problem(statement=fx.PAIRS_STATEMENT, time_limit_s=1.0,
                                       samples=[Sample(input="4 5\n1 4 2 3\n", output="2\n")]),
                       code=fx.PAIRS_SLOW_CPP, language=Language.CPP)
    rep = run_debug(req, ScriptedLLM(handler), ex)
    assert rep.verdict == "TOO_SLOW"
    assert rep.complexity.exponent > 1.6
    assert rep.fix_verified


def test_resume_from_checkpoint_after_crash(ex, tmp_path):
    """Stop a run halfway (as if the worker died), then resume it.

    Steps that finished before the stop must not run again: their results
    come from the SQLite checkpoint.
    """
    saver = SqliteSaver(sqlite3.connect(tmp_path / "ck.sqlite", check_same_thread=False))
    llm = knapsack_llm()
    graph = build_graph(llm, ex, saver)
    config = {"configurable": {"thread_id": "job-1"}}
    for _ in graph.stream({"request": knapsack_request().model_dump(mode="json")}, config,
                          stream_mode="updates", interrupt_before=["build_generator"]):
        pass
    assert graph.get_state(config).next == ("build_generator",)
    done_before = list(llm.log)
    assert "write_oracle" in done_before

    rep = run_debug(knapsack_request(), llm, ex, thread_id="job-1", checkpointer=saver)
    assert rep.verdict == "WRONG_ANSWER"
    resumed = llm.log[len(done_before):]
    assert "parse_problem" not in resumed and "write_oracle" not in resumed
    assert resumed[0] == "write_generator"


def test_failing_sample_is_reported_even_without_a_brute_force(ex):
    """If no brute force passes validation, a failing sample is still real evidence."""
    wrong = fx.KNAPSACK_ORACLE_PY.replace("print(best)", "print(-1)")
    sample_failing_code = fx.KNAPSACK_BUGGY_CPP.replace('cout << dp[W]', 'cout << dp[W] + 1')
    llm = knapsack_llm(oracle_answers=[wrong])
    rep = run_debug(knapsack_request(sample_failing_code), llm, ex)
    assert llm.log.count("write_oracle") == 3  # gave up after the attempt limit
    assert rep.verdict == "WRONG_ANSWER"
    assert rep.counterexample.input == fx.KNAPSACK_SAMPLES[0]["input"]
    assert rep.diagnosis is not None


def test_bug_is_still_reported_when_diagnosis_crashes(ex):
    base = knapsack_llm()

    def handler(tag, req):
        if tag == "write_diagnosis":
            raise RuntimeError("Error code: 429")
        return base.handler(tag, req)

    rep = run_debug(knapsack_request(), ScriptedLLM(handler), ex)
    assert rep.verdict == "WRONG_ANSWER"
    assert rep.counterexample is not None and rep.diagnosis is None
    assert "no hints this time" in rep.message and rep.errors
