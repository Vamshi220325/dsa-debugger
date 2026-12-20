import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import CodeMirror from "@uiw/react-codemirror";
import { cpp } from "@codemirror/lang-cpp";
import { python } from "@codemirror/lang-python";
import { vscodeDark } from "@uiw/codemirror-theme-vscode";
import { EXAMPLE } from "./example.js";

const REPO_URL = "https://github.com/Vamshi220325/dsa-debugger";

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

// The agent's stages in order. diagnose_agent and diagnose_tools are one stage (the ReAct loop).
const PIPELINE = [
  ["parse_problem", "Parse problem", "LLM turns the statement into a spec", "llm"],
  ["run_samples", "Run samples", "Your code on the given tests", "exec"],
  ["build_oracle", "Brute-force oracle", "Two slow but correct solutions, checked on samples", "llm"],
  ["build_generator", "Test generator", "Random inputs that follow the constraints", "llm"],
  ["stress", "Stress test", "Hundreds of random tests, then shrink the failure", "exec"],
  ["complexity", "Complexity probe", "Time on growing n, fit the exponent", "exec"],
  ["diagnose", "Investigate", "ReAct agent runs its own experiments", "llm"],
  ["write_diagnosis", "Diagnosis", "Bug type, hints and a fix", "llm"],
  ["verify_fix", "Verify fix", "The fix is stress-tested before you see it", "exec"],
];
const stageOf = (name) => (name === "diagnose_agent" || name === "diagnose_tools" ? "diagnose" : name);

const VERDICT = {
  WRONG_ANSWER: ["Wrong Answer", "red", "✕"],
  RUNTIME_ERROR: ["Runtime Error", "red", "✕"],
  MEMORY_LIMIT: ["Memory Limit Exceeded", "red", "✕"],
  TIME_LIMIT_ON_SMALL_INPUT: ["Hangs on a Small Input", "red", "✕"],
  TOO_SLOW: ["Too Slow", "amber", "⏱"],
  COMPILE_ERROR: ["Compile Error", "red", "✕"],
  NO_BUG_FOUND: ["No Bug Found", "green", "✓"],
  FAILED: ["Could Not Finish", "slate", "!"],
};
const VERDICT_TONE = {
  red: { text: "text-rose-400", bg: "bg-rose-500/10", ring: "ring-rose-500/30", dot: "bg-rose-500" },
  amber: { text: "text-amber-400", bg: "bg-amber-500/10", ring: "ring-amber-500/30", dot: "bg-amber-500" },
  green: { text: "text-emerald-400", bg: "bg-emerald-500/10", ring: "ring-emerald-500/30", dot: "bg-emerald-500" },
  slate: { text: "text-slate-300", bg: "bg-slate-500/10", ring: "ring-slate-500/30", dot: "bg-slate-400" },
};
const verdictInfo = (v) => {
  const [label, tone, icon] = VERDICT[v] || [v, "slate", "?"];
  return { label, icon, ...VERDICT_TONE[tone] };
};

const clientId = (() => {
  let id = localStorage.getItem("dsa-client-id");
  if (!id) {
    id = crypto.randomUUID();
    localStorage.setItem("dsa-client-id", id);
  }
  return id;
})();

/* ================================================================== */
/* small building blocks                                              */
/* ================================================================== */

function Icon({ d, className = "h-4 w-4", strokeWidth = 2 }) {
  return (
    <svg viewBox="0 0 24 24" className={className} fill="none" stroke="currentColor" strokeWidth={strokeWidth}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      {[].concat(d).map((p, i) => <path key={i} d={p} />)}
    </svg>
  );
}
const I = {
  doc: ["M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z", "M14 3v6h6", "M8 13h8M8 17h5"],
  flask: ["M9 3h6", "M10 3v6l-5 9a2 2 0 0 0 1.7 3h10.6a2 2 0 0 0 1.7-3l-5-9V3", "M7.5 14h9"],
  report: ["M3 3v18h18", "M7 15l4-4 3 3 5-6"],
  info: ["M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20z", "M12 16v-4M12 8h.01"],
  play: "M7 4v16l13-8z",
  terminal: ["M4 17l6-5-6-5", "M12 19h8"],
  steps: ["M5 6h14M5 12h14M5 18h9"],
  check: "M20 6 9 17l-5-5",
  github: "M9 19c-5 1.5-5-2.5-7-3m14 6v-3.9a3.4 3.4 0 0 0-.9-2.6c3.1-.3 6.4-1.5 6.4-7A5.4 5.4 0 0 0 20 4.8 5 5 0 0 0 19.9 1S18.7.7 16 2.5a13.4 13.4 0 0 0-7 0C6.3.7 5.1 1 5.1 1A5 5 0 0 0 5 4.8a5.4 5.4 0 0 0-1.5 3.7c0 5.4 3.3 6.6 6.4 7a3.4 3.4 0 0 0-.9 2.6V22",
  sparkle: ["M12 3l1.9 5.8L20 10l-6.1 1.2L12 17l-1.9-5.8L4 10l6.1-1.2z"],
  chevronUp: "m18 15-6-6-6 6",
  chevronDown: "m6 9 6 6 6-6",
  plus: "M12 5v14M5 12h14",
  bolt: "M13 2 3 14h9l-1 8 10-12h-9z",
};

