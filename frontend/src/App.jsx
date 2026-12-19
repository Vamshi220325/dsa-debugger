import { useEffect, useRef, useState } from "react";
import { EXAMPLE } from "./example.js";

const STEP_LABELS = {
  parse_problem: "Reading the problem",
  run_samples: "Running your code on the samples",
  build_oracle: "Writing and checking a brute-force solution",
  build_generator: "Writing a random test generator",
  stress: "Stress testing and shrinking",
  complexity: "Measuring time complexity",
  diagnose_agent: "Investigating the bug",
  diagnose_tools: "Running experiments",
  write_diagnosis: "Writing the diagnosis",
  verify_fix: "Verifying the fix",
  report: "Done",
};

const VERDICT_STYLE = {
  WRONG_ANSWER: ["Wrong answer", "bg-red-100 text-red-800"],
  RUNTIME_ERROR: ["Runtime error", "bg-red-100 text-red-800"],
  MEMORY_LIMIT: ["Memory limit", "bg-red-100 text-red-800"],
  TIME_LIMIT_ON_SMALL_INPUT: ["Hangs on a small input", "bg-red-100 text-red-800"],
  TOO_SLOW: ["Too slow", "bg-amber-100 text-amber-800"],
  COMPILE_ERROR: ["Compile error", "bg-red-100 text-red-800"],
  NO_BUG_FOUND: ["No bug found", "bg-emerald-100 text-emerald-800"],
  FAILED: ["Could not finish", "bg-slate-200 text-slate-700"],
};

const clientId = (() => {
  let id = localStorage.getItem("dsa-client-id");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("dsa-client-id", id);
  }
  return id;
})();

function Field({ label, children }) {
  return (
    <label className="block">
      <span className="text-sm font-medium text-slate-700">{label}</span>
      <div className="mt-1">{children}</div>
    </label>
  );
}

const box = "w-full rounded-md border border-slate-300 bg-white p-2 text-sm focus:border-indigo-500 focus:outline-none";

function Block({ title, children, tone = "" }) {
  return (
    <div>
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{title}</div>
      <pre className={`mt-1 max-h-48 overflow-auto rounded-md border p-2 text-sm ${tone || "border-slate-200 bg-slate-50"}`}>
        {children}
      </pre>
    </div>
  );
}

function Progress({ steps, status }) {
  const seen = [];
  for (const s of steps) if (seen[seen.length - 1] !== s) seen.push(s);
  return (
    <ol className="space-y-1 text-sm">
      {seen.map((s, i) => {
        const last = i === seen.length - 1 && status !== "done";
        return (
          <li key={i} className="flex items-center gap-2">
            <span className={last ? "animate-pulse text-indigo-600" : "text-emerald-600"}>{last ? "●" : "✓"}</span>
            <span className={last ? "font-medium" : "text-slate-600"}>{STEP_LABELS[s] || s}</span>
          </li>
        );
      })}
      {status === "queued" && <li className="text-slate-500">Waiting for a worker…</li>}
    </ol>
  );
}

