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

// [label, banner classes, dot classes, icon]
const RED = ["from-rose-50 to-white border-rose-200 text-rose-900", "bg-rose-500", "✕"];
const VERDICT_STYLE = {
  WRONG_ANSWER: ["Wrong answer", ...RED],
  RUNTIME_ERROR: ["Runtime error", ...RED],
  MEMORY_LIMIT: ["Memory limit exceeded", ...RED],
  TIME_LIMIT_ON_SMALL_INPUT: ["Hangs on a small input", ...RED],
  TOO_SLOW: ["Too slow", "from-amber-50 to-white border-amber-200 text-amber-900", "bg-amber-500", "⏱"],
  COMPILE_ERROR: ["Compile error", ...RED],
  NO_BUG_FOUND: ["No bug found", "from-emerald-50 to-white border-emerald-200 text-emerald-900", "bg-emerald-500", "✓"],
  FAILED: ["Could not finish", "from-slate-100 to-white border-slate-200 text-slate-800", "bg-slate-500", "!"],
};

const clientId = (() => {
  let id = localStorage.getItem("dsa-client-id");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("dsa-client-id", id);
  }
  return id;
})();

/* ---------- small UI pieces ---------- */

const input =
  "w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-800 shadow-sm transition " +
  "placeholder:text-slate-400 focus:border-indigo-400 focus:outline-none focus:ring-4 focus:ring-indigo-100";

function Card({ children, className = "" }) {
  return (
    <div className={`rounded-2xl border border-slate-200/80 bg-white shadow-sm shadow-slate-200/50 ${className}`}>
      {children}
    </div>
  );
}

function SectionTitle({ n, title, hint }) {
  return (
    <div className="mb-3 flex items-baseline gap-3">
      <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-indigo-50 text-xs font-bold text-indigo-600 ring-1 ring-indigo-100">
        {n}
      </span>
      <div className="min-w-0">
        <h2 className="font-semibold text-slate-900">{title}</h2>
        {hint && <p className="text-xs text-slate-500">{hint}</p>}
      </div>
    </div>
  );
}

function CopyButton({ text, dark }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        navigator.clipboard?.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1200);
      }}
      className={`rounded-md px-2 py-0.5 text-[11px] font-medium transition ${
        dark ? "text-slate-400 hover:bg-white/10 hover:text-white" : "text-slate-500 hover:bg-slate-200/70 hover:text-slate-800"
      }`}
    >
      {done ? "Copied" : "Copy"}
    </button>
  );
}

const TONES = {
  slate: "border-slate-200 bg-slate-50",
  green: "border-emerald-200 bg-emerald-50/60",
  red: "border-rose-200 bg-rose-50/60",
  amber: "border-amber-300 bg-amber-50/60",
  dark: "border-slate-800 bg-slate-900 text-slate-100",
};

function Block({ title, children, tone = "slate" }) {
  const text = typeof children === "string" ? children : "";
  const dark = tone === "dark";
  return (
    <div className={`overflow-hidden rounded-xl border ${TONES[tone]}`}>
      <div className={`flex items-center justify-between border-b px-3 py-1.5 ${dark ? "border-slate-800" : "border-black/5"}`}>
        <span className={`text-[11px] font-semibold uppercase tracking-wider ${dark ? "text-slate-400" : "text-slate-500"}`}>
          {title}
        </span>
        {text.trim() && <CopyButton text={text} dark={dark} />}
      </div>
      <pre className="max-h-72 overflow-auto p-3 text-[13px] leading-relaxed">{children}</pre>
    </div>
  );
}

function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.25" strokeWidth="4" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

function Logo() {
  return (
    <div className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 shadow-lg shadow-indigo-500/30">
      <svg viewBox="0 0 24 24" className="h-5 w-5 text-white" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
        <path d="m8 9-3 3 3 3M16 9l3 3-3 3M13.5 6l-3 12" />
      </svg>
    </div>
  );
}

/* ---------- progress ---------- */