function Spinner({ className = "h-4 w-4" }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden>
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.25" strokeWidth="4" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

function Logo() {
  return (
    <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-amber-400 to-orange-600 shadow-lg shadow-orange-500/20">
      <Icon d={["m8 9-3 3 3 3", "m16 9 3 3-3 3", "M13.5 6l-3 12"]} className="h-4 w-4 text-white" strokeWidth={2.4} />
    </div>
  );
}

function Tab({ active, onClick, icon, children, badge, disabled }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={`relative flex shrink-0 items-center gap-1.5 px-3 py-2.5 text-[13px] font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
        active ? "text-white" : "text-slate-400 hover:text-slate-200"
      }`}
    >
      {icon && <Icon d={icon} className="h-3.5 w-3.5" />}
      {children}
      {badge}
      {active && <span className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-amber-400" />}
    </button>
  );
}

function Kbd({ children }) {
  return (
    <kbd className="rounded border border-white/15 bg-white/5 px-1.5 py-0.5 font-mono text-[10px] text-slate-400">{children}</kbd>
  );
}

function CopyButton({ text }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        navigator.clipboard?.writeText(text);
        setDone(true);
        setTimeout(() => setDone(false), 1200);
      }}
      className="rounded px-2 py-0.5 text-[11px] font-medium text-slate-500 transition hover:bg-white/10 hover:text-slate-200"
    >
      {done ? "Copied ✓" : "Copy"}
    </button>
  );
}

const BLOCK_TONE = {
  slate: "border-white/10 bg-black/30",
  green: "border-emerald-500/25 bg-emerald-500/[0.06]",
  red: "border-rose-500/25 bg-rose-500/[0.06]",
  amber: "border-amber-500/30 bg-amber-500/[0.06]",
};
const BLOCK_LABEL = { slate: "text-slate-500", green: "text-emerald-400", red: "text-rose-400", amber: "text-amber-400" };

function Block({ title, children, tone = "slate", maxH = "max-h-64" }) {
  const text = typeof children === "string" ? children : "";
  return (
    <div className={`overflow-hidden rounded-lg border ${BLOCK_TONE[tone]}`}>
      <div className="flex items-center justify-between border-b border-white/5 px-3 py-1.5">
        <span className={`text-[11px] font-semibold uppercase tracking-wider ${BLOCK_LABEL[tone]}`}>{title}</span>
        {text.trim() && <CopyButton text={text} />}
      </div>
      <pre className={`${maxH} overflow-auto p-3 font-mono text-[13px] leading-relaxed text-slate-200`}>{children}</pre>
    </div>
  );
}

const field =
  "w-full rounded-lg border border-white/10 bg-black/30 px-3 py-2 text-sm text-slate-200 transition " +
  "placeholder:text-slate-600 focus:border-amber-400/60 focus:outline-none focus:ring-2 focus:ring-amber-400/20";

/* ================================================================== */
/* pipeline + console                                                 */
/* ================================================================== */

function pipelineState(job) {
  const progress = (job?.progress || []).filter((p) => p !== "report");
  const counts = {};
  progress.forEach((p) => (counts[stageOf(p)] = (counts[stageOf(p)] || 0) + 1));
  const last = progress.length ? stageOf(progress[progress.length - 1]) : null;
  const finished = job && (job.status === "done" || job.status === "failed");
  const rep = job?.report;
  const errored = new Set((rep?.errors || []).map((e) => stageOf(e.split(":")[0])));
  const ms = {};
  (rep?.timings || []).forEach((t) => (ms[stageOf(t.step)] = (ms[stageOf(t.step)] || 0) + t.ms));

  return PIPELINE.map(([key, title, desc, kind]) => {
    let state = "idle";
    if (job) {
      if (errored.has(key)) state = "error";
      else if (counts[key]) state = !finished && key === last ? "active" : "done";
      else state = finished ? "skipped" : "pending";
    }
    return { key, title, desc, kind, state, runs: counts[key] || 0, ms: ms[key] };
  });
}

function StageIcon({ state, index }) {
  const base = "relative z-10 grid h-6 w-6 shrink-0 place-items-center rounded-full text-[11px] font-bold";
  if (state === "done") return <span className={`${base} bg-emerald-500 text-white`}>✓</span>;
  if (state === "active")
    return <span className={`${base} bg-amber-400/15 text-amber-400 ring-4 ring-amber-400/10`}><Spinner className="h-3.5 w-3.5" /></span>;
  if (state === "error") return <span className={`${base} bg-rose-500 text-white`}>!</span>;
  return (
    <span className={`${base} bg-white/5 text-slate-500 ring-1 ring-white/10 ${state === "skipped" ? "opacity-40" : ""}`}>
      {index + 1}
    </span>
  );
}

