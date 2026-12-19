"""The DSA Debugger agent as a LangGraph state machine.

    START
      -> parse_problem            LLM: input format, constraints, max_n
      -> run_samples              exec: does the code compile / pass the samples?
      -> build_oracle  (loop)     LLM writes brute force(s); exec validates on samples
      -> build_generator (loop)   LLM writes a random test generator; exec validates it
      -> stress                   exec only: thousands of tests + shrinking
           | bug found ----------------------------> diagnose_agent
           | no bug  -> complexity (exec only) -> too slow? -> diagnose_agent
                                               -> fine      -> report (NO_BUG_FOUND)
      diagnose_agent <-> diagnose_tools   ReAct: LLM picks inputs, tools run them
      -> write_diagnosis          LLM: structured bug type, hints, fixed code
      -> verify_fix               exec: fix must pass samples + a fresh stress test
           | fails and attempts left -> diagnose_agent (with the new failure)
      -> report -> END

Rule of the design: the LLM proposes, execution decides. Every claim in the
final report (bug exists, this input fails, the fix works, the code is too
slow) is backed by a program run, not by model confidence.
"""

from __future__ import annotations

import time
import traceback
from typing import Callable

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph

from .. import prompts
from ..compare import outputs_match
from ..complexity import probe
from ..config import settings
from ..executor.base import Executor
from ..llm import LLM
from ..models import (
    ComplexityEstimate,
    Counterexample,
    DebugReport,
    DebugRequest,
    Diagnosis,
    GeneratedProgram,
    Language,
    ProblemSpec,
    RunStatus,
)
from ..stress import check_generator, stress_test
from .state import DebugState

FLOAT_TOL = 1e-6
STATUS_TO_VERDICT = {
    RunStatus.OK: "WRONG_ANSWER",
    RunStatus.RUNTIME_ERROR: "RUNTIME_ERROR",
    RunStatus.MEMORY_LIMIT: "MEMORY_LIMIT",
    RunStatus.TIME_LIMIT: "TIME_LIMIT_ON_SMALL_INPUT",  # usually an infinite loop
    RunStatus.COMPILE_ERROR: "COMPILE_ERROR",
}


def _req(state: DebugState) -> DebugRequest:
    return DebugRequest.model_validate(state["request"])


def _tol(state: DebugState) -> float | None:
    return FLOAT_TOL if state.get("spec", {}).get("float_output") else None


def _clip(text: str, n: int = 1500) -> str:
    return text if len(text) <= n else text[:n] + f"\n... ({len(text) - n} more chars)"


def problem_key(request: DebugRequest) -> str:
    """Cache key for everything that depends only on the problem (not the code)."""
    import hashlib

    p = request.problem
    raw = p.statement.strip() + "\0" + "\0".join(s.input.strip() + "\1" + s.output.strip() for s in p.samples)
    return "artifacts:v1:" + hashlib.sha256(raw.encode()).hexdigest()