function Progress({ steps, status }) {
  const seen = [];
  for (const s of steps) if (seen[seen.length - 1] !== s) seen.push(s);
  return (
    <ol>
      {seen.map((s, i) => {
        const last = i === seen.length - 1 && status !== "done";
        const showLine = i < seen.length - 1 || status === "queued";
        return (
          <li key={i} className="relative flex gap-3 pb-4">
            {showLine && <span className="absolute left-[11px] top-6 h-[calc(100%-1rem)] w-px bg-slate-200" />}
            <span
              className={`relative z-10 grid h-6 w-6 shrink-0 place-items-center rounded-full text-xs font-bold ${
                last ? "bg-indigo-100 text-indigo-600 ring-4 ring-indigo-50" : "bg-emerald-500 text-white"
              }`}
            >
              {last ? <Spinner className="h-3.5 w-3.5" /> : "✓"}
            </span>
            <span className={`pt-0.5 text-sm ${last ? "font-semibold text-slate-900" : "text-slate-600"}`}>
              {STEP_LABELS[s] || s}
            </span>
          </li>
        );
      })}
      {status === "queued" && (
        <li className="flex items-center gap-3 text-sm text-slate-500">
          <Spinner className="h-6 w-6 text-slate-400" /> Waiting for a worker…
        </li>
      )}
    </ol>
  );
}

/* ---------- report ---------- */

function Stat({ value, label }) {
  return (
    <div className="rounded-xl bg-slate-50 px-2 py-2.5 text-center ring-1 ring-slate-100">
      <div className="text-lg font-bold tabular-nums text-slate-900">{value}</div>
      <div className="text-[10px] uppercase tracking-wide text-slate-500 sm:text-[11px]">{label}</div>
    </div>
  );
}

const STATUS_HELP = {
  RUNTIME_ERROR: ["Your program crashed on this input.",
    "Common causes: an array index out of bounds, division by zero, deep recursion (stack overflow), or reading more input than there is."],
  TIME_LIMIT: ["Your program did not finish in time, even on this small input.",
    "That usually means an infinite loop: a loop whose condition never becomes false, or recursion without a base case."],
  MEMORY_LIMIT: ["Your program used too much memory on this input.",
    "Look for an array sized by a value from the input, or recursion that keeps allocating."],
  INTERNAL_ERROR: ["The sandbox could not run your program.", "This is a problem on our side, not in your code. Try again."],
};

function lines(text) {
  const l = (text || "").replace(/\s+$/, "").split("\n");
  return l.length === 1 && l[0] === "" ? [] : l;
}

function firstDifference(expected, actual) {
  const e = lines(expected), a = lines(actual);
  for (let i = 0; i < Math.max(e.length, a.length); i++) {
    const et = (e[i] ?? "").trim().split(/\s+/).join(" ");
    const at = (a[i] ?? "").trim().split(/\s+/).join(" ");
    if (et !== at) return { line: i + 1, expected: e[i], actual: a[i], total: e.length };
  }
  return null;
}

function numericGap(expected, actual) {
  const e = Number(expected.trim()), a = Number(actual.trim());
  if (!expected.trim() || !actual.trim() || !Number.isFinite(e) || !Number.isFinite(a) || e === a) return "";
  const gap = Math.abs(a - e);
  const g = Number.isInteger(gap) ? gap.toLocaleString() : gap.toPrecision(4);
  return a > e ? ` (${g} too high)` : ` (${g} too low)`;
}

