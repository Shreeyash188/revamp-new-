export const API_BASE_URL = "http://localhost:8000";

const routingReasons: Record<string, string> = {
  cooldown: "The primary provider is cooling down.",
  primary_unconfigured: "The primary provider has no usable credentials.",
  parallel: "Requested in parallel.",
  verification: "The previous edit failed verification.",
  timeout: "The previous provider timed out.",
  rate_limit: "The previous provider reached its request limit.",
  unavailable: "The previous provider was unavailable.",
  parse: "The previous response had an invalid format.",
  apply: "The previous edit could not be applied.",
  defer: "The previous provider deferred the fix.",
};

const patchStrategies: Record<string, string> = {
  exact: "Exact edit", method: "Method replacement", unified_diff: "Unified diff",
  multi_file: "Two-file patch", setting: "Configuration", dependency: "Dependency upgrade",
  deterministic: "Rule-based fix",
};

export function roleSummaries(raw: unknown) {
  if (!raw || typeof raw !== "object") return [];
  const data = raw as Record<string, unknown>;
  const outcomes = new Map([
    ["direct", "Direct edit"], ["used", "Plan used"], ["invalid", "Invalid plan ignored"],
    ["ready", "Plan unused"], ["no_room", "Plan exceeded context limit"],
    ["unavailable", "Unavailable"], ["pass", "No concerns reported"],
    ["skipped", "Review incomplete"], ["review_required", "Manual review needed"],
  ]);
  return ["planner", "reviewer"].flatMap(key => {
    const status = data[key];
    const outcome = typeof status === "string" ? outcomes.get(status) : undefined;
    if (!outcome) return [];
    const model = data[key + "_model"];
    return [{ role: key === "planner" ? "Planner" : "Reviewer", outcome,
      model: typeof model === "string" ? model : "" }];
  });
}

export function attemptSummaries(history: unknown) {
  if (!Array.isArray(history)) return [];
  return history.flatMap((entry) => {
    if (!entry || typeof entry.message !== "string" || !entry.message.trim()) return [];
    const role = entry.role === "local" ? "Local repair" : entry.role === "backup" ? "Backup" : "Primary";
    const strategy = patchStrategies[entry.strategy];
    const label = [role, entry.provider, strategy].filter(v => typeof v === "string" && v).join(" · ");
    const reason = routingReasons[entry.route_reason];
    const message = typeof reason === "string" ? `${reason} ${entry.message}` : String(entry.message);
    const failed = Object.entries(entry.checks ?? {})
      .filter(([, state]) => state === "fail")
      .map(([check]) => check.replace(/_/g, " ")).join(", ");
    return [{ label, message, failed, selected: entry.selected === true }];
  });
}

export type Progress = {
  job_id?: string;
  stage: string;
  stages?: string[];
  attempts?: number;
  model?: string;
  checks?: Record<string, string>;
  created_at?: number;
  updated_at?: number;
  expires_in?: number;
  result?: unknown;
  error?: string;
};

export class FixSignInRequired extends Error {
  constructor() {
    super("Sign in with GitHub again to resume AI Fix.");
    this.name = "FixSignInRequired";
  }
}

let renewal: Promise<boolean> | undefined;
function renewSession() {
  return renewal ??= fetch(API_BASE_URL + "/auth/refresh-session", {
    method: "POST", credentials: "include", headers: { "X-Session-Refresh": "1" },
    signal: AbortSignal.timeout(10000),
  }).then(response => response.ok, () => false).finally(() => { renewal = undefined; });
}

export async function call(path: string, signal?: AbortSignal, body?: string, cancel = false) {
  const send = () => fetch(API_BASE_URL + "/api/ai/" + path, {
    method: cancel ? "DELETE" : body ? "POST" : "GET",
    credentials: "include", signal, body,
    headers: body ? { "Content-Type": "application/json" } : undefined,
  });
  const response = await send();
  if (response.status !== 401) return response;
  const detail = (await response.json().catch(() => null))?.detail;
  if (detail !== "Authentication required" || !await renewSession()) throw new FixSignInRequired();
  signal?.throwIfAborted();
  const retry = await send();
  if (retry.status === 401) throw new FixSignInRequired();
  return retry;
}

export async function read(response: Response) {
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw new Error(typeof data?.detail === "string" ? data.detail : "Request failed (" + response.status + ")");
  return data;
}