function Pipeline({ job, compact }) {
  const stages = pipelineState(job);
  return (
    <ol className={compact ? "grid gap-x-6 sm:grid-cols-2 xl:grid-cols-3" : ""}>
      {stages.map((s, i) => (
        <li key={s.key} className={`relative flex gap-3 pb-3 ${s.state === "skipped" ? "opacity-50" : ""}`}>
          {!compact && i < stages.length - 1 && (
            <span className={`absolute left-[11px] top-6 h-[calc(100%-1.25rem)] w-px ${s.state === "done" ? "bg-emerald-500/40" : "bg-white/10"}`} />
          )}
          <StageIcon state={s.state} index={i} />
          <div className="min-w-0 pt-0.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className={`text-[13px] font-medium ${s.state === "active" ? "text-amber-300" : s.state === "idle" || s.state === "pending" ? "text-slate-400" : "text-slate-200"}`}>
                {s.title}
              </span>
              <span className={`rounded px-1 py-px font-mono text-[9px] uppercase tracking-wider ${s.kind === "llm" ? "bg-violet-500/15 text-violet-300" : "bg-sky-500/15 text-sky-300"}`}>
                {s.kind === "llm" ? "LLM" : "exec"}
              </span>
              {s.runs > 1 && <span className="rounded bg-white/5 px-1 py-px text-[10px] text-slate-400">×{s.runs}</span>}
              {s.ms != null && <span className="font-mono text-[10px] text-slate-500">{(s.ms / 1000).toFixed(1)}s</span>}
            </div>
            <p className="truncate text-[11px] text-slate-500">{s.state === "skipped" ? "skipped" : s.desc}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}

function ConsoleLog({ job }) {
  const end = useRef(null);
  const progress = job?.progress || [];
  const timings = job?.report?.timings || [];
  useEffect(() => {
    end.current?.scrollIntoView({ block: "nearest" });
  }, [progress.length]);
  if (!job)
    return (
      <div className="font-mono text-[12px] leading-6 text-slate-500">
        <div><span className="text-emerald-400">dsa-debugger</span> <span className="text-slate-600">~</span> $ waiting for a submission</div>
        <div>Press <span className="text-amber-300">Debug</span> (or Ctrl + Enter) to start the agent.</div>
      </div>
    );
  let t = 0;
  return (
    <div className="font-mono text-[12px] leading-6">
      <div className="text-slate-500">
        <span className="text-emerald-400">dsa-debugger</span> $ debug --job {job.id?.slice(0, 8)}
      </div>
      {job.status === "queued" && <div className="text-slate-400">… queued, waiting for a free worker</div>}
      {progress.map((p, i) => {
        const tm = timings[t] && timings[t].step === p ? timings[t++] : null;
        const live = i === progress.length - 1 && job.status === "running";
        return (
          <div key={i} className="flex gap-2 text-slate-300">
            <span className="hidden w-12 shrink-0 text-right text-slate-600 sm:inline">{tm ? `${(tm.ms / 1000).toFixed(1)}s` : ""}</span>
            <span className={`w-32 shrink-0 truncate ${p === "report" ? "text-emerald-400" : live ? "text-amber-300" : "text-sky-400"}`}>{p}</span>
            <span className="truncate text-slate-400">{STEP_LABELS[p] || p}{live && <span className="animate-pulse"> ▍</span>}</span>
          </div>
        );
      })}
      {job.status === "failed" && <div className="text-rose-400">✕ {(job.error || "job failed").split("\n").slice(-2).join(" ")}</div>}
      {job.report && (
        <div className={`${verdictInfo(job.report.verdict).text}`}>
          → verdict: {job.report.verdict} · {job.report.tests_run} tests · {job.report.llm_calls} LLM calls
        </div>
      )}
      <div ref={end} />
    </div>
  );
}

/* ================================================================== */
/* report                                                             */
/* ================================================================== */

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
  const oneLine = diff && diff.total <= 1 && lines(cx.actual).length <= 1 && diff.expected !== undefined && diff.actual !== undefined;
  return (
    <div className="rounded-lg border border-rose-500/25 bg-rose-500/[0.04] p-4">
      <div className="flex items-center gap-2 text-[13px] font-semibold text-rose-300">
        <span className="grid h-5 w-5 place-items-center rounded-full bg-rose-500/20 text-[11px]">?</span>
        What goes wrong on this input
      </div>
      <div className="mt-2 space-y-2 text-[13px] leading-relaxed text-slate-300">
        {help ? (
          <>
            <p className="font-medium text-slate-100">{help[0]}</p>
            <p>{help[1]}</p>
          </>
        ) : oneLine ? (
          <p>
            You printed <code className="rounded bg-rose-500/15 px-1.5 py-0.5 font-mono text-rose-300">{diff.actual.trim()}</code>{" "}
            but the correct answer is{" "}
            <code className="rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-emerald-300">{diff.expected.trim()}</code>
            {numericGap(diff.expected, diff.actual)}.
          </p>
        ) : diff ? (
          <>
            <p>
              Outputs differ at <b className="text-slate-100">line {diff.line}</b>
              {diff.total > 1 && <span className="text-slate-500"> of {diff.total}</span>}:
            </p>
            <div className="grid gap-2 sm:grid-cols-2">
              <div className="rounded-md bg-emerald-500/10 px-3 py-2 ring-1 ring-emerald-500/20">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-400">expected</div>
                <code className="break-all font-mono text-emerald-200">{diff.expected ?? "(no line: your output is too long)"}</code>
              </div>
              <div className="rounded-md bg-rose-500/10 px-3 py-2 ring-1 ring-rose-500/20">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-400">you printed</div>
                <code className="break-all font-mono text-rose-200">{diff.actual ?? "(nothing: this line is missing)"}</code>
              </div>
            </div>
          </>
        ) : (
          <p>Your output does not match the expected answer for this input.</p>
        )}
        {!help && <p className="text-xs text-slate-500">Trace your code by hand on this input: it is the smallest case found that breaks it.</p>}
      </div>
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
  const [level, setLevel] = useState(0);
  return (
    <div className="space-y-3">
      <div>
        <span className="rounded bg-violet-500/15 px-2 py-0.5 font-mono text-[11px] font-medium uppercase text-violet-300">
          {d.bug_category}
        </span>
        <h3 className="mt-2 text-[15px] font-semibold leading-snug text-slate-100">{d.summary}</h3>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {REVEAL.map(([t, sub], i) => {
          const open = i < level;
          return (
            <button key={t} type="button" onClick={() => setLevel(Math.max(level, i + 1))}
              className={`rounded-lg px-3 py-2 text-left transition ${
                open ? "bg-amber-400 text-slate-950 shadow-lg shadow-amber-500/10" : "bg-white/[0.04] text-slate-300 ring-1 ring-white/10 hover:bg-white/[0.08]"
              }`}>
              <div className="text-[13px] font-semibold">{open ? "✓ " : ""}{t}</div>
              <div className={`text-[11px] ${open ? "text-slate-800" : "text-slate-500"}`}>{sub}</div>
            </button>
          );
        })}
      </div>
      {level === 0 && <p className="text-xs text-slate-500">Try to spot the bug yourself first, then open one step at a time.</p>}
      {level >= 1 && (
        <p className="rounded-lg border-l-2 border-amber-400 bg-amber-400/[0.06] p-3 text-[13px] leading-relaxed text-slate-200">
          <b className="text-amber-300">Hint 1 · </b>{d.hint_1}
        </p>
      )}
      {level >= 2 && (
        <p className="rounded-lg border-l-2 border-amber-400 bg-amber-400/[0.06] p-3 text-[13px] leading-relaxed text-slate-200">
          <b className="text-amber-300">Hint 2 · </b>{d.hint_2}
        </p>
      )}
      {level >= 3 && (
        <p className="rounded-lg border-l-2 border-violet-400 bg-violet-400/[0.06] p-3 text-[13px] leading-relaxed text-slate-200">
          <b className="text-violet-300">Why it fails · </b>{d.explanation}
        </p>
      )}
      {level >= 4 && (
        <Block title={verified ? "✓ Fixed code · verified by stress test" : "Suggested fix · NOT verified"} tone={verified ? "green" : "amber"} maxH="max-h-96">
          {d.fixed_code}
        </Block>
      )}
    </div>
  );
}

function Stat({ value, label }) {
  return (
    <div className="rounded-lg bg-white/[0.03] px-2 py-2.5 text-center ring-1 ring-white/5">
      <div className="font-mono text-lg font-bold tabular-nums text-slate-100">{value}</div>
      <div className="text-[10px] uppercase tracking-wider text-slate-500">{label}</div>
    </div>
  );
}

function Report({ report }) {
  const v = verdictInfo(report.verdict);
  const cx = report.counterexample;
  const d = report.diagnosis;
  const cp = report.complexity;
  const seconds = report.timings.reduce((a, t) => a + t.ms, 0) / 1000;
  const maxMs = cp ? Math.max(1, ...cp.points.map(([, ms]) => ms)) : 1;

  return (
    <div className="space-y-5">
      <div className={`rounded-xl p-4 ring-1 ${v.bg} ${v.ring}`}>
        <div className="flex items-center gap-3">
          <span className={`grid h-8 w-8 shrink-0 place-items-center rounded-full text-sm font-bold text-white ${v.dot}`}>{v.icon}</span>
          <h2 className={`text-xl font-bold ${v.text}`}>{v.label}</h2>
        </div>
        <p className="mt-2 break-words text-[13px] leading-relaxed text-slate-300">{report.message}</p>
      </div>

      <div className="grid grid-cols-3 gap-2">
        <Stat value={report.tests_run.toLocaleString()} label="tests run" />
        <Stat value={report.llm_calls} label="LLM calls" />
        <Stat value={`${seconds.toFixed(1)}s`} label="total time" />
      </div>

      {(report.cache_hit || report.oracle_validated || report.fix_verified) && (
        <div className="flex flex-wrap gap-2 text-[11px]">
          {report.oracle_validated && <span className="rounded-full bg-emerald-500/10 px-2.5 py-1 font-medium text-emerald-300 ring-1 ring-emerald-500/20">✓ Brute force checked on samples</span>}
          {report.fix_verified && <span className="rounded-full bg-emerald-500/10 px-2.5 py-1 font-medium text-emerald-300 ring-1 ring-emerald-500/20">✓ Fix verified by stress test</span>}
          {report.cache_hit && <span className="rounded-full bg-sky-500/10 px-2.5 py-1 font-medium text-sky-300 ring-1 ring-sky-500/20">⚡ Problem cache hit</span>}
        </div>
      )}

      {cx && (
        <div className="space-y-3">
          <h3 className="flex flex-wrap items-center gap-2 text-[13px] font-semibold uppercase tracking-wider text-slate-400">
            Smallest failing input
            {cx.shrunk_from_size && (
              <span className="rounded-full bg-violet-500/15 px-2 py-0.5 text-[11px] font-medium normal-case tracking-normal text-violet-300">
                shrunk from size {cx.shrunk_from_size}
              </span>
            )}
          </h3>
          <Block title="Input">{cx.input}</Block>
          <div className="grid gap-3 sm:grid-cols-2">
            <Block title="Expected" tone="green">{cx.expected || " "}</Block>
            <Block title={`Your output · ${cx.actual_status}`} tone="red">{cx.actual || "(empty)"}</Block>
          </div>
          <WhyWrong cx={cx} />
        </div>
      )}

      {cp && (
        <div className="rounded-lg border border-white/10 bg-black/20 p-4">
          <h3 className="flex flex-wrap items-center gap-2 text-[13px] font-semibold uppercase tracking-wider text-slate-400">
            Measured speed
            <span className="rounded bg-amber-500/15 px-2 py-0.5 font-mono text-sm normal-case text-amber-300">{cp.label}</span>
          </h3>
          <div className="mt-3 space-y-2">
            {cp.points.map(([n, ms]) => (
              <div key={n} className="grid grid-cols-[5.5rem_1fr_4rem] items-center gap-2 text-[13px] sm:grid-cols-[7rem_1fr_4.5rem]">
                <span className="truncate font-mono text-slate-500">n={n.toLocaleString()}</span>
                <div className="h-2 overflow-hidden rounded-full bg-white/5">
                  <div className="h-full rounded-full bg-gradient-to-r from-amber-300 to-orange-500" style={{ width: `${Math.max(3, (ms / maxMs) * 100)}%` }} />
                </div>
                <span className="text-right font-mono tabular-nums text-slate-300">{ms.toFixed(0)} ms</span>
              </div>
            ))}
          </div>
          {cp.projected_ms_at_max_n && (
            <p className="mt-3 text-[13px] text-slate-400">
              Projected at max n: <b className="text-slate-100">{(cp.projected_ms_at_max_n / 1000).toFixed(1)} s</b> (exponent {cp.exponent})
            </p>
          )}
        </div>
      )}

      {d && <Diagnosis d={d} verified={report.fix_verified} />}

      {cx && !d && (
        <div className="rounded-lg border border-dashed border-white/15 bg-white/[0.02] p-4 text-[13px] text-slate-400">
          <b className="text-slate-200">No AI hints for this run.</b> The failing input above is real (it was found by running your
          code), but the explanation step did not finish. Press Debug again to get hints.
        </div>
      )}

      {report.errors?.length > 0 && (
        <details className="rounded-lg border border-white/10 bg-black/20 text-[13px]">
          <summary className="cursor-pointer select-none px-4 py-2.5 font-medium text-slate-400 hover:text-slate-200">
            Technical details ({report.errors.length})
          </summary>
          <pre className="max-h-64 overflow-auto border-t border-white/10 p-3 font-mono text-[11px] leading-relaxed text-slate-500">
            {report.errors.join("\n\n")}
          </pre>
        </details>
      )}
    </div>
  );
}

/* ================================================================== */
/* left panel tabs                                                    */
/* ================================================================== */

function HowItWorks() {
  return (
    <div className="space-y-5 text-[13px] leading-relaxed text-slate-300">
      <div className="rounded-xl bg-gradient-to-br from-amber-400/10 to-orange-500/5 p-4 ring-1 ring-amber-400/20">
        <div className="text-[11px] font-semibold uppercase tracking-wider text-amber-300">Design rule</div>
        <p className="mt-1 text-base font-semibold text-slate-100">The LLM proposes, execution decides.</p>
        <p className="mt-1 text-slate-400">
          Every claim is checked by running code: the brute force must pass your samples, the failing input is a real run of your
          program, and the fix is stress-tested before you see it.
        </p>
      </div>
      <div>
        <h3 className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-slate-500">The agent's stages</h3>
        <Pipeline job={null} />
      </div>
      <div>
        <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Built with</h3>
        <div className="flex flex-wrap gap-1.5">
          {["LangGraph", "Gemini", "Judge0 sandbox", "FastAPI", "Postgres job queue", "Redis cache + rate limit", "React", "Docker Compose"].map((t) => (
            <span key={t} className="rounded-md bg-white/5 px-2 py-1 text-[12px] text-slate-300 ring-1 ring-white/10">{t}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

/* ================================================================== */
/* page                                                               */
/* ================================================================== */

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

  /* ---------- UI-only state below this line ---------- */
  const formRef = useRef(null);
  const mainRef = useRef(null);
  const rightRef = useRef(null);
  const leftRef = useRef(null);
  const [leftTab, setLeftTab] = useState("description");
  const [consoleTab, setConsoleTab] = useState("pipeline");
  const [consoleOpen, setConsoleOpen] = useState(true);
  const [split, setSplit] = useState(42); // left panel width, %
  const [consoleH, setConsoleH] = useState(38); // console height, % of right panel
  const [activeCase, setActiveCase] = useState(0);

  const ready = statement.trim() && code.trim();
  const canSubmit = ready && !busy;
  const lineCount = code ? code.split("\n").length : 0;
  const report = job?.status === "done" ? job.report : null;
  const v = report ? verdictInfo(report.verdict) : null;
  const caseIdx = Math.min(activeCase, samples.length - 1);

  const extensions = useMemo(() => [language === "cpp" ? cpp() : python()], [language]);

  // When a run starts, show the live pipeline; when it ends, open the report.
  useEffect(() => {
    if (job?.id) {
      setConsoleTab("pipeline");
      setConsoleOpen(true);
    }
  }, [job?.id]);
  useEffect(() => {
    if (job?.status === "done") {
      setLeftTab("report");
      setConsoleTab("result");
    }
  }, [job?.status]);

  // Ctrl/Cmd + Enter submits from anywhere.
  useEffect(() => {
    const onKey = (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && canSubmit) {
        e.preventDefault();
        formRef.current?.requestSubmit();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [canSubmit]);

  const drag = useCallback((axis) => (e) => {
    e.preventDefault();
    const box = (axis === "x" ? mainRef : rightRef).current.getBoundingClientRect();
    const move = (ev) => {
      if (axis === "x") setSplit(Math.min(70, Math.max(25, ((ev.clientX - box.left) / box.width) * 100)));
      else setConsoleH(Math.min(75, Math.max(15, ((box.bottom - ev.clientY) / box.height) * 100)));
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      document.body.style.cursor = "";
    };
    document.body.style.cursor = axis === "x" ? "col-resize" : "row-resize";
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  }, []);

  const statusChip = !job ? (
    <span className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-slate-500" />Ready</span>
  ) : busy ? (
    <span className="flex items-center gap-1.5 text-amber-300"><Spinner className="h-3 w-3" />{job.status === "queued" ? "Queued" : "Running"}</span>
  ) : job.status === "failed" ? (
    <span className="flex items-center gap-1.5 text-rose-400"><span className="h-1.5 w-1.5 rounded-full bg-rose-500" />Job failed</span>
  ) : (
    <span className={`flex items-center gap-1.5 ${v?.text}`}><span className={`h-1.5 w-1.5 rounded-full ${v?.dot}`} />{v?.label}</span>
  );

  return (
    <form
      ref={formRef}
      id="debug-form"
      onSubmit={submit}
      className="flex min-h-screen flex-col bg-[#0b0d12] text-slate-200 lg:h-screen lg:min-h-0 lg:overflow-hidden"
    >
      {/* ---------------- navbar ---------------- */}
      <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-3 border-b border-white/10 bg-[#0f1219]/95 px-3 backdrop-blur sm:px-4">
        <div className="flex min-w-0 items-center gap-2.5">
          <Logo />
          <div className="min-w-0 leading-tight">
            <div className="truncate text-[15px] font-bold tracking-tight text-white">DSA Debugger</div>
            <div className="hidden truncate text-[11px] text-slate-500 sm:block">AI agent that proves where your solution breaks</div>
          </div>
        </div>

        <div className="ml-2 hidden items-center gap-1 rounded-lg bg-white/[0.04] p-1 text-[12px] ring-1 ring-white/10 md:flex">
          <span className="rounded-md bg-white/10 px-2.5 py-1 font-medium text-white">Workspace</span>
          <button type="button" onClick={() => setLeftTab("how")} className="rounded-md px-2.5 py-1 text-slate-400 hover:text-white">How it works</button>
        </div>

        <div className="ml-auto flex items-center gap-2">
          <button type="button" onClick={loadExample}
            className="hidden items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] font-medium text-slate-300 ring-1 ring-white/10 transition hover:bg-white/5 hover:text-white sm:flex">
            <Icon d={I.sparkle} className="h-3.5 w-3.5 text-amber-300" /> Load example
          </button>
          <button type="submit" disabled={!canSubmit}
            title={!ready ? "Add a problem statement and your code first" : "Ctrl + Enter"}
            className="flex items-center gap-2 rounded-lg bg-emerald-500 px-4 py-1.5 text-[13px] font-semibold text-emerald-950 shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400 active:scale-[0.98] disabled:cursor-not-allowed disabled:bg-emerald-500/40 disabled:text-emerald-950/70 disabled:shadow-none">
            {busy ? <Spinner className="h-3.5 w-3.5" /> : <Icon d={I.play} className="h-3.5 w-3.5 fill-current" />}
            {busy ? "Debugging…" : "Debug"}
            <span className="hidden lg:inline"><Kbd>Ctrl ⏎</Kbd></span>
          </button>
          <a href={REPO_URL} target="_blank" rel="noreferrer" title="Source on GitHub"
            className="hidden rounded-lg p-2 text-slate-400 ring-1 ring-white/10 transition hover:bg-white/5 hover:text-white sm:block">
            <Icon d={I.github} className="h-4 w-4" />
          </a>
        </div>
      </header>

      {error && (
        <div className="flex items-center justify-between gap-3 border-b border-rose-500/30 bg-rose-500/10 px-4 py-2 text-[13px] text-rose-300">
          <span>✕ {error}</span>
          <button type="button" onClick={() => setError("")} className="text-rose-400 hover:text-rose-200">Dismiss</button>
        </div>
      )}

      {/* ---------------- workspace ---------------- */}
      <main ref={mainRef} className="flex flex-1 flex-col gap-2 p-2 lg:min-h-0 lg:flex-row lg:gap-0">
        {/* ===== left panel ===== */}
        <section
          ref={leftRef}
          className="flex min-h-[60vh] scroll-mt-16 flex-col overflow-hidden rounded-xl border border-white/10 bg-[#12151c] lg:min-h-0 lg:w-[var(--split)] lg:shrink-0"
          style={{ "--split": `${split}%` }}
        >
          <nav className="flex shrink-0 items-center overflow-x-auto border-b border-white/10 bg-[#161a23] px-1">
            <Tab active={leftTab === "description"} onClick={() => setLeftTab("description")} icon={I.doc}>Description</Tab>
            <Tab active={leftTab === "testcases"} onClick={() => setLeftTab("testcases")} icon={I.flask}
              badge={<span className="rounded bg-white/10 px-1.5 text-[10px] text-slate-300">{samples.length}</span>}>
              Testcases
            </Tab>
            <Tab active={leftTab === "report"} onClick={() => setLeftTab("report")} icon={I.report} disabled={!report}
              badge={report && <span className={`h-1.5 w-1.5 rounded-full ${v.dot}`} />}>
              Report
            </Tab>
            <Tab active={leftTab === "how"} onClick={() => setLeftTab("how")} icon={I.info}>How it works</Tab>
          </nav>

          <div className="flex-1 overflow-y-auto p-4 sm:p-5">
            {leftTab === "description" && (
              <div className="flex h-full flex-col gap-4">
                <div>
                  <h1 className="text-xl font-bold text-white">{statement.trim() ? "Your problem" : "Describe the problem"}</h1>
                  <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                    <span className="rounded-full bg-emerald-500/10 px-2.5 py-1 font-medium text-emerald-300 ring-1 ring-emerald-500/20">
                      Time limit {timeLimit}s
                    </span>
                    <span className="rounded-full bg-sky-500/10 px-2.5 py-1 font-medium text-sky-300 ring-1 ring-sky-500/20">
                      {language === "cpp" ? "C++17" : "Python 3"}
                    </span>
                    <span className="rounded-full bg-white/5 px-2.5 py-1 font-medium text-slate-300 ring-1 ring-white/10">
                      {samples.filter((s) => s.input.trim()).length} sample{samples.filter((s) => s.input.trim()).length === 1 ? "" : "s"}
                    </span>
                  </div>
                </div>

                {!statement.trim() && (
                  <button type="button" onClick={loadExample}
                    className="group flex items-center gap-3 rounded-xl border border-dashed border-amber-400/30 bg-amber-400/[0.04] p-4 text-left transition hover:border-amber-400/60 hover:bg-amber-400/[0.08]">
                    <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-amber-400/15 text-amber-300">
                      <Icon d={I.sparkle} className="h-5 w-5" />
                    </span>
                    <span>
                      <span className="block text-[14px] font-semibold text-slate-100">Try the example: 0/1 knapsack with a hidden bug</span>
                      <span className="block text-[12px] text-slate-400">Passes the samples, fails on a 1-item input. See if the agent finds it.</span>
                    </span>
                    <span className="ml-auto text-amber-300 transition group-hover:translate-x-0.5">→</span>
                  </button>
                )}

                <label className="flex min-h-[16rem] flex-1 flex-col">
                  <span className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                    Statement · input format · constraints
                  </span>
                  <textarea
                    className={`${field} flex-1 resize-none font-sans text-[14px] leading-relaxed`}
                    value={statement}
                    onChange={(e) => setStatement(e.target.value)}
                    placeholder={"Paste the full problem here.\n\nInclude the input and output format and the constraints (for example 1 ≤ n ≤ 10^5): the agent uses them to write a brute force and a random test generator."}
                  />
                </label>

                <div className="grid gap-2 text-[12px] text-slate-400 sm:grid-cols-3">
                  {[
                    ["1", "Constraints", "so tests stay small and valid"],
                    ["2", "Samples", "to check the brute force"],
                    ["3", "Time limit", "to judge your speed"],
                  ].map(([n, t, s]) => (
                    <div key={n} className="flex gap-2 rounded-lg bg-white/[0.03] p-2.5 ring-1 ring-white/5">
                      <span className="font-mono text-amber-300">{n}</span>
                      <span><b className="text-slate-200">{t}</b> {s}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {leftTab === "testcases" && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  {samples.map((s, i) => (
                    <button key={i} type="button" onClick={() => setActiveCase(i)}
                      className={`rounded-lg px-3 py-1.5 text-[13px] font-medium transition ${
                        i === caseIdx ? "bg-white/10 text-white ring-1 ring-white/20" : "text-slate-400 hover:bg-white/5 hover:text-slate-200"
                      }`}>
                      Case {i + 1}
                      {!s.input.trim() && <span className="ml-1 text-slate-600">·empty</span>}
                    </button>
                  ))}
                  <button type="button" title="Add a test case"
                    onClick={() => { setSamples([...samples, { input: "", output: "" }]); setActiveCase(samples.length); }}
                    className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 ring-1 ring-dashed ring-white/15 transition hover:bg-white/5 hover:text-white">
                    <Icon d={I.plus} className="h-4 w-4" />
                  </button>
                </div>
                <label className="block">
                  <span className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">Input</span>
                  <textarea className={`${field} font-mono`} rows={7} placeholder="3 5&#10;2 3&#10;…" value={samples[caseIdx].input}
                    onChange={(e) => setSample(caseIdx, "input", e.target.value)} spellCheck={false} />
                </label>
                <label className="block">
                  <span className="mb-1.5 block text-[11px] font-semibold uppercase tracking-wider text-slate-500">Expected output</span>
                  <textarea className={`${field} font-mono`} rows={4} placeholder="7" value={samples[caseIdx].output}
                    onChange={(e) => setSample(caseIdx, "output", e.target.value)} spellCheck={false} />
                </label>
                <p className="text-[12px] leading-relaxed text-slate-500">
                  Samples are used twice: your code runs on them first, and the AI-written brute force must pass them before it is
                  trusted as a reference.
                </p>
              </div>
            )}

            {leftTab === "report" && report && <Report report={report} />}
            {leftTab === "how" && <HowItWorks />}
          </div>
        </section>

        {/* vertical drag handle (desktop) */}
        <div onPointerDown={drag("x")} title="Drag to resize"
          className="group hidden w-2 shrink-0 cursor-col-resize items-center justify-center lg:flex">
          <span className="h-10 w-0.5 rounded-full bg-white/10 transition group-hover:h-16 group-hover:bg-amber-400/70" />
        </div>

        {/* ===== right panel: editor + console ===== */}
        <div ref={rightRef} className="flex flex-1 flex-col gap-2 lg:min-h-0 lg:min-w-0 lg:gap-0">
          <section className="flex h-[55vh] flex-col overflow-hidden rounded-xl border border-white/10 bg-[#1e1e1e] lg:h-auto lg:min-h-0 lg:flex-1">
            <div className="flex shrink-0 items-center gap-2 border-b border-white/10 bg-[#161a23] pr-2">
              <div className="flex items-center gap-2 border-r border-white/10 bg-[#1e1e1e] px-3 py-2.5 text-[13px] text-slate-200">
                <span className={`font-mono text-[11px] font-bold ${language === "cpp" ? "text-sky-400" : "text-yellow-300"}`}>
                  {language === "cpp" ? "C++" : "PY"}
                </span>
                {language === "cpp" ? "main.cpp" : "main.py"}
              </div>
              <div className="ml-auto flex items-center gap-2">
                <select value={language} onChange={(e) => setLanguage(e.target.value)} aria-label="Language"
                  className="rounded-md border border-white/10 bg-black/30 px-2 py-1 text-[12px] text-slate-200 focus:border-amber-400/60 focus:outline-none">
                  <option value="cpp">C++17</option>
                  <option value="python">Python 3</option>
                </select>
                <label className="flex items-center gap-1 rounded-md border border-white/10 bg-black/30 pl-2 text-[12px] text-slate-400">
                  TL
                  <input type="number" min="0.5" max="10" step="0.5" value={timeLimit} onChange={(e) => setTimeLimit(e.target.value)}
                    aria-label="Time limit in seconds" className="w-9 bg-transparent py-1 text-right text-slate-200 focus:outline-none" />
                  <span className="pl-0.5 pr-2">s</span>
                </label>
              </div>
            </div>
            <div className="min-h-0 flex-1 overflow-hidden">
              <CodeMirror
                value={code}
                onChange={setCode}
                height="100%"
                className="h-full text-[13px]"
                theme={vscodeDark}
                extensions={extensions}
                placeholder={language === "cpp" ? "// Paste your C++ solution here" : "# Paste your Python solution here"}
                basicSetup={{ highlightActiveLine: true, foldGutter: true, autocompletion: false }}
              />
            </div>
          </section>

          {/* horizontal drag handle (desktop) */}
          <div onPointerDown={consoleOpen ? drag("y") : undefined}
            className={`group hidden h-2 shrink-0 items-center justify-center lg:flex ${consoleOpen ? "cursor-row-resize" : ""}`}>
            <span className="h-0.5 w-10 rounded-full bg-white/10 transition group-hover:w-16 group-hover:bg-amber-400/70" />
          </div>

          {/* console */}
          <section
            className={`flex flex-col overflow-hidden rounded-xl border border-white/10 bg-[#12151c] lg:min-h-0 lg:shrink-0 ${consoleOpen ? "lg:h-[var(--ch)]" : ""}`}
            style={{ "--ch": `${consoleH}%` }}
          >
            <div className="flex shrink-0 items-center overflow-x-auto border-b border-white/10 bg-[#161a23] px-1">
              <Tab active={consoleTab === "pipeline"} onClick={() => { setConsoleTab("pipeline"); setConsoleOpen(true); }} icon={I.steps}>
                Agent pipeline
              </Tab>
              <Tab active={consoleTab === "log"} onClick={() => { setConsoleTab("log"); setConsoleOpen(true); }} icon={I.terminal}>
                Console
              </Tab>
              <Tab active={consoleTab === "result"} onClick={() => { setConsoleTab("result"); setConsoleOpen(true); }} icon={I.check}
                badge={report && <span className={`h-1.5 w-1.5 rounded-full ${v.dot}`} />}>
                Result
              </Tab>
              <button type="button" onClick={() => setConsoleOpen(!consoleOpen)} title={consoleOpen ? "Collapse" : "Expand"}
                className="ml-auto hidden rounded-md p-1.5 text-slate-500 hover:bg-white/5 hover:text-slate-200 lg:block">
                <Icon d={consoleOpen ? I.chevronDown : I.chevronUp} className="h-4 w-4" />
              </button>
            </div>
            {consoleOpen && (
              <div className="max-h-[60vh] min-h-0 flex-1 overflow-y-auto p-4 lg:max-h-none">
                {consoleTab === "pipeline" && (
                  <>
                    {!job && (
                      <p className="mb-3 text-[12px] text-slate-500">
                        These are the steps the agent will run. <span className="text-violet-300">LLM</span> steps write code or text;{" "}
                        <span className="text-sky-300">exec</span> steps run it.
                      </p>
                    )}
                    <Pipeline job={job} compact />
                  </>
                )}
                {consoleTab === "log" && <ConsoleLog job={job} />}
                {consoleTab === "result" && (
                  !job ? (
                    <div className="flex h-full flex-col items-center justify-center gap-2 py-6 text-center">
                      <Icon d={I.bolt} className="h-6 w-6 text-slate-600" />
                      <p className="text-[13px] text-slate-400">Run the debugger to see the verdict here.</p>
                      <p className="text-[12px] text-slate-600"><Kbd>Ctrl</Kbd> + <Kbd>Enter</Kbd> to start</p>
                    </div>
                  ) : busy ? (
                    <div className="flex items-center gap-3 py-4 text-[13px] text-slate-400">
                      <Spinner className="h-5 w-5 text-amber-300" />
                      Working… the agent usually needs 1–3 minutes. Watch the pipeline tab for live steps.
                    </div>
                  ) : job.status === "failed" ? (
                    <p className="text-[13px] text-rose-300">The job failed: {(job.error || "").split("\n").slice(-2).join(" ")}</p>
                  ) : report && (
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                      <div className="min-w-0 flex-1">
                        <div className={`text-lg font-bold ${v.text}`}>{v.icon} {v.label}</div>
                        <p className="mt-0.5 line-clamp-2 text-[13px] text-slate-400">{report.message}</p>
                        {report.counterexample && (
                          <p className="mt-1 truncate font-mono text-[12px] text-slate-500">
                            input: {report.counterexample.input.replace(/\n/g, " ⏎ ")}
                          </p>
                        )}
                      </div>
                      <button type="button"
                        onClick={() => {
                          setLeftTab("report");
                          if (window.innerWidth < 1024) leftRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
                        }}
                        className="shrink-0 rounded-lg bg-white/10 px-4 py-2 text-[13px] font-semibold text-white ring-1 ring-white/15 transition hover:bg-white/15">
                        Open full report →
                      </button>
                    </div>
                  )
                )}
              </div>
            )}
          </section>
        </div>
      </main>

      {/* ---------------- status bar ---------------- */}
      <footer className="flex h-7 shrink-0 items-center gap-4 border-t border-white/10 bg-[#0f1219] px-3 text-[11px] text-slate-500">
        {statusChip}
        {job?.id && <span className="hidden font-mono sm:inline">job {job.id.slice(0, 8)}</span>}
        <span className="ml-auto hidden sm:inline">LLM proposes · execution decides</span>
        <span className="font-mono">{language === "cpp" ? "C++17" : "Python 3"} · {lineCount} lines · TL {timeLimit}s</span>
      </footer>
    </form>
  );
}
