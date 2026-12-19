"""The agent's state: one typed dict that every graph node reads and updates.

LangGraph saves this after every node (a checkpoint), so a run that crashes
can resume from the last finished step. Annotated fields have reducers:
instead of being overwritten, new values are appended.
"""

from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict

from langgraph.graph.message import add_messages


class DebugState(TypedDict, total=False):
    request: dict  # DebugRequest as a dict
    spec: dict  # ProblemSpec

    cache_hit: bool  # spec, oracles and generator came from the Redis cache

    sample_failure: dict | None  # Counterexample from a given sample, if any

    oracle_codes: list[str]  # 1 or 2 validated brute forces
    oracle_validated: bool  # passed every sample
    oracle_attempts: int
    oracle_feedback: str

    generator_code: str
    generator_attempts: int
    generator_feedback: str

    counterexample: dict | None
    tests_run: Annotated[int, operator.add]
    complexity: dict | None

    messages: Annotated[list, add_messages]  # ReAct transcript
    diagnose_tool_calls: int
    diagnosis: dict | None
    fix_attempts: int
    fix_verified: bool

    verdict: str
    message: str
    report: dict

    errors: Annotated[list[str], operator.add]
    timings: Annotated[list[dict[str, Any]], operator.add]