function WhyWrong({ cx }) {
  const help = STATUS_HELP[cx.actual_status];
  const diff = !help ? firstDifference(cx.expected, cx.actual) : null;
  return (
    <div className="rounded-xl border border-rose-200 bg-white p-4">
      <div className="flex items-center gap-2 text-sm font-semibold text-rose-800">
        <span className="grid h-5 w-5 place-items-center rounded-full bg-rose-100 text-[11px]">?</span>
        What goes wrong on this input
      </div>
      {help ? (
        <div className="mt-2 space-y-1 text-sm leading-relaxed text-slate-700">
          <p className="font-medium text-slate-900">{help[0]}</p>
          <p>{help[1]}</p>
        </div>
      ) : diff && diff.total <= 1 && lines(cx.actual).length <= 1 && diff.expected !== undefined && diff.actual !== undefined ? (
        <div className="mt-2 space-y-1 text-sm leading-relaxed text-slate-700">
          <p>
            You printed <code className="rounded bg-rose-50 px-1.5 py-0.5 text-rose-800 ring-1 ring-rose-200">{diff.actual.trim()}</code>
            {" "}but the correct answer is{" "}
            <code className="rounded bg-emerald-50 px-1.5 py-0.5 text-emerald-800 ring-1 ring-emerald-200">{diff.expected.trim()}</code>
            {numericGap(diff.expected, diff.actual)}.
          </p>
          <p className="text-xs text-slate-500">
            Trace your code by hand on this small input: it is the smallest case found that breaks it.
          </p>
        </div>
      ) : diff ? (
        <div className="mt-2 text-sm leading-relaxed text-slate-700">
          <p>
            Outputs differ at <b>line {diff.line}</b>
            {diff.total > 1 && <span className="text-slate-500"> of {diff.total}</span>}:
          </p>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <div className="rounded-lg bg-emerald-50 px-3 py-2 ring-1 ring-emerald-200">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700">expected</div>
              <code className="break-all text-emerald-950">{diff.expected ?? "(no line: your output is too long)"}</code>
            </div>
            <div className="rounded-lg bg-rose-50 px-3 py-2 ring-1 ring-rose-200">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-rose-700">you printed</div>
              <code className="break-all text-rose-950">{diff.actual ?? "(nothing: your output is missing this line)"}</code>
            </div>
          </div>
          <p className="mt-2 text-xs text-slate-500">
            Trace your code by hand on this small input: it is the smallest case found that breaks it.
          </p>
        </div>
      ) : (
        <p className="mt-2 text-sm text-slate-700">Your output does not match the expected answer for this input.</p>
      )}
    </div>
  );
}

const REVEAL = [
  ["Hint 1", "A gentle nudge"],
  ["Hint 2", "Where to look"],
  ["Why it fails", "Full explanation"],
  ["Show fix", "Corrected code"],
];

function Diagnosis({ d, verified }) {
  const [level, setLevel] = useState(0); // how many of REVEAL are open
  return (
    <div className="space-y-3">
      <div>
        <span className="rounded-md bg-slate-100 px-2 py-0.5 font-mono text-[11px] font-medium uppercase text-slate-600">
          {d.bug_category}
        </span>
        <h3 className="mt-2 font-semibold leading-snug text-slate-900">{d.summary}</h3>
      </div>

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {REVEAL.map(([t, sub], i) => {
          const open = i < level;
          return (
            <button
              key={t}
              type="button"
              onClick={() => setLevel(Math.max(level, i + 1))}
              className={`rounded-xl px-3 py-2 text-left transition ${
                open
                  ? "bg-indigo-600 text-white shadow-md shadow-indigo-500/20"
                  : "bg-white text-slate-700 ring-1 ring-slate-200 hover:bg-indigo-50 hover:ring-indigo-200"
              }`}
            >
              <div className="text-sm font-semibold">{open ? "✓ " : ""}{t}</div>
              <div className={`text-[11px] ${open ? "text-indigo-100" : "text-slate-500"}`}>{sub}</div>
            </button>
          );
        })}
      </div>
      {level === 0 && (
        <p className="text-xs text-slate-500">Try to spot the bug yourself first, then open one step at a time.</p>
      )}

      {level >= 1 && (
        <p className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-3 text-sm leading-relaxed text-indigo-950">
          <b className="text-indigo-700">Hint 1 · </b>{d.hint_1}
        </p>
      )}
      {level >= 2 && (
        <p className="rounded-xl border border-indigo-100 bg-indigo-50/70 p-3 text-sm leading-relaxed text-indigo-950">
          <b className="text-indigo-700">Hint 2 · </b>{d.hint_2}
        </p>
      )}
      {level >= 3 && (
        <div className="rounded-xl border border-violet-200 bg-violet-50/60 p-3 text-sm leading-relaxed text-violet-950">
          <b className="text-violet-700">Why it fails · </b>{d.explanation}
        </div>
      )}
      {level >= 4 && (
        <Block
          title={verified ? "✓ Fixed code · verified by stress test" : "Suggested fix · NOT verified"}
          tone={verified ? "dark" : "amber"}
        >
          {d.fixed_code}
        </Block>
      )}
    </div>
  );
}

