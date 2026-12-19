"""Tests for the deterministic (non-LLM) core: executor, compare, stress, complexity."""

import pytest

from dsa_debugger.compare import outputs_match
from dsa_debugger.complexity import fit_exponent, probe
from dsa_debugger.executor.local import LocalExecutor
from dsa_debugger.models import Language, RunStatus
from dsa_debugger.stress import check_generator, stress_test

from . import fixtures as fx


@pytest.fixture(scope="module")
def ex():
    return LocalExecutor()


def test_compare_rules():
    assert outputs_match("1 2\n3\n", "1   2 3")
    assert not outputs_match("1 2", "1 3")
    assert outputs_match("0.3333333", "0.33333334", float_tol=1e-6)
    assert not outputs_match("0.33", "0.34", float_tol=1e-6)
    assert outputs_match("YES", "yes")


def test_executor_statuses(ex):
    assert ex.run(Language.PYTHON, "print(input()[::-1])", "abc\n").stdout.strip() == "cba"
    assert ex.run(Language.CPP, "int main(){return y;}", "").status == RunStatus.COMPILE_ERROR
    assert ex.run(Language.PYTHON, "raise SystemExit(3)", "").status == RunStatus.RUNTIME_ERROR
    assert ex.run(Language.PYTHON, "while True: pass", "", time_limit_s=0.5).status == RunStatus.TIME_LIMIT


def test_generator_check(ex):
    assert check_generator(ex, fx.KNAPSACK_GENERATOR_PY) == []
    bad = "import random\nprint(random.random())"  # ignores the seed
    assert check_generator(ex, bad)


def test_stress_finds_and_shrinks_knapsack_bug(ex):
    r = stress_test(ex, Language.CPP, fx.KNAPSACK_BUGGY_CPP, [fx.KNAPSACK_ORACLE_PY], fx.KNAPSACK_GENERATOR_PY, total_tests=80)
    assert r.counterexample is not None
    first_line = r.counterexample.input.split("\n")[0]
    assert first_line.split()[0] == "1"  # shrunk to a single item: the reused-item bug
    assert int(r.counterexample.actual) > int(r.counterexample.expected)


def test_stress_passes_fixed_code(ex):
    r = stress_test(ex, Language.CPP, fx.KNAPSACK_FIXED_CPP, [fx.KNAPSACK_ORACLE_PY], fx.KNAPSACK_GENERATOR_PY, total_tests=80)
    assert r.counterexample is None and r.tests_run >= 80


def test_two_oracles_disagreeing_are_reported(ex):
    wrong_oracle = fx.KNAPSACK_ORACLE_PY.replace("print(best)", "print(best + (1 if n > 2 else 0))")
    r = stress_test(ex, Language.CPP, fx.KNAPSACK_FIXED_CPP, [fx.KNAPSACK_ORACLE_PY, wrong_oracle], fx.KNAPSACK_GENERATOR_PY, total_tests=80)
    assert r.oracle_disagreement is not None


def test_fit_exponent():
    assert abs(fit_exponent([(1000, 10), (2000, 40), (4000, 160)]) - 2) < 0.01
    assert fit_exponent([(10, 1), (20, 1)]) is None  # below the noise floor


def test_complexity_probe_flags_quadratic(ex):
    slow = probe(ex, Language.CPP, fx.PAIRS_SLOW_CPP, fx.PAIRS_GENERATOR_PY, max_n=200_000, time_limit_s=1.0)
    fast = probe(ex, Language.CPP, fx.PAIRS_FAST_CPP, fx.PAIRS_GENERATOR_PY, max_n=200_000, time_limit_s=1.0)
    assert slow.too_slow and slow.exponent and slow.exponent > 1.6
    assert not fast.too_slow


def test_large_generated_inputs_are_not_truncated(ex):
    """Regression: generator output was once cut at 64 KB, so big tests were silently broken."""
    from dsa_debugger.stress import generate_inputs

    tests, errors = generate_inputs(ex, fx.PAIRS_GENERATOR_PY, [(1, 200_000)], exact=True)
    assert not errors
    nums = tests[0][2].split("\n")[1].split()
    assert len(nums) == 200_000


def test_flatten_tool_history():
    from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
    from dsa_debugger.llm import flatten_tool_history

    msgs = [
        SystemMessage("sys"),
        HumanMessage("debug this"),
        AIMessage(content="", tool_calls=[
            {"name": "run_code", "args": {"input": "1"}, "id": "a"},
            {"name": "run_oracle", "args": {"input": "1"}, "id": "b"},
        ]),
        ToolMessage(content="2", tool_call_id="a", name="run_code"),
        ToolMessage(content="3", tool_call_id="b", name="run_oracle"),
    ]
    out = flatten_tool_history(msgs)
    assert [type(m).__name__ for m in out] == ["SystemMessage", "HumanMessage", "AIMessage", "HumanMessage"]
    assert not out[2].tool_calls and "run_oracle" in out[2].content
    assert "Result of tool run_code" in out[3].content and "Result of tool run_oracle" in out[3].content


def test_rate_limit_backoff():
    import httpx
    import openai
    import pytest
    from dsa_debugger.llm import with_backoff

    def err(msg):
        resp = httpx.Response(429, request=httpx.Request("POST", "http://x"))
        return openai.RateLimitError(msg, response=resp, body={"details": [{"retryDelay": "7s"}]})

    calls, slept = [], []

    def flaky():
        calls.append(1)
        if len(calls) < 3:
            raise err("Resource exhausted")
        return "ok"

    assert with_backoff(flaky, "t", sleep=slept.append) == "ok"
    assert slept == [8.0, 8.0]  # used the provider's retryDelay (+1s)

    def daily():
        raise err("Quota exceeded: GenerateRequestsPerDayPerProjectPerModel")

    with pytest.raises(RuntimeError, match="daily"):
        with_backoff(daily, "t", sleep=slept.append)