export function forget(key: string) {
  try { sessionStorage.removeItem(key); } catch { /* Storage disabled. */ }
}

// A remount can attach to the same enqueue request. Each consumer polls and aborts independently.
const submissions = new Map<string, Promise<Response>>();
const jobStages = new Set(["authorization", "queued", "retrieval", "analysis", "context", "planning",
  "generation", "repair", "validation", "applying", "security", "reviewing", "baseline", "testing",
  "done", "cancelled", "failed"]);
async function enqueue(key: string, query: string, body: string) {
  let pending = submissions.get(key);
  if (!pending) {
    pending = call("fix-vulnerability-async" + query, AbortSignal.timeout(20000), body)
      .finally(() => submissions.delete(key));
    submissions.set(key, pending);
  }
  return (await pending).clone();
}

export async function requestFix(body: string, key: string, retry: boolean, signal: AbortSignal,
                                 enabled: boolean, setProgress: (p: Progress) => void) {
  setProgress({ stage: "connecting" });
  const query = retry ? "?regenerate=1" : "";
  const sync = async () => {
    setProgress({ stage: "processing" });
    return read(await call("fix-vulnerability" + query, signal, body));
  };
  if (!enabled) return sync();
  let id: string | null = null;
  try { id = sessionStorage.getItem(key); } catch { /* Poll in memory without resume. */ }
  signal.throwIfAborted();
  const expired = "This saved job is no longer available. Choose Retry generation to start a new job.";
  // Older tabs and active jobs store a plain ID. Completed results use the server's retention window.
  let stored = id;
  if (stored?.startsWith("{")) {
    let saved;
    try { saved = JSON.parse(stored); } catch { /* Invalid resume record. */ }
    if (typeof saved?.job_id !== "string" || !saved.job_id || !Number.isFinite(saved.expires_at)
        || saved.expires_at <= Date.now()) {
      forget(key);
      throw new Error(expired);
    }
    id = saved.job_id;
  }
  let active = !id;
  if (!id) {
    const response = await enqueue(key, query, body);
    signal.throwIfAborted();
    // Only fall back when the server definitively did not enqueue work.
    if (response.status === 405 || response.status === 404 &&
        ["Background AI fix jobs are disabled", "Not Found"].includes((await response.clone().json().catch(() => null))?.detail))
      return sync();
    const job = await read(response);
    if (typeof job.job_id !== "string") throw new Error("Missing job identifier");
    id = job.job_id as string;
    stored = id;
    try { sessionStorage.setItem(key, id); } catch { /* Continue polling this tab. */ }
  }
  setProgress({ stage: "queued", job_id: id });
  const forgetCurrent = () => {
    try { if (sessionStorage.getItem(key) === stored) forget(key); } catch { /* Storage disabled. */ }
  };
  let failures = 0;
  let missing = 0;
  while (!signal.aborted) {
    try {
      const pollSignal = AbortSignal.any([signal, AbortSignal.timeout(10000)]);
      const response = await call("fix-jobs/" + encodeURIComponent(id), pollSignal);
      signal.throwIfAborted();
      if (response.status === 404 && active && missing++ < 2)
        throw new TypeError("Job temporarily unavailable");
      if (response.status === 404 || response.status === 410) {
        forgetCurrent();
        throw new Error(expired);
      }
      if (response.status >= 500 || [408, 429].includes(response.status))
        throw new TypeError("Job temporarily unavailable");
      if (!response.ok) await read(response);
      const job: Progress = await response.json();
      if (!jobStages.has(job?.stage) || (job.job_id && job.job_id !== id))
        throw new TypeError("Invalid job status");
      if (signal.aborted) break;
      failures = 0;
      active = true;
      missing = 0;
      setProgress(job);
      if (job.stage === "done" && job.result) {
        if (typeof job.result === "object" && "status" in job.result && job.result.status === "no_fix") {
          forgetCurrent();
        } else if (typeof job.expires_in === "number" && Number.isFinite(job.expires_in)) {
          const expires_at = Date.now() + job.expires_in * 1000;
          try {
            if (sessionStorage.getItem(key) === stored)
              sessionStorage.setItem(key, JSON.stringify({job_id:id, expires_at}));
          } catch { /* The result remains usable without storage. */ }
        }
        return job.result;
      }
      if (["failed", "cancelled", "done"].includes(job.stage)) {
        forgetCurrent();
        throw new Error(job.error || (job.stage === "cancelled" ? "Job cancelled" : "No result available"));
      }
    } catch (error) {
      signal.throwIfAborted();
      if (!(error instanceof TypeError || error instanceof SyntaxError ||
            error instanceof DOMException && error.name === "TimeoutError")) throw error;
      if (++failures >= 6)
        throw new Error("Connection interrupted. Retry when connected to resume this job.");
      setProgress({ stage: "reconnecting", job_id: id });
    }
    await new Promise(resolve => window.setTimeout(resolve, 1000 * (1 + failures)));
  }
  throw new DOMException("Cancelled", "AbortError");
}


