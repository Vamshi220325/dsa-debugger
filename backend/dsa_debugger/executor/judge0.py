"""Judge0 executor: sandboxed execution (isolate) for untrusted code.

Speed trick ("bundling"): Judge0 normally compiles and runs one program per
submission. A stress test needs the SAME program on hundreds of inputs, so we
use Judge0's "Multi-file program" language: we upload a zip containing the
source, all the inputs, and two shell scripts. `compile` builds the program
once; `run` loops over the inputs with a per-test `timeout` and prints each
result in a small framed format we parse back. One submission = up to
CHUNK tests, instead of one compile per test. The script stops itself before Judge0's wall-time
limit; tests it did not reach are sent again in a new submission.
"""

from __future__ import annotations

import base64
import io
import math
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

import httpx

from ..models import Language, RunResult, RunStatus
from .base import MAX_OUTPUT_BYTES, Executor

MULTI_FILE_LANGUAGE_ID = 89
GXX = "/usr/local/gcc-9.2.0/bin/g++"
PY = "/usr/local/python-3.8.1/bin/python3"
WALL_BUDGET_S = 40  # per bundled submission, must stay below MAX_WALL_TIME_LIMIT
MAX_BUNDLE_BYTES = 6 * 1024 * 1024
MAX_CHUNK = 200

COMPILE_SCRIPTS = {
    Language.CPP: f"{GXX} -O2 -std=c++17 -pipe -o prog main.cpp\n",
    Language.PYTHON: f"{PY} -m py_compile main.py\n",
}
RUN_CMDS = {Language.CPP: "./prog", Language.PYTHON: f"{PY} main.py"}

RUN_TEMPLATE = """\
ulimit -v {mem_kb} 2>/dev/null
ulimit -f 16384 2>/dev/null
start=$(date +%s)
for i in $(seq 0 {last}); do
  # Stop before Judge0's wall limit; the client resubmits the tests not reached.
  [ $(( $(date +%s) - start )) -ge {budget} ] && break
  s=$(date +%s%N)
  timeout -s KILL {tl} {cmd} < in/$i.txt > out.txt 2> err.txt
  rc=$?
  e=$(date +%s%N)
  echo "@@T $i $rc $(( (e - s) / 1000000 ))"
  head -c {max_out} out.txt | base64 -w0; echo
  head -c 2000 err.txt | base64 -w0; echo
done
"""