function Report({ report }) {
  const [hints, setHints] = useState(0);
  const [label, style] = VERDICT_STYLE[report.verdict] || [report.verdict, "bg-slate-200"];
  const cx = report.counterexample;
  const d = report.diagnosis;
  const cp = report.complexity;
  const seconds = report.timings.reduce((a, t) => a + t.ms, 0) / 1000;

  return (
    <div className="space-y-5">
      <div>
        <span className={`rounded-full px-3 py-1 text-sm font-semibold ${style}`}>{label}</span>
        <p className="mt-2 text-slate-700">{report.message}</p>
      </div>

      {cx && (
        <div className="space-y-2">
          <h3 className="font-semibold">
            Smallest failing input
            {cx.shrunk_from_size && (
              <span className="ml-2 text-xs font-normal text-slate-500">shrunk from size {cx.shrunk_from_size}</span>
            )}
          </h3>
          <Block title="Input">{cx.input}</Block>
          <div className="grid grid-cols-2 gap-3">
            <Block title="Expected" tone="border-emerald-200 bg-emerald-50">{cx.expected || " "}</Block>
            <Block title={`Your output (${cx.actual_status})`} tone="border-red-200 bg-red-50">
              {cx.actual || "(empty)"}
            </Block>
          </div>
        </div>
      )}

      {cp && (
        <div>
          <h3 className="font-semibold">Speed: {cp.label}</h3>
          <table className="mt-1 text-sm">
            <tbody>
              {cp.points.map(([n, ms]) => (
                <tr key={n}>
                  <td className="pr-4 text-slate-500">n = {n.toLocaleString()}</td>
                  <td>
                    <div className="flex items-center gap-2">
                      <div className="h-2 rounded bg-amber-400" style={{ width: `${Math.max(4, Math.min(200, ms / 15))}px` }} />
                      {ms.toFixed(0)} ms
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {cp.projected_ms_at_max_n && (
            <p className="mt-1 text-sm text-slate-600">
              Projected at max n: {(cp.projected_ms_at_max_n / 1000).toFixed(1)} s (exponent {cp.exponent})
            </p>
          )}
        </div>
      )}

      {d && (
        <div className="space-y-3">
          <h3 className="font-semibold">
            {d.summary}
            <span className="ml-2 rounded bg-slate-200 px-2 py-0.5 text-xs font-normal">{d.bug_category}</span>
          </h3>
          {hints >= 1 && <p className="rounded-md bg-indigo-50 p-3 text-sm"><b>Hint 1:</b> {d.hint_1}</p>}
          {hints >= 2 && <p className="rounded-md bg-indigo-50 p-3 text-sm"><b>Hint 2:</b> {d.hint_2}</p>}
          {hints >= 3 && (
            <>
              <p className="text-sm text-slate-700">{d.explanation}</p>
              <Block
                title={report.fix_verified ? "Fixed code (verified by stress test)" : "Suggested fix (NOT verified)"}
                tone={report.fix_verified ? "border-emerald-200 bg-white" : "border-amber-300 bg-amber-50"}
              >
                {d.fixed_code}
              </Block>
            </>
          )}
          {hints < 3 && (
            <button onClick={() => setHints(hints + 1)}
              className="rounded-md border border-indigo-300 px-3 py-1.5 text-sm text-indigo-700 hover:bg-indigo-50">
              {["Show hint 1", "Show hint 2", "Show the fix"][hints]}
            </button>
          )}
        </div>
      )}

      <p className="border-t pt-3 text-xs text-slate-500">
        {report.tests_run} tests run · {report.llm_calls} LLM calls · {seconds.toFixed(1)} s
        {report.cache_hit && " · problem cache hit"}
        {report.oracle_validated && " · brute force checked on samples"}
      </p>
    </div>
  );
}

export default function App() {
  const [statement, setStatement] = useState("");
  const [samples, setSamples] = useState([{ input: "", output: "" }]);
  const [language, setLanguage] = useState("cpp");
  const [timeLimit, setTimeLimit] = useState(2);
  const [code, setCode] = useState("");
  const [job, setJob] = useState(null);
  const [error, setError] = useState("");
  const timer = useRef(null);

  const loadExample = () => {
    setStatement(EXAMPLE.statement);
    setSamples(EXAMPLE.samples);
    setLanguage(EXAMPLE.language);
    setTimeLimit(EXAMPLE.timeLimit);
    setCode(EXAMPLE.code);
  };

  useEffect(() => () => clearInterval(timer.current), []);

  const poll = (id) => {
    clearInterval(timer.current);
    timer.current = setInterval(async () => {
      const r = await fetch(`/api/jobs/${id}`);
      if (!r.ok) return;
      const j = await r.json();
      setJob(j);
      if (j.status === "done" || j.status === "failed") clearInterval(timer.current);
    }, 1500);
  };

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setJob(null);
    const body = {
      problem: { statement, samples: samples.filter((s) => s.input.trim()), time_limit_s: Number(timeLimit) },
      code,
      language,
    };
    const r = await fetch("/api/debug", {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-client-id": clientId },
      body: JSON.stringify(body),
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      setError(typeof data.detail === "string" ? data.detail : `Request failed (${r.status})`);
      return;
    }
    setJob({ id: data.job_id, status: "queued", progress: [] });
    poll(data.job_id);
  };

  const setSample = (i, key, value) => setSamples(samples.map((s, j) => (j === i ? { ...s, [key]: value } : s)));
  const busy = job && (job.status === "queued" || job.status === "running");

  return (
    <div className="mx-auto max-w-7xl p-6">
      <header className="mb-6 flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold">DSA Debugger</h1>
          <p className="text-slate-600">
            Finds the input where your solution fails, proves it by running code, and explains why.
          </p>
        </div>
        <button onClick={loadExample} className="text-sm text-indigo-700 underline">Load example</button>
      </header>

      <div className="grid gap-6 lg:grid-cols-2">
        <form onSubmit={submit} className="space-y-4 rounded-xl border bg-white p-5 shadow-sm">
          <Field label="Problem statement (with input format and constraints)">
            <textarea className={box} rows={7} value={statement} onChange={(e) => setStatement(e.target.value)} required />
          </Field>

          <div className="space-y-2">
            <span className="text-sm font-medium text-slate-700">Sample tests</span>
            {samples.map((s, i) => (
              <div key={i} className="grid grid-cols-2 gap-2">
                <textarea className={box} rows={3} placeholder={`Input ${i + 1}`} value={s.input}
                  onChange={(e) => setSample(i, "input", e.target.value)} />
                <textarea className={box} rows={3} placeholder={`Output ${i + 1}`} value={s.output}
                  onChange={(e) => setSample(i, "output", e.target.value)} />
              </div>
            ))}
            <button type="button" className="text-sm text-indigo-700"
              onClick={() => setSamples([...samples, { input: "", output: "" }])}>+ Add sample</button>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <Field label="Language">
              <select className={box} value={language} onChange={(e) => setLanguage(e.target.value)}>
                <option value="cpp">C++17</option>
                <option value="python">Python 3</option>
              </select>
            </Field>
            <Field label="Time limit (seconds)">
              <input type="number" min="0.5" max="10" step="0.5" className={box} value={timeLimit}
                onChange={(e) => setTimeLimit(e.target.value)} />
            </Field>
          </div>

          <Field label="Your code">
            <textarea className={box} rows={14} value={code} onChange={(e) => setCode(e.target.value)}
              spellCheck={false} required />
          </Field>

          <button disabled={busy}
            className="w-full rounded-md bg-indigo-600 py-2.5 font-semibold text-white hover:bg-indigo-700 disabled:opacity-50">
            {busy ? "Debugging…" : "Debug my code"}
          </button>
          {error && <p className="text-sm text-red-700">{error}</p>}
        </form>

        <section className="rounded-xl border bg-white p-5 shadow-sm">
          {!job && <p className="text-slate-500">Results appear here. Try “Load example”, then “Debug my code”.</p>}
          {job && job.status !== "done" && (
            <>
              <h2 className="mb-3 font-semibold">Working…</h2>
              <Progress steps={job.progress || []} status={job.status} />
              {job.status === "failed" && (
                <p className="mt-3 text-sm text-red-700">The job failed: {(job.error || "").split("\n").slice(-2).join(" ")}</p>
              )}
            </>
          )}
          {job && job.status === "done" && job.report && <Report report={job.report} />}
        </section>
      </div>
    </div>
  );
}