// Keep only a small, tab-local history. Each finding still needs its own checks.
const recent = new Map<string, {scope: string; diff: string; lines: Set<number>}>();

export function registerPatch(scope: string, key: string, diff: string) {
  recent.delete(key);
  if (!diff || (diff.match(/^\+\+\+ b\//gm)?.length ?? 0) > 1) return "";
  const lines = new Set<number>();
  let cursor = 0;
  let deleting = false;
  for (const row of parseDiff(diff)) {
    if (row.kind === "hunk") {
      cursor = Number(/^@@ -(\d+)/.exec(row.header)?.[1] ?? 0);
      deleting = false;
    } else if (row.kind === "addition") {
      if (!deleting) lines.add(cursor);
    } else {
      deleting = row.kind === "deletion";
      if (deleting) lines.add(cursor);
      cursor = (row.oldLine ?? cursor) + 1;
    }
  }
  let warning = "";
  for (const other of Array.from(recent.values())) {
    if (other.scope !== scope) continue;
    if (other.diff === diff) { warning = "duplicate"; break; }
    if (Array.from(lines).some(line => other.lines.has(line))) warning = "overlap";
  }
  recent.set(key, {scope, diff, lines});
  if (recent.size > 100) recent.delete(recent.keys().next().value!);
  return warning;
}

export function verdictLabel(status: string, checks?: Record<string, unknown>) {
  switch (status) {
    case "verified": return "Verified fix";
    case "unverified":
      if (checks?.finding_removed === "timeout") return "Finding check timed out";
      if (checks?.finding_removed === "skipped") return "Finding check skipped";
      return "Review required";
    case "no_fix": return Object.values(checks ?? {}).includes("fail") ? "Patch rejected" : "No patch available";
    default: return status;
  }
}

/* ------------------------------------------------------------------ *
 * Diff parsing (unified diff with hunk headers preserved)
 * ------------------------------------------------------------------ */

type DiffLine =
  | { kind: "hunk"; header: string }
  | { kind: "context" | "addition" | "deletion"; content: string; oldLine?: number; newLine?: number };

export function parseDiff(diff: string): DiffLine[] {
  let oldLine = 0;
  let newLine = 0;
  const parsed: DiffLine[] = [];

  for (const rawLine of diff.split("\n")) {
    if (rawLine.startsWith("@@")) {
      const hunk = rawLine.match(/^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/);
      if (hunk) {
        oldLine = Number(hunk[1]);
        newLine = Number(hunk[3]);
      }
      parsed.push({ kind: "hunk", header: rawLine });
      continue;
    }
    if (rawLine.startsWith("+++ b/")) {
      parsed.push({ kind: "hunk", header: rawLine.slice(6).trimEnd() });
      continue;
    }
    if (!rawLine || rawLine.startsWith("diff ") || rawLine.startsWith("index ") ||
        rawLine.startsWith("--- a/") || rawLine.startsWith("\\ No newline")) continue;

    if (rawLine.startsWith("+")) {
      parsed.push({ kind: "addition", content: rawLine.slice(1), newLine });
      newLine += 1;
    } else if (rawLine.startsWith("-")) {
      parsed.push({ kind: "deletion", content: rawLine.slice(1), oldLine });
      oldLine += 1;
    } else {
      parsed.push({
        kind: "context",
        content: rawLine.startsWith(" ") ? rawLine.slice(1) : rawLine,
        oldLine,
        newLine,
      });
      oldLine += 1;
      newLine += 1;
    }
  }

  return parsed;
}
