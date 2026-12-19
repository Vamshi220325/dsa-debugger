"""Shared data types.

Everything that crosses a boundary (API <-> worker <-> agent <-> LLM) is a
Pydantic model, so data is validated once and typed everywhere after that.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Language(str, Enum):
    CPP = "cpp"
    PYTHON = "python"


class RunStatus(str, Enum):
    OK = "OK"  # program exited with code 0 inside the limits
    COMPILE_ERROR = "COMPILE_ERROR"
    RUNTIME_ERROR = "RUNTIME_ERROR"  # non-zero exit code or crash
    TIME_LIMIT = "TIME_LIMIT"
    MEMORY_LIMIT = "MEMORY_LIMIT"
    INTERNAL_ERROR = "INTERNAL_ERROR"  # the sandbox itself failed


class RunResult(BaseModel):
    """Result of running one program on one input."""

    status: RunStatus
    stdout: str = ""
    stderr: str = ""
    time_ms: float = 0.0
    memory_kb: int | None = None


class Sample(BaseModel):
    input: str
    output: str


class Problem(BaseModel):
    statement: str
    samples: list[Sample] = Field(default_factory=list)
    time_limit_s: float = 2.0


class DebugRequest(BaseModel):
    problem: Problem
    code: str
    language: Language = Language.CPP
    reported_verdict: str | None = Field(
        default=None, description="What the judge said, e.g. WA or TLE (optional)"
    )


# ---------------------------------------------------------------------------
# Structured LLM outputs. The model must fill these exact fields; LangChain's
# with_structured_output() validates them, so we never regex-parse prose.
# ---------------------------------------------------------------------------


class ProblemSpec(BaseModel):
    """What the LLM extracts from the problem statement."""

    input_format: str = Field(description="Exact input format, line by line")
    output_format: str = Field(description="Exact output format")
    constraints: str = Field(description="All constraints, e.g. 1 <= n <= 2e5")
    max_n: int = Field(description="Largest input size n allowed by the constraints")
    multiple_answers: bool = Field(
        default=False,
        description="True if several different outputs can be correct",
    )
    float_output: bool = Field(
        default=False, description="True if the answer is a real number compared with tolerance"
    )


class GeneratedProgram(BaseModel):
    """A Python program written by the LLM (oracle or generator)."""

    code: str = Field(description="Complete Python 3 program")
    reasoning: str = Field(default="", description="One short paragraph on the approach")


class BugCategory(str, Enum):
    OFF_BY_ONE = "off_by_one"
    OVERFLOW = "integer_overflow"
    EDGE_CASE = "edge_case"
    WRONG_ALGORITHM = "wrong_algorithm"
    WRONG_GREEDY = "wrong_greedy"
    DP_STATE_OR_ORDER = "dp_state_or_order"
    UNINITIALIZED = "uninitialized_or_reset"
    INPUT_OUTPUT = "input_output_format"
    TIME_COMPLEXITY = "time_complexity"
    OTHER = "other"


class Diagnosis(BaseModel):
    """Final structured diagnosis produced by the diagnose node."""

    bug_category: BugCategory
    summary: str = Field(description="One sentence: what is wrong")
    explanation: str = Field(description="Why the code fails on the counterexample")
    hint_1: str = Field(description="Gentle nudge; must not reveal the fix")
    hint_2: str = Field(description="Points to the exact line or construct")
    fixed_code: str = Field(description="Complete corrected program in the user's language")
    confidence: float = Field(ge=0, le=1)


class BaselineAnswer(BaseModel):
    """Used only by the evaluation: what a plain "ask the LLM" approach returns."""

    has_bug: bool = Field(description="False if you believe the code is correct and fast enough")
    bug_category: BugCategory
    failing_input: str = Field(description="A complete test input on which the code fails, or empty")
    expected_output: str = Field(description="Correct output for failing_input, or empty")
    explanation: str
    fixed_code: str = Field(description="Complete corrected program in the same language, or empty")


# ---------------------------------------------------------------------------
# Final report returned to the user.
# ---------------------------------------------------------------------------


class Counterexample(BaseModel):
    input: str
    expected: str
    actual: str
    actual_status: RunStatus
    shrunk_from_size: int | None = None


class ComplexityEstimate(BaseModel):
    points: list[tuple[int, float]] = Field(description="(n, time_ms) measurements")
    exponent: float | None = Field(description="k in time ~ n^k (log-log slope)")
    label: str
    too_slow: bool
    projected_ms_at_max_n: float | None = None


class StepTiming(BaseModel):
    step: str
    ms: float


class DebugReport(BaseModel):
    verdict: str  # WRONG_ANSWER | TOO_SLOW | RUNTIME_ERROR | COMPILE_ERROR | NO_BUG_FOUND | FAILED
    message: str
    counterexample: Counterexample | None = None
    diagnosis: Diagnosis | None = None
    fix_verified: bool = False
    complexity: ComplexityEstimate | None = None
    tests_run: int = 0
    oracle_validated: bool = False
    llm_calls: int = 0
    cache_hit: bool = False
    timings: list[StepTiming] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