def build_graph(llm: LLM, executor: Executor, checkpointer=None, oracle_votes: int = 2, cache=None):
    """cache: optional object with get(key) -> dict | None and set(key, dict).
    It stores the validated spec, brute forces and generator per problem, so a
    second submission for the same problem skips the 4 slowest LLM calls."""
    cfg = settings

    # ---- helpers ---------------------------------------------------------
    def node(name: str):
        """Decorator: time each node and turn crashes into a FAILED report."""

        def wrap(fn: Callable[[DebugState], dict]):
            def run(state: DebugState) -> dict:
                start = time.perf_counter()
                try:
                    out = fn(state) or {}
                except Exception as exc:  # noqa: BLE001 - we report every failure
                    out = {
                        "verdict": "FAILED",
                        "message": f"Step '{name}' failed: {exc}",
                        "errors": [f"{name}: {traceback.format_exc(limit=3)}"],
                    }
                out["timings"] = [{"step": name, "ms": round((time.perf_counter() - start) * 1000, 1)}]
                return out

            run.__name__ = name
            return run

        return wrap

    def problem_text(state: DebugState) -> str:
        r = _req(state)
        parts = [f"PROBLEM STATEMENT:\n{r.problem.statement}"]
        if state.get("spec"):
            s = state["spec"]
            parts.append(
                f"INPUT FORMAT:\n{s['input_format']}\nOUTPUT FORMAT:\n{s['output_format']}\n"
                f"CONSTRAINTS:\n{s['constraints']}"
            )
        for i, smp in enumerate(r.problem.samples, 1):
            parts.append(f"SAMPLE {i} INPUT:\n{smp.input}\nSAMPLE {i} OUTPUT:\n{smp.output}")
        return "\n\n".join(parts)

    # ---- nodes -----------------------------------------------------------
    @node("parse_problem")
    def parse_problem(state: DebugState) -> dict:
        counters = {"oracle_attempts": 0, "generator_attempts": 0, "fix_attempts": 0, "diagnose_tool_calls": 0}
        if cache is not None:
            hit = cache.get(problem_key(_req(state)))
            if hit:
                return {**counters, **hit, "cache_hit": True}
        spec = llm.structured(ProblemSpec, prompts.PARSE_PROBLEM, problem_text(state), "parse_problem")
        return {**counters, "spec": spec.model_dump(mode="json"), "oracle_codes": [], "cache_hit": False}

    @node("run_samples")
    def run_samples(state: DebugState) -> dict:
        r = _req(state)
        samples = r.problem.samples
        if not samples:
            return {"sample_failure": None}
        results = executor.run_many(r.language, r.code, [s.input for s in samples], r.problem.time_limit_s)
        if results[0].status == RunStatus.COMPILE_ERROR:
            return {"verdict": "COMPILE_ERROR",
                    "message": "Your code does not compile:\n" + _clip(results[0].stderr, 3000)}
        for smp, res in zip(samples, results):
            if res.status != RunStatus.OK or not outputs_match(smp.output, res.stdout, _tol(state)):
                cx = Counterexample(input=smp.input, expected=smp.output, actual=res.stdout, actual_status=res.status)
                return {"sample_failure": cx.model_dump(mode="json"), "tests_run": len(samples)}
        return {"sample_failure": None, "tests_run": len(samples)}

    def _validate_oracle(state: DebugState, code: str) -> str | None:
        """Return None if the brute force passes every sample, else feedback."""
        r = _req(state)
        if not r.problem.samples:
            return None
        res = executor.run_many(Language.PYTHON, code, [s.input for s in r.problem.samples], time_limit_s=10)
        for i, (smp, out) in enumerate(zip(r.problem.samples, res), 1):
            if out.status != RunStatus.OK:
                return f"Sample {i}: brute force crashed ({out.status.value}): {_clip(out.stderr, 600)}"
            if not outputs_match(smp.output, out.stdout, _tol(state)):
                return f"Sample {i}: expected {smp.output.strip()!r} but brute force printed {out.stdout.strip()!r}"
        return None

    @node("build_oracle")
    def build_oracle(state: DebugState) -> dict:
        attempts = state.get("oracle_attempts", 0) + 1
        user = problem_text(state)
        if state.get("oracle_feedback"):
            user += f"\n\nYOUR PREVIOUS BRUTE FORCE WAS WRONG:\n{state['oracle_feedback']}"
        prog = llm.structured(GeneratedProgram, prompts.WRITE_ORACLE, user, "write_oracle")
        feedback = _validate_oracle(state, prog.code)
        if feedback:
            return {"oracle_attempts": attempts, "oracle_feedback": feedback, "oracle_codes": []}
        codes = [prog.code]
        if oracle_votes >= 2:
            second = llm.structured(
                GeneratedProgram, prompts.WRITE_ORACLE,
                user + "\n\n" + prompts.WRITE_ORACLE_SECOND + prog.code, "write_oracle_2",
            )
            if _validate_oracle(state, second.code) is None:
                codes.append(second.code)
        return {"oracle_attempts": attempts, "oracle_feedback": "", "oracle_codes": codes,
                "oracle_validated": bool(_req(state).problem.samples)}

    @node("build_generator")
    def build_generator(state: DebugState) -> dict:
        attempts = state.get("generator_attempts", 0) + 1
        user = problem_text(state)
        if state.get("generator_feedback"):
            user += f"\n\nYOUR PREVIOUS GENERATOR FAILED:\n{state['generator_feedback']}"
        prog = llm.structured(GeneratedProgram, prompts.WRITE_GENERATOR, user, "write_generator")
        errors = check_generator(executor, prog.code)
        if errors:
            return {"generator_attempts": attempts, "generator_feedback": _clip("\n".join(errors[:3]))}
        return {"generator_attempts": attempts, "generator_feedback": "", "generator_code": prog.code}

    @node("stress")
    def stress(state: DebugState) -> dict:
        r = _req(state)
        res = stress_test(executor, r.language, r.code, state["oracle_codes"], state["generator_code"],
                          total_tests=cfg.stress_tests, float_tol=_tol(state))
        out: dict = {"tests_run": res.tests_run}
        if res.oracle_disagreement:
            # Distrust both brute forces and rebuild them, with the evidence.
            out.update(oracle_codes=[], oracle_feedback=res.oracle_disagreement)
            return out
        if res.oracle_errors and len(res.oracle_errors) > 0.2 * max(1, res.tests_run):
            # The brute force crashes on generated tests: the generator is
            # probably producing invalid input. Rebuild the generator.
            out.update(generator_code="", generator_feedback=
                       "The reference solution crashed on your tests, so they are probably invalid:\n"
                       + _clip("\n".join(res.oracle_errors[:3])))
            return out
        candidates = [c for c in (res.counterexample, state.get("sample_failure")) if c]
        candidates = [Counterexample.model_validate(c) if isinstance(c, dict) else c for c in candidates]
        if candidates:
            best = min(candidates, key=lambda c: len(c.input))
            out["counterexample"] = best.model_dump(mode="json")
        else:
            out["counterexample"] = None
        return out

    @node("complexity")
    def complexity(state: DebugState) -> dict:
        r = _req(state)
        est = probe(executor, r.language, r.code, state["generator_code"],
                    max_n=state["spec"]["max_n"], time_limit_s=r.problem.time_limit_s)
        return {"complexity": est.model_dump(mode="json")}

    # -- ReAct diagnosis ---------------------------------------------------
    def make_tools(state: DebugState) -> list[StructuredTool]:
        r = _req(state)
        oracle = (state.get("oracle_codes") or [None])[0]

        def run_both(input: str) -> str:
            """Run the student's program and the trusted brute force on `input`."""
            if len(input) > 5000:
                return "Input too long (max 5000 chars). Use a small test."
            u = executor.run(r.language, r.code, input, time_limit_s=2)
            line = f"student: status={u.status.value} output={_clip(u.stdout, 400)!r}"
            if oracle is None:
                return line + "\n(no brute force available)"
            o = executor.run(Language.PYTHON, oracle, input, time_limit_s=10)
            verdict = "MATCH" if u.status == RunStatus.OK and outputs_match(o.stdout, u.stdout, _tol(state)) else "MISMATCH"
            return f"{line}\nbrute force: output={_clip(o.stdout, 400)!r}\n{verdict}"

        def time_student(n: int) -> str:
            """Time the student's program on a random test of size n."""
            from ..stress import generate_inputs

            if not state.get("generator_code"):
                return "No generator available."
            tests, errs = generate_inputs(executor, state["generator_code"], [(99, int(n))], exact=True)
            if not tests:
                return f"Generator failed: {errs[:1]}"
            u = executor.run(r.language, r.code, tests[0][2], time_limit_s=10)
            return f"n={n}: status={u.status.value} time={u.time_ms:.0f} ms"

        return [StructuredTool.from_function(run_both, name="run_both"),
                StructuredTool.from_function(time_student, name="time_student")]

    @node("diagnose_agent")
    def diagnose_agent(state: DebugState) -> dict:
        new_msgs = []
        if not state.get("messages"):
            r = _req(state)
            body = [problem_text(state), f"STUDENT CODE ({r.language.value}):\n{r.code}"]
            if r.reported_verdict:
                body.append(f"The judge reported: {r.reported_verdict}")
            failing = state.get("counterexample") or state.get("sample_failure")
            if failing:
                cx = Counterexample.model_validate(failing)
                body.append(
                    f"FAILING TEST (proved by execution):\nINPUT:\n{cx.input}\nEXPECTED:\n{cx.expected}\n"
                    f"STUDENT OUTPUT ({cx.actual_status.value}):\n{_clip(cx.actual, 600)}"
                )
            elif state.get("complexity"):
                est = ComplexityEstimate.model_validate(state["complexity"])
                body.append(
                    "The code is CORRECT on all random tests but TOO SLOW.\n"
                    f"Measured (n, ms): {est.points}\nEstimated: {est.label} (exponent {est.exponent}).\n"
                    f"max_n = {state['spec']['max_n']}, time limit = {r.problem.time_limit_s}s.\n"
                    "Find the slow part and how to make it fast enough."
                )
            new_msgs = [SystemMessage(prompts.DIAGNOSE_SYSTEM), HumanMessage("\n\n".join(body))]
        history = list(state.get("messages", [])) + new_msgs
        ai = llm.tool_step(history, make_tools(state), "diagnose_step")
        return {"messages": new_msgs + [ai]}

    @node("diagnose_tools")
    def diagnose_tools(state: DebugState) -> dict:
        tools = {t.name: t for t in make_tools(state)}
        last: AIMessage = state["messages"][-1]
        results = []
        for call in last.tool_calls:
            tool = tools.get(call["name"])
            try:
                text = tool.invoke(call["args"]) if tool else f"Unknown tool {call['name']}"
            except Exception as exc:  # noqa: BLE001 - tool errors go back to the model
                text = f"Tool error: {exc}"
            results.append(ToolMessage(content=str(text), tool_call_id=call["id"], name=call["name"]))
        return {"messages": results, "diagnose_tool_calls": state.get("diagnose_tool_calls", 0) + len(results)}

    @node("write_diagnosis")
    def write_diagnosis(state: DebugState) -> dict:
        d = llm.structured_from_messages(Diagnosis, state["messages"], prompts.WRITE_DIAGNOSIS, "write_diagnosis")
        return {"diagnosis": d.model_dump(mode="json")}

    @node("verify_fix")
    def verify_fix(state: DebugState) -> dict:
        r = _req(state)
        fixed = state["diagnosis"]["fixed_code"]
        attempts = state.get("fix_attempts", 0) + 1
        problem: str | None = None

        if r.problem.samples:
            res = executor.run_many(r.language, fixed, [s.input for s in r.problem.samples], r.problem.time_limit_s)
            if res[0].status == RunStatus.COMPILE_ERROR:
                problem = "Your fixed code does not compile:\n" + _clip(res[0].stderr, 800)
            else:
                for i, (s, o) in enumerate(zip(r.problem.samples, res), 1):
                    if o.status != RunStatus.OK or not outputs_match(s.output, o.stdout, _tol(state)):
                        problem = f"Your fixed code fails sample {i}: expected {s.output.strip()!r}, got {o.stdout.strip()!r}"
                        break
        if problem is None and state.get("oracle_codes") and state.get("generator_code"):
            st = stress_test(executor, r.language, fixed, state["oracle_codes"], state["generator_code"],
                             total_tests=cfg.stress_tests, float_tol=_tol(state), seed_base=55_555)
            if st.counterexample:
                c = st.counterexample
                problem = f"Your fixed code still fails.\nINPUT:\n{c.input}\nEXPECTED:\n{c.expected}\nGOT:\n{c.actual}"
        if problem is None and state.get("complexity") and state["complexity"].get("too_slow"):
            est = probe(executor, r.language, fixed, state["generator_code"],
                        max_n=state["spec"]["max_n"], time_limit_s=r.problem.time_limit_s)
            if est.too_slow:
                problem = f"Your fixed code is still too slow: {est.label}, measured {est.points}"

        if problem is None:
            return {"fix_verified": True, "fix_attempts": attempts}
        return {"fix_verified": False, "fix_attempts": attempts, "diagnose_tool_calls": 0,
                "messages": [HumanMessage(f"VERIFICATION FAILED. {problem}\nInvestigate again and correct the fix.")]}

    @node("report")
    def report(state: DebugState) -> dict:
        verdict = state.get("verdict")
        message = state.get("message", "")
        # A failing sample is real evidence even when no brute force could be built.
        cx = state.get("counterexample") or state.get("sample_failure")
        cplx = state.get("complexity")
        from_sample = bool(cx) and not state.get("counterexample")
        # A crash in a later step (e.g. the LLM diagnosis hit a rate limit) must not
        # hide a bug that execution already proved: keep the bug verdict, add a note.
        late_failure = ""
        if verdict == "FAILED" and cx and state.get("errors"):
            late_failure = message
            verdict = None
        if not verdict:
            if cx:
                verdict = STATUS_TO_VERDICT.get(RunStatus(cx["actual_status"]), "WRONG_ANSWER")
                message = ("Your program fails one of the sample tests." if from_sample else
                           "Found an input where your program is wrong (checked against a brute force).")
                if late_failure:
                    message += (f" The AI explanation could not be produced ({late_failure.split(': ', 1)[-1][:160]}),"
                                " so there are no hints this time. Run it again to get them.")
            elif cplx and cplx.get("too_slow"):
                verdict = "TOO_SLOW"
                message = f"Your program gives correct answers but is too slow: {cplx['label']}."
            elif state.get("generator_code") and state.get("oracle_codes"):
                verdict = "NO_BUG_FOUND"
                message = (f"No wrong answer in {state.get('tests_run', 0)} random tests and the speed looks fine. "
                           "Check special cases the statement mentions, or a checker-style problem.")
            else:
                verdict = "FAILED"
                message = "Could not build a trusted brute force or a valid test generator."
        if state.get("diagnosis") and not state.get("fix_verified"):
            message += " Note: the suggested fix did NOT pass verification; treat it as a hint."
        rep = DebugReport(
            verdict=verdict, message=message,
            counterexample=cx, diagnosis=state.get("diagnosis"),
            fix_verified=bool(state.get("fix_verified")), complexity=cplx,
            tests_run=state.get("tests_run", 0), oracle_validated=bool(state.get("oracle_validated")),
            llm_calls=llm.calls, cache_hit=bool(state.get("cache_hit")), timings=state.get("timings", []), errors=state.get("errors", []),
        )
        if (cache is not None and not state.get("cache_hit") and state.get("oracle_codes")
                and state.get("generator_code") and verdict != "FAILED"):
            cache.set(problem_key(_req(state)), {
                "spec": state["spec"], "oracle_codes": state["oracle_codes"],
                "generator_code": state["generator_code"], "oracle_validated": bool(state.get("oracle_validated")),
            })
        return {"report": rep.model_dump(mode="json"), "verdict": verdict}

    # ---- routing ---------------------------------------------------------
    def failed(state: DebugState) -> bool:
        return state.get("verdict") in ("FAILED", "COMPILE_ERROR")

    def after_samples(state: DebugState) -> str:
        if failed(state):
            return "report"
        if state.get("oracle_codes") and state.get("generator_code"):
            return "stress"  # cache hit: brute forces and generator already validated
        return "build_oracle"

    def after_oracle(state: DebugState) -> str:
        if failed(state):
            return "report"
        if state.get("oracle_codes"):
            return "stress" if state.get("generator_code") else "build_generator"
        if state["oracle_attempts"] < cfg.max_oracle_attempts:
            return "build_oracle"
        # No trusted brute force. A failing sample is still real evidence.
        return "diagnose_agent" if state.get("sample_failure") else "report"

    def after_generator(state: DebugState) -> str:
        if failed(state):
            return "report"
        if state.get("generator_code"):
            return "stress"
        if state["generator_attempts"] < cfg.max_generator_attempts:
            return "build_generator"
        return "diagnose_agent" if state.get("sample_failure") else "report"

    def after_stress(state: DebugState) -> str:
        if failed(state):
            return "report"
        if not state.get("oracle_codes"):  # oracles disagreed
            return "build_oracle" if state["oracle_attempts"] < cfg.max_oracle_attempts else "report"
        if not state.get("generator_code"):  # tests were invalid
            return "build_generator" if state["generator_attempts"] < cfg.max_generator_attempts else "report"
        return "diagnose_agent" if state.get("counterexample") else "complexity"

    def after_complexity(state: DebugState) -> str:
        if failed(state):
            return "report"
        return "diagnose_agent" if state["complexity"]["too_slow"] else "report"

    def after_agent(state: DebugState) -> str:
        if failed(state):
            return "report"
        last = state["messages"][-1]
        if getattr(last, "tool_calls", None) and state.get("diagnose_tool_calls", 0) < cfg.max_diagnose_tool_calls:
            return "diagnose_tools"
        return "write_diagnosis"

    def after_diagnosis(state: DebugState) -> str:
        return "report" if failed(state) else "verify_fix"

    def after_verify(state: DebugState) -> str:
        if failed(state) or state.get("fix_verified"):
            return "report"
        return "diagnose_agent" if state["fix_attempts"] < cfg.max_fix_attempts else "report"

    g = StateGraph(DebugState)
    for fn in (parse_problem, run_samples, build_oracle, build_generator, stress, complexity,
               diagnose_agent, diagnose_tools, write_diagnosis, verify_fix, report):
        g.add_node(fn.__name__, fn)
    g.add_edge(START, "parse_problem")
    g.add_conditional_edges("parse_problem", lambda s: "report" if failed(s) else "run_samples")
    g.add_conditional_edges("run_samples", after_samples)
    g.add_conditional_edges("build_oracle", after_oracle)
    g.add_conditional_edges("build_generator", after_generator)
    g.add_conditional_edges("stress", after_stress)
    g.add_conditional_edges("complexity", after_complexity)
    g.add_conditional_edges("diagnose_agent", after_agent)
    g.add_edge("diagnose_tools", "diagnose_agent")
    g.add_conditional_edges("write_diagnosis", after_diagnosis)
    g.add_conditional_edges("verify_fix", after_verify)
    g.add_edge("report", END)
    return g.compile(checkpointer=checkpointer)


def run_debug(
    request: DebugRequest,
    llm: LLM,
    executor: Executor,
    thread_id: str = "default",
    checkpointer=None,
    on_step: Callable[[str], None] | None = None,
    cache=None,
) -> DebugReport:
    """Run (or resume) one debugging job and return the final report."""
    if checkpointer is None:
        from langgraph.checkpoint.memory import InMemorySaver

        checkpointer = InMemorySaver()
    graph = build_graph(llm, executor, checkpointer, cache=cache)
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": 60}
    inputs: dict | None = {"request": request.model_dump(mode="json")}
    snap = graph.get_state(config)
    if snap and snap.values.get("request") and snap.next:
        inputs = None  # an unfinished run exists: resume from its last checkpoint
    for update in graph.stream(inputs, config, stream_mode="updates"):
        if on_step:
            for step in update:
                on_step(step)
    final = graph.get_state(config).values
    return DebugReport.model_validate(final["report"])