function Report({ report }) {
  const fallback = VERDICT_STYLE.FAILED;
  const [label, banner, dot, icon] = VERDICT_STYLE[report.verdict] || [report.verdict, fallback[1], fallback[2], "?"];
  const cx = report.counterexample;
  const d = report.diagnosis;
  const cp = report.complexity;
  const seconds = report.timings.reduce((a, t) => a + t.ms, 0) / 1000;
  const maxMs = cp ? Math.max(1, ...cp.points.map(([, ms]) => ms)) : 1;

  return (
    <div className="space-y-6">
      <div className={`rounded-2xl border bg-gradient-to-br p-4 sm:p-5 ${banner}`}>
        <div className="flex items-center gap-3">
          <span className={`grid h-9 w-9 shrink-0 place-items-center rounded-full text-base font-bold text-white shadow ${dot}`}>
            {icon}
          </span>
          <h2 className="text-xl font-bold">{label}</h2>
        </div>
        <p className="mt-2 break-words text-sm leading-relaxed opacity-90">{report.message}</p>
      </div>

      <div className="grid grid-cols-3 gap-2">
        <Stat value={report.tests_run.toLocaleString()} label="tests run" />
        <Stat value={report.llm_calls} label="LLM calls" />
        <Stat value={`${seconds.toFixed(1)}s`} label="total time" />
      </div>

      {(report.cache_hit || report.oracle_validated) && (
        <div className="flex flex-wrap gap-2 text-xs">
          {report.oracle_validated && (
            <span className="rounded-full bg-emerald-50 px-2.5 py-1 font-medium text-emerald-700 ring-1 ring-emerald-200">
              ✓ Brute force checked on samples
            </span>
          )}
          {report.cache_hit && (
            <span className="rounded-full bg-sky-50 px-2.5 py-1 font-medium text-sky-700 ring-1 ring-sky-200">
              ⚡ Problem cache hit
            </span>
          )}
        </div>
      )}

      {cx && (
        <div className="space-y-3">
          <h3 className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
            Smallest failing input
            {cx.shrunk_from_size && (
              <span className="rounded-full bg-violet-50 px-2 py-0.5 text-xs font-medium text-violet-700 ring-1 ring-violet-200">
                shrunk from size {cx.shrunk_from_size}
              </span>
            )}
          </h3>
          <Block title="Input">{cx.input}</Block>
          <div className="grid gap-3 sm:grid-cols-2">
            <Block title="Expected" tone="green">{cx.expected || " "}</Block>
            <Block title={`Your output · ${cx.actual_status}`} tone="red">{cx.actual || "(empty)"}</Block>
          </div>
        </div>
      )}

      {cp && (
        <div className="rounded-xl border border-slate-200 p-4">
          <h3 className="flex flex-wrap items-center gap-2 font-semibold text-slate-900">
            Speed
            <span className="rounded-md bg-amber-50 px-2 py-0.5 font-mono text-sm text-amber-800 ring-1 ring-amber-200">{cp.label}</span>
          </h3>
          <div className="mt-3 space-y-2">
            {cp.points.map(([n, ms]) => (
              <div key={n} className="grid grid-cols-[5.5rem_1fr_4rem] items-center gap-2 text-sm sm:grid-cols-[7rem_1fr_4.5rem]">
                <span className="truncate text-slate-500">n = {n.toLocaleString()}</span>
                <div className="h-2.5 overflow-hidden rounded-full bg-slate-100">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-amber-300 to-orange-500"
                    style={{ width: `${Math.max(3, (ms / maxMs) * 100)}%` }}
                  />
                </div>
                <span className="text-right tabular-nums text-slate-700">{ms.toFixed(0)} ms</span>
              </div>
            ))}
          </div>
          {cp.projected_ms_at_max_n && (
            <p className="mt-3 text-sm text-slate-600">
              Projected at max n: <b>{(cp.projected_ms_at_max_n / 1000).toFixed(1)} s</b> (exponent {cp.exponent})
            </p>
          )}
        </div>
      )}

      {cx && <WhyWrong cx={cx} />}

      {d && <Diagnosis d={d} verified={report.fix_verified} />}

      {cx && !d && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-slate-50 p-4 text-sm text-slate-600">
          <b className="text-slate-800">No AI hints for this run.</b> The failing input above is real (it was found by
          running your code), but the explanation step did not finish. Click “Debug my code” again to get hints.
        </div>
      )}

      {report.errors?.length > 0 && (
        <details className="group rounded-xl border border-slate-200 bg-slate-50 text-sm">
          <summary className="cursor-pointer select-none px-4 py-2.5 font-medium text-slate-600 hover:text-slate-900">
            Technical details ({report.errors.length})
          </summary>
          <pre className="max-h-64 overflow-auto border-t border-slate-200 p-3 text-[11px] leading-relaxed text-slate-600">
            {report.errors.join("\n\n")}
          </pre>
        </details>
      )}
    </div>
  );
}