class Judge0Executor(Executor):
    def __init__(self, url: str, poll_interval_s: float = 0.5, parallel: int = 4):
        self.url = url.rstrip("/")
        self.poll_interval_s = poll_interval_s
        self.parallel = parallel
        self.client = httpx.Client(timeout=30)

    # -- bundle ------------------------------------------------------------
    def _bundle(self, language: Language, code: str, inputs: list[str], tl: float, memory_mb: int, max_out: int) -> str:
        src_name = "main.cpp" if language == Language.CPP else "main.py"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(src_name, code)
            zf.writestr("compile", COMPILE_SCRIPTS[language])
            zf.writestr(
                "run",
                RUN_TEMPLATE.format(
                    mem_kb=memory_mb * 1024,
                    last=len(inputs) - 1,
                    tl=f"{tl:.2f}",
                    cmd=RUN_CMDS[language],
                    max_out=max_out,
                    budget=WALL_BUDGET_S,
                ),
            )
            for i, text in enumerate(inputs):
                zf.writestr(f"in/{i}.txt", text)
        return base64.b64encode(buf.getvalue()).decode()

    def _submit_and_wait(self, payload: dict) -> dict:
        resp = self.client.post(f"{self.url}/submissions?base64_encoded=true", json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"Judge0 rejected submission: {resp.status_code} {resp.text[:300]}")
        token = resp.json()["token"]
        deadline = time.monotonic() + WALL_BUDGET_S + 60
        while time.monotonic() < deadline:
            r = self.client.get(
                f"{self.url}/submissions/{token}?base64_encoded=true"
                "&fields=status,stdout,stderr,compile_output,message,time"
            )
            r.raise_for_status()
            data = r.json()
            if data["status"]["id"] > 2:  # 1 = In Queue, 2 = Processing
                return data
            time.sleep(self.poll_interval_s)
        raise TimeoutError(f"Judge0 submission {token} did not finish")

    @staticmethod
    def _b64(text: str | None) -> str:
        return base64.b64decode(text).decode(errors="replace") if text else ""

    def _parse(self, stdout: str, n: int, tl: float) -> list[RunResult | None]:
        results: list[RunResult | None] = [None] * n
        lines = stdout.split("\n")
        i = 0
        while i < len(lines):
            if not lines[i].startswith("@@T "):
                i += 1
                continue
            _, idx, rc, ms = lines[i].split()
            out = self._b64(lines[i + 1]) if i + 1 < len(lines) else ""
            err = self._b64(lines[i + 2]) if i + 2 < len(lines) else ""
            rc_i, ms_f = int(rc), float(ms)
            if rc_i == 0:
                status = RunStatus.OK
            elif rc_i in (124, 137) and ms_f >= tl * 1000 * 0.9:
                status = RunStatus.TIME_LIMIT
            elif "bad_alloc" in err or "MemoryError" in err:
                status = RunStatus.MEMORY_LIMIT
            else:
                status = RunStatus.RUNTIME_ERROR
            results[int(idx)] = RunResult(status=status, stdout=out, stderr=err, time_ms=ms_f)
            i += 3
        return results  # None = not reached before the time budget

    def _run_chunk(self, language: Language, code: str, inputs: list[str], tl: float, memory_mb: int, max_out: int) -> list[RunResult]:
        results = self._run_chunk_once(language, code, inputs, tl, memory_mb, max_out)
        missing = [i for i, r in enumerate(results) if r is None]
        if missing and len(missing) < len(inputs):  # progress was made: resubmit the rest
            rest = self._run_chunk(language, code, [inputs[i] for i in missing], tl, memory_mb, max_out)
            for i, r in zip(missing, rest):
                results[i] = r
        return [
            r or RunResult(status=RunStatus.INTERNAL_ERROR, stderr="no result (sandbox stopped early)")
            for r in results
        ]

    def _run_chunk_once(self, language: Language, code: str, inputs: list[str], tl: float, memory_mb: int, max_out: int) -> list[RunResult | None]:
        payload = {
            "language_id": MULTI_FILE_LANGUAGE_ID,
            "additional_files": self._bundle(language, code, inputs, tl, memory_mb, max_out),
            "cpu_time_limit": 60,
            "wall_time_limit": WALL_BUDGET_S + 20,
            "memory_limit": 512_000,  # whole bundle; per-test memory is set by ulimit -v
            "max_processes_and_or_threads": 64,
        }
        data = self._submit_and_wait(payload)
        status_id = data["status"]["id"]
        if status_id == 6:  # Compilation Error
            err = self._b64(data.get("compile_output"))
            return [RunResult(status=RunStatus.COMPILE_ERROR, stderr=err[-4000:]) for _ in inputs]
        return self._parse(self._b64(data.get("stdout")), len(inputs), tl)

    def run_many(
        self,
        language: Language,
        code: str,
        inputs: list[str],
        time_limit_s: float = 2.0,
        memory_mb: int = 256,
        max_output_bytes: int = MAX_OUTPUT_BYTES,
    ) -> list[RunResult]:
        if not inputs:
            return []
        # Spread tests over the parallel workers; the run script itself stops
        # at the wall budget, so a chunk of slow tests is safe.
        per_chunk = min(MAX_CHUNK, max(10, math.ceil(len(inputs) / self.parallel)))
        chunks: list[list[str]] = []
        cur: list[str] = []
        size = 0
        for text in inputs:
            if cur and (len(cur) >= per_chunk or size + len(text) > MAX_BUNDLE_BYTES):
                chunks.append(cur)
                cur, size = [], 0
            cur.append(text)
            size += len(text)
        chunks.append(cur)
        with ThreadPoolExecutor(self.parallel) as pool:
            parts = pool.map(
                lambda c: self._run_chunk(language, code, c, time_limit_s, memory_mb, max_output_bytes), chunks
            )
            return [r for part in parts for r in part]
