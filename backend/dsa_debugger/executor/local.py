"""Local subprocess executor, for development and tests.

It applies OS resource limits (CPU time, memory, output file size) and a wall
clock timeout, but it is NOT a security sandbox: the program runs as your
user and can read your files. Use the Judge0 executor for untrusted code.
"""

from __future__ import annotations

import hashlib
import math
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..models import Language, RunResult, RunStatus
from .base import MAX_OUTPUT_BYTES, Executor

_CACHE_DIR = Path(tempfile.gettempdir()) / "dsa_debugger_builds"


def _limits(time_limit_s: float, memory_mb: int):
    def apply():  # runs in the child process, just before exec
        cpu = max(1, math.ceil(time_limit_s)) + 1
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
        mem = memory_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        resource.setrlimit(resource.RLIMIT_FSIZE, (16 * 1024 * 1024,) * 2)
        os.setsid()  # own process group, so a timeout kills children too

    return apply


class LocalExecutor(Executor):
    def __init__(self, workers: int | None = None, python: str | None = None):
        self.workers = workers or max(2, os.cpu_count() or 2)
        self.python = python or sys.executable
        self.cxx = shutil.which("g++") or "g++"
        self._lock = threading.Lock()
        _CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # -- build -------------------------------------------------------------
    def _build(self, language: Language, code: str) -> tuple[list[str] | None, str]:
        """Return (command, compile_error). Compiled binaries are cached by hash."""
        digest = hashlib.sha256(f"{language.value}\0{code}".encode()).hexdigest()[:20]
        if language == Language.PYTHON:
            src = _CACHE_DIR / f"{digest}.py"
            if not src.exists():
                src.write_text(code)
            return [self.python, "-I", str(src)], ""

        binary = _CACHE_DIR / f"{digest}.bin"
        with self._lock:  # avoid two threads compiling the same file
            if binary.exists():
                return [str(binary)], ""
            src = _CACHE_DIR / f"{digest}.cpp"
            src.write_text(code)
            proc = subprocess.run(
                [self.cxx, "-O2", "-std=c++17", "-pipe", "-o", str(binary), str(src)],
                capture_output=True,
                text=True,
                timeout=60,
            )
            if proc.returncode != 0:
                return None, proc.stderr[-4000:]
            return [str(binary)], ""

    # -- run ---------------------------------------------------------------
    def _run_one(self, cmd: list[str], stdin: str, tl: float, memory_mb: int, max_out: int) -> RunResult:
        start = time.perf_counter()
        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                preexec_fn=_limits(tl, memory_mb),
            )
        except OSError as exc:
            return RunResult(status=RunStatus.INTERNAL_ERROR, stderr=str(exc))
        try:
            out, err = proc.communicate(stdin.encode(), timeout=tl * 1.5 + 0.5)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, 9)
            out, err = proc.communicate()
            return RunResult(
                status=RunStatus.TIME_LIMIT,
                time_ms=(time.perf_counter() - start) * 1000,
                stdout=out[:max_out].decode(errors="replace"),
            )
        elapsed = (time.perf_counter() - start) * 1000
        stdout = out[:max_out].decode(errors="replace")
        stderr = err[-4000:].decode(errors="replace")

        if proc.returncode == 0:
            status = RunStatus.TIME_LIMIT if elapsed > tl * 1000 else RunStatus.OK
        elif proc.returncode in (-9, -24):  # SIGKILL / SIGXCPU from RLIMIT_CPU
            status = RunStatus.TIME_LIMIT
        elif "MemoryError" in stderr or "bad_alloc" in stderr:
            status = RunStatus.MEMORY_LIMIT
        else:
            status = RunStatus.RUNTIME_ERROR
        return RunResult(status=status, stdout=stdout, stderr=stderr, time_ms=elapsed)

    def run_many(
        self,
        language: Language,
        code: str,
        inputs: list[str],
        time_limit_s: float = 2.0,
        memory_mb: int = 256,
        max_output_bytes: int = MAX_OUTPUT_BYTES,
    ) -> list[RunResult]:
        cmd, compile_error = self._build(language, code)
        if cmd is None:
            return [RunResult(status=RunStatus.COMPILE_ERROR, stderr=compile_error) for _ in inputs]
        if language == Language.PYTHON:
            memory_mb = max(memory_mb, 512)  # the interpreter itself needs room
        with ThreadPoolExecutor(self.workers) as pool:
            return list(
                pool.map(lambda s: self._run_one(cmd, s, time_limit_s, memory_mb, max_output_bytes), inputs)
            )