function EmptyState() {
  const steps = [
    ["Brute force", "An AI writes a slow but obviously correct solution and checks it on your samples."],
    ["Stress test", "Hundreds of random inputs, then the failure is shrunk to the smallest one."],
    ["Explain", "Hints first, then a fix that is re-tested before it is shown."],
  ];
  return (
    <div className="py-4 text-center sm:py-6">
      <div className="mx-auto grid h-14 w-14 place-items-center rounded-2xl bg-indigo-50 text-2xl ring-1 ring-indigo-100">🔍</div>
      <h2 className="mt-4 font-semibold text-slate-900">Results appear here</h2>
      <p className="mt-1 text-sm text-slate-500">Try “Load example”, then “Debug my code”.</p>
      <ol className="mt-6 space-y-3 text-left">
        {steps.map(([t, s], i) => (
          <li key={t} className="flex gap-3 rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
            <span className="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-white text-xs font-bold text-indigo-600 ring-1 ring-slate-200">
              {i + 1}
            </span>
            <div>
              <div className="text-sm font-semibold text-slate-800">{t}</div>
              <div className="text-xs leading-relaxed text-slate-500">{s}</div>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

/* ---------- page ---------- */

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
  const lines = code ? code.split("\n").length : 0;
  const resultsRef = useRef(null);
  useEffect(() => {
    if (job?.id && window.innerWidth < 1024) resultsRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [job?.id]);

  return (
    <div className="min-h-screen bg-slate-50">
      <header className="relative overflow-hidden bg-slate-950 text-white">
        <div className="pointer-events-none absolute -top-24 left-1/4 h-64 w-64 rounded-full bg-indigo-600/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-32 right-10 h-72 w-72 rounded-full bg-violet-600/20 blur-3xl" />
        <div className="relative mx-auto flex max-w-7xl flex-col gap-5 px-4 py-6 sm:px-6 sm:py-8 md:flex-row md:items-center md:justify-between">
          <div className="flex items-start gap-3 sm:items-center">
            <Logo />
            <div>
              <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">DSA Debugger</h1>
              <p className="mt-1 max-w-xl text-sm text-slate-300 sm:text-base">
                Finds the input where your solution fails, proves it by running code, and explains why.
              </p>
            </div>
          </div>
          <button
            onClick={loadExample}
            className="inline-flex items-center justify-center gap-2 rounded-xl bg-white/10 px-4 py-2.5 text-sm font-semibold text-white ring-1 ring-white/20 backdrop-blur transition hover:bg-white/20"
          >
            <span aria-hidden>✨</span> Load example
          </button>
        </div>
      </header>

      <main className="mx-auto grid max-w-7xl grid-cols-[minmax(0,1fr)] gap-6 px-4 py-6 sm:px-6 sm:py-8 lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] lg:items-start">
        <form onSubmit={submit} className="space-y-5">
          <Card className="p-4 sm:p-5">
            <SectionTitle n="1" title="Problem" hint="Paste the full statement, with input format and constraints." />
            <textarea
              className={`${input} font-sans leading-relaxed`}
              rows={7}
              value={statement}
              onChange={(e) => setStatement(e.target.value)}
              placeholder="Given n items with weights and values…"
              required
            />
          </Card>

          <Card className="p-4 sm:p-5">
            <SectionTitle n="2" title="Sample tests" hint="Used to check the brute-force solution before trusting it." />
            <div className="space-y-3">
              {samples.map((s, i) => (
                <div key={i} className="rounded-xl bg-slate-50 p-3 ring-1 ring-slate-100">
                  <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Sample {i + 1}</div>
                  <div className="grid gap-2 sm:grid-cols-2">
                    <textarea className={input} rows={3} placeholder="Input" value={s.input}
                      onChange={(e) => setSample(i, "input", e.target.value)} />
                    <textarea className={input} rows={3} placeholder="Expected output" value={s.output}
                      onChange={(e) => setSample(i, "output", e.target.value)} />
                  </div>
                </div>
              ))}
            </div>
            <button
              type="button"
              className="mt-3 w-full rounded-xl border border-dashed border-slate-300 py-2 text-sm font-medium text-slate-600 transition hover:border-indigo-300 hover:bg-indigo-50/50 hover:text-indigo-700"
              onClick={() => setSamples([...samples, { input: "", output: "" }])}
            >
              + Add sample
            </button>
          </Card>

          <Card className="overflow-hidden">
            <div className="p-4 pb-0 sm:p-5 sm:pb-0">
              <SectionTitle n="3" title="Your solution" />
              <div className="grid grid-cols-2 gap-3 pb-4">
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Language</span>
                  <select className={`${input} mt-1`} value={language} onChange={(e) => setLanguage(e.target.value)}>
                    <option value="cpp">C++17</option>
                    <option value="python">Python 3</option>
                  </select>
                </label>
                <label className="block">
                  <span className="text-xs font-medium text-slate-600">Time limit (s)</span>
                  <input type="number" min="0.5" max="10" step="0.5" className={`${input} mt-1`} value={timeLimit}
                    onChange={(e) => setTimeLimit(e.target.value)} />
                </label>
              </div>
            </div>
            <div className="border-t border-slate-800 bg-slate-900">
              <div className="flex items-center justify-between px-4 py-2">
                <div className="flex gap-1.5" aria-hidden>
                  <span className="h-2.5 w-2.5 rounded-full bg-rose-400/80" />
                  <span className="h-2.5 w-2.5 rounded-full bg-amber-400/80" />
                  <span className="h-2.5 w-2.5 rounded-full bg-emerald-400/80" />
                </div>
                <span className="font-mono text-[11px] text-slate-400">
                  {language === "cpp" ? "main.cpp" : "main.py"} · {lines} lines
                </span>
              </div>
              <textarea
                className="block min-h-[18rem] w-full resize-y border-0 bg-transparent px-4 pb-4 text-[13px] leading-relaxed text-slate-100 caret-indigo-400 placeholder:text-slate-500 focus:outline-none sm:min-h-[22rem]"
                value={code}
                onChange={(e) => setCode(e.target.value)}
                placeholder="// paste your solution here"
                spellCheck={false}
                required
              />
            </div>
          </Card>

          <div className="sticky bottom-0 z-20 -mx-4 bg-gradient-to-t from-slate-50 via-slate-50/95 to-transparent px-4 pb-4 pt-6 sm:static sm:mx-0 sm:bg-none sm:p-0">
            <button
              disabled={busy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 py-3 font-semibold text-white shadow-lg shadow-indigo-500/25 transition hover:from-indigo-500 hover:to-violet-500 active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-60"
            >
              {busy && <Spinner />}
              {busy ? "Debugging…" : "Debug my code"}
            </button>
            {error && (
              <p className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{error}</p>
            )}
          </div>
        </form>

        <section ref={resultsRef} className="scroll-mt-4 lg:sticky lg:top-6">
          <Card className="p-4 sm:p-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
            {!job && <EmptyState />}
            {job && job.status !== "done" && (
              <>
                <div className="mb-4 flex items-center justify-between gap-2">
                  <h2 className="font-semibold text-slate-900">{job.status === "failed" ? "Job failed" : "Working…"}</h2>
                  {job.status !== "failed" && (
                    <span className="rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700 ring-1 ring-indigo-100">
                      usually 1–3 min
                    </span>
                  )}
                </div>
                <Progress steps={job.progress || []} status={job.status} />
                {job.status === "failed" && (
                  <p className="mt-3 break-words rounded-xl border border-rose-200 bg-rose-50 p-3 text-sm text-rose-800">
                    The job failed: {(job.error || "").split("\n").slice(-2).join(" ")}
                  </p>
                )}
              </>
            )}
            {job && job.status === "done" && job.report && <Report report={job.report} />}
          </Card>
        </section>
      </main>

      <footer className="px-4 pb-8 text-center text-xs text-slate-400">
        LLM proposes, execution decides · LangGraph · Judge0 · FastAPI · Postgres · Redis
      </footer>
    </div>
  );
}
