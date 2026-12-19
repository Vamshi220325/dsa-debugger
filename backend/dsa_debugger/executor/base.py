"""The execution interface.

The agent never runs code directly. It calls an Executor, so the sandbox
(Judge0 in production, a local subprocess runner in development and tests)
can be swapped without touching agent logic.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Language, RunResult

MAX_OUTPUT_BYTES = 64 * 1024
GENERATOR_OUTPUT_BYTES = 32 * 1024 * 1024


class Executor(ABC):
    @abstractmethod
    def run_many(
        self,
        language: Language,
        code: str,
        inputs: list[str],
        time_limit_s: float = 2.0,
        memory_mb: int = 256,
        max_output_bytes: int = MAX_OUTPUT_BYTES,
    ) -> list[RunResult]:
        """Run one program on many inputs. Compiles once when possible.

        Returns one RunResult per input, in the same order. stdout is cut at
        max_output_bytes (raise it for generators, whose output is a test).
        """

    def run(
        self,
        language: Language,
        code: str,
        stdin: str,
        time_limit_s: float = 2.0,
        memory_mb: int = 256,
    ) -> RunResult:
        return self.run_many(language, code, [stdin], time_limit_s, memory_mb)[0]


def get_executor(name: str | None = None) -> Executor:
    from ..config import settings

    name = name or settings.executor
    if name == "judge0":
        from .judge0 import Judge0Executor

        return Judge0Executor(settings.judge0_url)
    if name == "local":
        from .local import LocalExecutor

        return LocalExecutor()
    raise ValueError(f"Unknown executor {name!r} (use 'judge0' or 'local')")
