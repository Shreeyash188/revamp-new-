import React, { useEffect, useMemo, useState, useCallback } from "react";
import {
  Wand2,
  X,
  Copy,
  Check,
  AlertTriangle,
  ChevronRight,
  Download,
  CircleDot,
  Loader2,
  ShieldCheck,
  FileCode2,
  Info,
} from "lucide-react";
import { highlightLine, languageForPath, type SyntaxLang } from "@/lib/syntax";
import { findingTitle, type Vulnerability } from "@/lib/findings";
import { severityTone } from "@/lib/severity";

import { API_BASE_URL, attemptSummaries, roleSummaries, forget, parseDiff, registerPatch, verdictLabel, type Progress } from "@/lib/aiFixApi";
import { useAIFixJob } from "@/hooks/useAIFixJob";
import { FixSignInRequired } from "@/lib/aiFixApi";
import { boundaryChecks, compareLimit, type BoundaryCheck } from "@/lib/boundaryReview";

export interface AIFixResult {
  roleHistory?: ReturnType<typeof roleSummaries>;
  attemptHistory?: ReturnType<typeof attemptSummaries>;
  fix_id?: string;
  success: boolean;
  vulnerability_analysis: string;
  code_analysis: string;
  fix_explanation: string;
  original_code: string;
  fixed_code: string;
  changes_made: string[];
  security_improvement: string;
  status?: "verified" | "unverified" | "no_fix" | string;
  diff?: string;
  verification_level?: string;
  verification_complete?: boolean;
  verification_evidence?: Record<string, { required: boolean; status: string }>;
  verification_reasons?: string[];
  checks?: Record<string, string>;
  check_details?: Record<string, string>;
  guardrails?: string[];
  critic?: { ok?: boolean | null; concerns?: string[] };
  confidence?: string;
  attempts?: number;
  model_used?: string;
}

/* ------------------------------------------------------------------ *
 * API payload normalisation
 * ------------------------------------------------------------------ */

function normalizeAIFixResult(value: unknown): AIFixResult {
  const data = (value && typeof value === "object" ? value : {}) as Record<string, unknown>;
  const asText = (key: string) => (typeof data[key] === "string" ? (data[key] as string) : "");
  const changes = Array.isArray(data.changes_made)
    ? data.changes_made.filter((change): change is string => typeof change === "string")
    : [];

  return {
    fix_id: asText("fix_id"),
    roleHistory: roleSummaries(data.orchestration),
    attemptHistory: attemptSummaries(data.attempt_history),
    success: data.success === true,
    verification_level: asText("verification_level"),
    verification_complete: data.verification_complete === true,
    verification_evidence: data.verification_evidence && typeof data.verification_evidence === "object"
      ? data.verification_evidence as AIFixResult["verification_evidence"] : undefined,
    verification_reasons: Array.isArray(data.verification_reasons)
      ? data.verification_reasons.filter((reason): reason is string => typeof reason === "string") : [],
    vulnerability_analysis: asText("vulnerability_analysis"),
    code_analysis: asText("code_analysis"),
    fix_explanation: asText("fix_explanation"),
    original_code: asText("original_code"),
    fixed_code: asText("fixed_code"),
    changes_made: changes,
    security_improvement: asText("security_improvement"),
    status: typeof data.status === "string" ? data.status : undefined,
    diff: typeof data.diff === "string" ? data.diff : undefined,
    checks: data.checks && typeof data.checks === "object" ? (data.checks as Record<string, string>) : undefined,
    check_details:
      data.check_details && typeof data.check_details === "object"
        ? (data.check_details as Record<string, string>)
        : undefined,
    guardrails: Array.isArray(data.guardrails)
      ? data.guardrails.filter((item): item is string => typeof item === "string")
      : undefined,
    critic: data.critic && typeof data.critic === "object" ? (data.critic as AIFixResult["critic"]) : undefined,
    confidence: typeof data.confidence === "string" ? data.confidence : undefined,
    attempts: typeof data.attempts === "number" ? data.attempts : undefined,
    model_used: typeof data.model_used === "string" ? data.model_used : undefined,
  };
}

/* ------------------------------------------------------------------ *
 * Small primitives
 * ------------------------------------------------------------------ */

function ConfidenceMeter({ value }: { value?: string }) {
  const level = (value ?? "low").toLowerCase();
  const filled = level === "high" ? 3 : level === "medium" ? 2 : 1;
  const tone = level === "high" ? "bg-success" : level === "medium" ? "bg-warning" : "bg-sev-high";
  return (
    <div className="flex items-center gap-2">
      <div className="flex items-center gap-1" role="img" aria-label={`Confidence ${level}`}>
        {[0, 1, 2].map((index) => (
          <span key={index} className={`h-1.5 w-4 rounded-sm ${index < filled ? tone : "bg-muted"}`} />
        ))}
      </div>
      <span className="text-xs capitalize text-muted-foreground">{level}</span>
    </div>
  );
}

function IconButton({
  onClick,
  label,
  children,
}: {
  onClick: () => void;
  label: string;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
    >
      {children}
    </button>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const handleCopy = () => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    });
  };
  return (
    <button
      onClick={handleCopy}
      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-muted"
    >
      {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? "Copied" : label}
    </button>
  );
}

function DownloadPatchButton({ patch, fileName }: { patch: string; fileName: string }) {
  const download = () => {
    const blob = new Blob([patch], { type: "text/x-patch;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${fileName.replace(/[\\/]/g, "_")}.patch`;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  };
  return (
    <button
      onClick={download}
      className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-muted"
    >
      <Download className="h-3.5 w-3.5" />
      .patch
    </button>
  );
}

/* ------------------------------------------------------------------ *
 * Pipeline loader
 * ------------------------------------------------------------------ */

function PipelineLoader({ filePath, job, cancel, cancelError }: {
  filePath: string; job: Progress; cancel: () => void; cancelError: string;
}) {
  const [elapsed, setElapsed] = useState(0);
  const stageList = React.useRef<HTMLOListElement>(null);
  useEffect(() => {
    const list = stageList.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [job.stage, job.stages?.length]);

  useEffect(() => {
    const started = job.created_at ? job.created_at * 1000 : Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [job.created_at]);

  const labels: Record<string, string> = {
    connecting: "Requesting a fix", processing: "Waiting for server checks",
    queued: "Queued", authorization: "Finding authorized", retrieval: "Loading scanned source",
    analysis: "Analyzing finding", context: "Building repository context",
    applying: "Applying edit to source copy", security: "Checking syntax and security",
    generation: "Generating candidate", repair: "Repairing candidate",
    planning: "Planning the repair", reviewing: "Reviewing the proposed edit",
    validation: "Validating candidate", baseline: "Testing original project",
    testing: "Testing patched project", reconnecting: "Reconnecting to job",
  };
  const history = job.stages ?? [];
  const stages = (history[history.length - 1] === job.stage ? history : [...history, job.stage])
    .map(stage => ({ label: labels[stage] ?? stage, meta: "" }));

  return (
    <div role="status" aria-live="polite" className="flex min-h-0 flex-1 items-center justify-center bg-background px-6 py-10">
      <div className="w-full max-w-lg">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md border border-primary/30 bg-primary/10 text-primary">
            <Loader2 className="h-4 w-4 animate-spin" />
          </div>
          <div className="min-w-0">
            <h3 className="text-sm font-semibold tracking-tight text-foreground">Generating remediation</h3>
            <p className="text-xs text-muted-foreground">
              Elapsed {String(Math.floor(elapsed / 60)).padStart(2, "0")}:{String(elapsed % 60).padStart(2, "0")}{job.attempts ? " · Attempt " + job.attempts + " · " + job.model : ""}
            </p>
          </div>
        </div>

        <ol ref={stageList} className="relative max-h-[35vh] overflow-y-auto border-l border-border pl-6">
          {stages.map((stage, index) => {
            const done = index < stages.length - 1;
            const active = !done;
            return (
              <li key={index} className="relative pb-5 last:pb-0">
                <span
                  className={`absolute -left-[27px] top-0.5 flex h-3 w-3 items-center justify-center rounded-full border ${
                    done
                      ? "border-success bg-success/20"
                      : active
                      ? "border-primary bg-primary/20"
                      : "border-border bg-background"
                  }`}
                >
                  {done ? <Check className="h-2 w-2 text-success" /> : active ? <CircleDot className="h-2 w-2 animate-pulse text-primary" /> : null}
                </span>
                <div className="flex items-baseline justify-between gap-3">
                  <p className={`text-sm ${done || active ? "text-foreground" : "text-muted-foreground"}`}>{stage.label}</p>
                  <p className="shrink-0 font-mono text-[11px] text-muted-foreground">{stage.meta}</p>
                </div>
              </li>
            );
          })}
        </ol>
        {Object.entries(job.checks ?? {}).map(([name, status]) =>
          <p key={name} className="text-xs text-muted-foreground">{name} · {status}</p>)}
        {job.job_id && <div className="flex items-center justify-between gap-3 text-xs">
          <span>{cancelError || "You can close this window and return to the finding."}</span>
          <button type="button" className="rounded border border-border px-3 py-2" onClick={cancel}>Cancel job</button>
        </div>}

        <div className="mt-6 flex items-center gap-2 border-t border-border pt-4">
          <FileCode2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          <p className="truncate font-mono text-xs text-muted-foreground" title={filePath}>
            {filePath}
          </p>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Diff panel
 * ------------------------------------------------------------------ */

function DiffPanel({
  diff,
  originalCode,
  fixedCode,
  filePath,
}: {
  diff?: string;
  originalCode: string;
  fixedCode: string;
  filePath: string;
}) {
  const files = diff?.match(/^\+\+\+ b\//gm)?.length ?? 0;
  const parsed = useMemo(() => (diff?.trim() ? parseDiff(diff) : []), [diff]);
  const additions = parsed.filter((line) => line.kind === "addition").length;
  const deletions = parsed.filter((line) => line.kind === "deletion").length;
  const lang = useMemo<SyntaxLang>(() => languageForPath(filePath), [filePath]);

  const codePanel = (code: string, tone: "before" | "after") => (
    <div className="flex min-h-0 flex-col">
      <div
        className={`flex items-center justify-between border-b px-4 py-2 text-[10px] font-semibold uppercase tracking-widest ${
          tone === "before" ? "border-destructive/25 bg-destructive/5 text-destructive" : "border-success/25 bg-success/5 text-success"
        }`}
      >
        <span>{tone === "before" ? "Vulnerable" : "Patched"}</span>
        <span className="font-mono tracking-normal opacity-70">{code.split("\n").length} lines</span>
      </div>
      <div className="max-h-[320px] overflow-auto">
        <table className="w-full border-collapse font-mono text-xs leading-5">
          <tbody>
            {code.split("\n").map((line, index) => (
              <tr key={index} className="hover:bg-muted/40">
                <td className="w-12 select-none border-r border-border px-3 text-right text-muted-foreground/50">
                  {index + 1}
                </td>
                <td className={`whitespace-pre px-4 ${tone === "before" ? "text-muted-foreground" : "text-foreground"}`}>
                  {highlightLine(line, lang)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <div className="flex flex-shrink-0 items-center gap-3 border-b border-border bg-card/50 px-5 py-2.5">
        <span className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">Patch</span>
        <span className="truncate font-mono text-xs text-muted-foreground" title={filePath}>
          {files > 1 ? files + " files · Review together" : filePath}
        </span>
        <div className="ml-auto flex items-center gap-3 font-mono text-[11px]">
          <span className="text-success">+{additions}</span>
          <span className="text-destructive">-{deletions}</span>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto bg-background">
        {parsed.length > 0 ? (
          <table className="w-full min-w-[720px] border-collapse font-mono text-xs leading-6">
            <tbody>
              {parsed.map((line, index) => {
                if (line.kind === "hunk") {
                  return (
                    <tr key={`hunk-${index}`} className="bg-muted/60">
                      <td colSpan={4} className="border-y border-border px-4 py-1 text-[11px] text-muted-foreground">
                        {line.header}
                      </td>
                    </tr>
                  );
                }
                const isAdd = line.kind === "addition";
                const isDel = line.kind === "deletion";
                return (
                  <tr
                    key={`${index}-${line.content}`}
                    className={`group ${
                      isAdd
                        ? "bg-success/[0.07]"
                        : isDel
                        ? "bg-destructive/[0.07]"
                        : "hover:bg-muted/30"
                    }`}
                  >
                    <td className="w-12 select-none border-r border-border px-3 text-right text-muted-foreground/45">{line.oldLine ?? ""}</td>
                    <td className="w-12 select-none border-r border-border px-3 text-right text-muted-foreground/45">{line.newLine ?? ""}</td>
                    <td
                      className={`w-8 select-none text-center font-semibold ${
                        isAdd ? "text-success" : isDel ? "text-destructive" : "text-muted-foreground/30"
                      }`}
                    >
                      {isAdd ? "+" : isDel ? "−" : ""}
                    </td>
                    <td className={`whitespace-pre px-2 pr-6 ${isAdd ? "text-foreground" : isDel ? "text-foreground/70" : "text-foreground/80"}`}>
                      {highlightLine(line.content, lang)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <div className="grid grid-cols-1 divide-y divide-border lg:grid-cols-2 lg:divide-x lg:divide-y-0">
            {codePanel(originalCode, "before")}
            {codePanel(fixedCode, "after")}
          </div>
        )}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Inspector rail (verdict, checks, rationale)
 * ------------------------------------------------------------------ */

function SectionTitle({ children, hint }: { children: React.ReactNode; hint?: string }) {
  return (
    <div className="mb-3">
      <h4 className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">{children}</h4>
      {hint && <p className="mt-1 text-xs leading-5 text-muted-foreground/80">{hint}</p>}
    </div>
  );
}

function LimitReview({ check }: { check: BoundaryCheck }) {
  const [input, setInput] = useState("");
  const result = compareLimit(check, input);
  return (
    <div className="space-y-2 text-xs leading-5">
      <p className="break-words">Line {check.line} · <code>{check.expression}</code> has a proposed {check.side} of <strong>{check.limit}</strong>.</p>
      <label className="block">
        Intended {check.side} for <code>{check.expression}</code> (inclusive)
        <input type="text" autoComplete="off" value={input}
          onChange={event => setInput(event.target.value)}
          placeholder="Enter a whole number"
          className="mt-1 w-full rounded-md border bg-background px-2 py-1.5 text-foreground" />
      </label>
      <p role="status" className={result.status === "conflict" ? "text-warning" : "text-muted-foreground"}>
        {!input.trim() ? "Test " + [check.limit - 1, check.limit, check.limit + 1].join(", ") + "."
          : result.status === "invalid" ? "Enter a whole number with up to 15 digits."
          : result.status === "match" ? "This comparison matches the limit you entered."
          : "Check " + check.expression + " = " + result.witness + ". This comparison " +
            (result.rejected ? "rejects a value inside your limit." : "allows a value outside your limit.")}
      </p>
    </div>
  );
}

function BoundaryReview({ diff }: { diff: string }) {
  const checks = useMemo(() => boundaryChecks(diff), [diff]);
  if (!checks.length) return null;
  return (
    <section className="space-y-4 px-5 py-4">
      <SectionTitle hint="Optional check for integer limits. Each comparison is checked separately in this tab. The patch and verdict stay unchanged.">
        Check boundary values
      </SectionTitle>
      {checks.map((check, index) => <LimitReview key={index} check={check} />)}
    </section>
  );
}

function InspectorRail({ result, vulnerability }: { result: AIFixResult; vulnerability: Vulnerability }) {
  const evidence = result.verification_evidence ?? {};
  const status = result.status ?? "no_fix";
  const verdict = {
    verified: { chip: "bg-success/10 text-success border-success/25" },
    unverified: { chip: "bg-warning/10 text-warning border-warning/25" },
    no_fix: { chip: "bg-destructive/10 text-destructive border-destructive/25" },
  }[status] ?? { chip: "bg-muted text-muted-foreground border-border" };

  const checkEntries = Object.entries({
    ...result.checks,
    ...Object.fromEntries(Object.entries(evidence).map(([key, item]) => [key, item?.status ?? "skipped"])),
  });
  const details = result.check_details ?? {};

  return (
    <div className="divide-y divide-border">
      <section className="px-5 py-5">
        <SectionTitle hint="Confidence is derived from the verification stage, not the model.">Verdict</SectionTitle>
        <div className={`inline-flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm font-medium ${verdict.chip}`}>
          {status === "verified" ? <ShieldCheck className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
          {verdictLabel(status, result.checks)}
        </div>
        {status === "verified" && <p className="mt-3 text-xs">Reviewer approval is still required.</p>}
        {status === "unverified" && (
          <div className="mt-3 text-xs leading-5 text-warning">
            <p>Review this patch before applying it. Confirm that normal use still works and unsafe input is handled safely.</p>
            {result.verification_reasons?.map((reason, index) => <p key={index}>{reason}</p>)}
          </div>
        )}
        <div className="mt-4 space-y-3">
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">Confidence</span>
            <ConfidenceMeter value={status === "unverified" ? "low" : result.confidence} />
          </div>
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">Attempts</span>
            <span className="font-mono text-xs text-foreground">{result.attempts ?? 0}</span>
          </div>
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">Patch model</span>
            <span className="max-w-[180px] truncate font-mono text-xs text-foreground" title={result.model_used}>
              {result.model_used || "—"}
            </span>
          </div>
          {result.roleHistory?.map(({ role, outcome, model }) => (
            <div key={role} className="flex items-start justify-between gap-3 text-xs">
              <span className="text-muted-foreground">{role}</span>
              <div className="min-w-0 text-right">
                <p className="font-medium text-foreground">{outcome}</p>
                {model && <p className="mt-1 break-all font-mono text-[11px] text-muted-foreground">{model}</p>}
              </div>
            </div>
          ))}
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs text-muted-foreground">Rule</span>
            <span className="max-w-[200px] truncate font-mono text-xs text-foreground" title={vulnerability.rule_id}>
              {vulnerability.rule_id}
            </span>
          </div>
        </div>
      </section>

      {result.diff && <BoundaryReview key={result.diff} diff={result.diff} />}
      {!!result.attemptHistory?.length && (
        <details className="px-5 py-4" open={status === "no_fix"}>
          <summary className="cursor-pointer text-sm font-medium">Repair history</summary>
          <ol className="mt-3 space-y-3 text-xs leading-5">
            {result.attemptHistory.map((entry, index) => (
              <li key={index}>
                <span className="font-medium">{index + 1}. {entry.label}</span>
                {entry.selected && <span className="ml-2 text-primary">Selected</span>}
                <p className="text-muted-foreground">{entry.message}</p>
                {entry.failed && <p className="text-destructive">Failed checks — {entry.failed}</p>}
              </li>
            ))}
          </ol>
        </details>
      )}
      <section className="px-5 py-5">
        <SectionTitle hint="Automated checks executed against the candidate patch.">Verification</SectionTitle>
        {checkEntries.length > 0 ? (
          <ul className="space-y-2">
            {checkEntries.map(([key, value]) => {
              const normalized = String(value).toLowerCase();
              const passed = normalized === "pass" || normalized === "passed" || normalized === "ok";
              const skipped = normalized === "skip" || normalized === "skipped";
              return (
                <li key={key} className="flex items-start justify-between gap-3">
                  <span className="min-w-0 flex-1">
                    <span className="block text-xs capitalize text-foreground/85">{key.replace(/_/g, " ")}{(evidence[key]?.required) && <span className="ml-2 text-[10px] text-muted-foreground">Required</span>}</span>
                    {details[key] && (
                      <span className="mt-0.5 block text-[11px] leading-4 text-muted-foreground">{details[key]}</span>
                    )}
                  </span>
                  <span
                    className={`mt-0.5 shrink-0 rounded border px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase tracking-wider ${
                      passed
                        ? "border-success/25 bg-success/10 text-success"
                        : skipped
                        ? "border-border bg-muted text-muted-foreground"
                        : "border-warning/25 bg-warning/10 text-warning"
                    }`}
                  >
                    {passed ? "Pass" : skipped ? "Skipped" : normalized.replace(/_/g, " ")}
                  </span>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-xs text-muted-foreground">{status === "no_fix" ? "No patch reached verification." : "No automated checks were returned for this candidate."}</p>
        )}

        {result.critic?.ok === false && (
          <div className="mt-4 flex gap-2.5 rounded-md border border-warning/25 bg-warning/5 p-3">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-warning" />
            <div>
              <p className="text-xs font-medium text-warning">Critic flagged this patch</p>
              <p className="mt-1 text-[11px] leading-4 text-muted-foreground">
                {(result.critic.concerns ?? []).join(" · ") || "Needs human review before merging."}
              </p>
            </div>
          </div>
        )}

        {(result.guardrails?.length ?? 0) > 0 && (
          <div className="mt-4 flex gap-2.5 rounded-md border border-border bg-muted/40 p-3">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
            <div>
              <p className="text-xs font-medium text-foreground">Guardrails</p>
              <p className="mt-1 text-[11px] leading-4 text-muted-foreground">{(result.guardrails ?? []).join(" · ")}</p>
            </div>
          </div>
        )}
      </section>

      <section className="px-5 py-5">
        <SectionTitle hint={status === "no_fix" ? "No code was applied." : "How the proposed change closes the finding."}>
          {status === "no_fix" ? "Request details" : "Rationale"}
        </SectionTitle>
        <div className="space-y-4">
          {result.vulnerability_analysis && (
            <div>
              <p className="text-xs font-medium text-foreground">Analysis</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{result.vulnerability_analysis}</p>
            </div>
          )}
          {result.code_analysis && (
            <div>
              <p className="text-xs font-medium text-foreground">Code context</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{result.code_analysis}</p>
            </div>
          )}
          {status !== "no_fix" && result.fix_explanation && (
            <div>
              <p className="text-xs font-medium text-foreground">Proposed change</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{result.fix_explanation}</p>
            </div>
          )}
          {status !== "no_fix" && result.changes_made.length > 0 && (
            <div>
              <p className="text-xs font-medium text-foreground">Change summary</p>
              <ul className="mt-2 space-y-1.5">
                {result.changes_made.map((change, index) => (
                  <li key={index} className="flex gap-2.5 text-xs leading-5 text-muted-foreground">
                    <span className="font-mono text-muted-foreground/60">{String(index + 1).padStart(2, "0")}</span>
                    <span>{change}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          {result.security_improvement && (
            <div>
              <p className="text-xs font-medium text-foreground">Security impact</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{result.security_improvement}</p>
            </div>
          )}
          {!result.vulnerability_analysis &&
            !result.code_analysis &&
            !result.fix_explanation &&
            result.changes_made.length === 0 && (
              <p className="text-xs text-muted-foreground">No written rationale was returned for this candidate.</p>
            )}
        </div>
      </section>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Modal
 * ------------------------------------------------------------------ */

export function AIFixButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      onClick={onClick}
      className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground transition-colors hover:bg-primary/90"
    >
      <Wand2 className="h-3.5 w-3.5" />
      <span>Fix with AI</span>
    </button>
  );
}

export function AIFixModal({
  vulnerability,
  scanId,
  repoOwner,
  repoName,
  onClose,
}: {
  vulnerability: Vulnerability;
  scanId: string;
  repoOwner: string;
  repoName: string;
  onClose: () => void;
}) {
  const [isLoading, setIsLoading] = useState(true);
  const [result, setResult] = useState<AIFixResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<"accepted" | "rejected" | null>(null);
  const [feedbackError, setFeedbackError] = useState<string | null>(null);
  const [sendingFeedback, setSendingFeedback] = useState(false);
  const { run, progress, cancel, cancelError } = useAIFixJob();
  const jobKey = JSON.stringify(["ai-fix", "execution-v13", repoOwner, repoName, scanId, vulnerability.id,
    vulnerability.rule_id, vulnerability.location.file, vulnerability.location.start_line, vulnerability.location.end_line]);
  const [collision, setCollision] = useState("");
  const [retryCount, setRetryCount] = useState(0);
  const [signIn, setSignIn] = useState(false);
  const requestBody = JSON.stringify({
    vulnerability, scan_id: scanId, finding_id: vulnerability.id,
    repo_owner: repoOwner, repo_name: repoName, file_path: vulnerability.location.file,
  });
  const dialogRef = React.useRef<HTMLDivElement>(null);
  const closeButtonRef = React.useRef<HTMLButtonElement>(null);
  const onCloseRef = React.useRef(onClose);
  onCloseRef.current = onClose;

  const severity = severityTone(vulnerability.severity);

  const requestFix = useCallback(
    async (signal: AbortSignal) => {
      setIsLoading(true);
      setResult(null);
      setError(null);
      setSignIn(false);
      setFeedback(null);
      setFeedbackError(null);

      try {
        const data = await run(requestBody, jobKey, retryCount > 0, signal);
        if (signal.aborted) return;
        if (!data || typeof data !== "object") throw new Error("Unexpected response format from server");
        const review = normalizeAIFixResult(data);
        setCollision(registerPatch(JSON.stringify([repoOwner, repoName, scanId, vulnerability.location.file]),
          jobKey, review.diff ?? ""));
        setResult(review);
      } catch (err: unknown) {
        if (signal.aborted || (err instanceof DOMException && err.name === "AbortError")) return;
        setSignIn(err instanceof FixSignInRequired);
        if (err instanceof Error) setError(err.message);
        else setError(typeof err === "string" ? err : "An unexpected error occurred");
      } finally {
        if (!signal.aborted) setIsLoading(false);
      }
    },
    [repoName, repoOwner, scanId, vulnerability.location.file, requestBody, jobKey, run, retryCount]
  );

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => requestFix(controller.signal), 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [requestFix, retryCount]);

  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeButtonRef.current?.focus();

    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = dialogRef.current?.querySelectorAll<HTMLElement>(
        'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (!focusable?.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = previousOverflow;
      document.removeEventListener("keydown", onKeyDown);
      previousFocus?.focus();
    };
  }, []);

  const sendFeedback = async (accepted: boolean) => {
    if (sendingFeedback || !result) return;
    setSendingFeedback(true);
    setFeedbackError(null);
    try {
      const res = await fetch(`${API_BASE_URL}/api/ai/fix-feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({
          repo_owner: repoOwner,
          repo_name: repoName,
          file_path: vulnerability.location.file,
          rule_id: vulnerability.rule_id,
          start_line: vulnerability.location.start_line,
          accepted,
          fix_id: result.fix_id,
          status: result.status ?? "",
          confidence: result.confidence ?? "",
          model_used: result.model_used ?? "",
          attempts: result.attempts ?? 0,
        }),
      });
      if (!res.ok) throw new Error(`Feedback could not be saved (${res.status})`);
      setFeedback(accepted ? "accepted" : "rejected");
    } catch (err) {
      setFeedbackError(err instanceof Error ? err.message : "Feedback could not be saved");
    } finally {
      setSendingFeedback(false);
    }
  };

  const hasPatch = Boolean(result?.diff?.trim() || result?.fixed_code?.trim());
  const patchText = result?.diff ?? "";

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/70 p-0 backdrop-blur-sm sm:p-4 lg:p-8">
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="ai-fix-title"
        aria-describedby="ai-fix-summary"
        className="flex h-[100dvh] w-full max-w-[1400px] flex-col overflow-hidden border border-border bg-background shadow-2xl sm:h-[min(94vh,940px)] sm:rounded-xl"
      >
        {/* ── Title bar ─────────────────────────────────────────────── */}
        <header className="flex h-12 flex-shrink-0 items-center gap-3 border-b border-border bg-card/60 px-4">
          <span className="flex h-6 items-center rounded border border-border bg-background px-2 font-mono text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">
            ai-fix
          </span>
          <nav aria-label="Location" className="flex min-w-0 flex-1 items-center gap-1.5 text-xs text-muted-foreground">
            <span className="shrink-0 font-mono">{repoOwner}/{repoName}</span>
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground/50" />
            <span className="truncate font-mono" title={vulnerability.location.file}>
              {vulnerability.location.file}
            </span>
            <span className="shrink-0 font-mono">:{vulnerability.location.start_line}</span>
          </nav>
          <IconButton onClick={onClose} label="Close">
            <X className="h-4 w-4" />
          </IconButton>
        </header>

        {/* ── Finding summary ───────────────────────────────────────── */}
        <section className="relative flex flex-shrink-0 flex-col gap-2 border-b border-border bg-background px-5 py-4">
          <span className={`absolute left-0 top-0 h-full w-[3px] ${severity.solid}`} aria-hidden="true" />
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 pl-4">
            <h2 id="ai-fix-title" className="min-w-0 truncate text-sm font-semibold tracking-tight text-foreground">
              {findingTitle(vulnerability)}
            </h2>
            <span className={`rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-widest ${severity.bg} ${severity.text} ${severity.border}`}>
              {severity.label}
            </span>
            <span className="max-w-full truncate font-mono text-[11px] text-muted-foreground" title={vulnerability.rule_id}>
              {vulnerability.rule_id}
            </span>
            {vulnerability.cwe?.map((cwe) => (
              <span key={cwe} title={cwe} className="max-w-full truncate rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[10px] text-muted-foreground">
                {cwe.toUpperCase().startsWith("CWE-") ? cwe : `CWE-${cwe}`}
              </span>
            ))}
            <span className="font-mono text-[11px] text-muted-foreground/70">{vulnerability.scanner}</span>
          </div>
          <p id="ai-fix-summary" className="max-w-5xl pl-4 text-sm leading-relaxed text-muted-foreground">
            {vulnerability.message}
          </p>
        </section>

        {/* ── Body ──────────────────────────────────────────────────── */}
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden md:flex-row">
          {isLoading ? (
            <PipelineLoader filePath={vulnerability.location.file} job={progress} cancel={cancel} cancelError={cancelError} />
          ) : error ? (
            <div role="alert" className="flex flex-1 flex-col items-center justify-center p-8 text-center">
              <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-md border border-destructive/30 bg-destructive/10 text-destructive">
                <AlertTriangle className="h-5 w-5" />
              </div>
              <p className="mb-2 text-sm font-semibold text-foreground">Generation failed</p>
              <p className="max-w-md break-words text-sm leading-6 text-destructive">{error}</p>
              <p className="mt-3 max-w-md text-xs leading-5 text-muted-foreground">
                {signIn ? "Reopen this finding after signing in." : "The finding and your repository are unchanged. You can retry from here."}
              </p>
              <button
                onClick={() => {
                  if (signIn) {
                    window.location.assign(API_BASE_URL + "/auth/github/login?redirect_to=" +
                      encodeURIComponent(window.location.origin + window.location.pathname));
                  } else setRetryCount((count) => count + 1);
                }}
                className="mt-5 inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground transition-colors hover:bg-primary/90"
              >
                {signIn ? "Sign in with GitHub" : "Retry generation"}
              </button>
            </div>
          ) : result ? (
            <>
              <section className="flex min-h-0 flex-1 flex-col overflow-hidden">
                {hasPatch && collision && (
                  <p role="status" className="shrink-0 border-b px-4 py-2 text-sm text-warning">
                    {collision === "duplicate"
                      ? "Same patch as another finding in this scan. Apply it only once."
                      : "This edit overlaps another proposal in this scan. Review both before applying either."}
                  </p>
                )}
                {hasPatch ? (
                  <DiffPanel
                    diff={result.diff}
                    originalCode={result.original_code}
                    fixedCode={result.fixed_code}
                    filePath={vulnerability.location.file}
                  />
                ) : (
                  <div className="min-h-0 flex-1 overflow-y-auto bg-background px-6 py-8">
                    <div className="mx-auto flex min-h-full max-w-xl flex-col justify-center gap-4">
                      <div role="status" className="flex items-start gap-3">
                        <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-warning" />
                        <div>
                          <h3 className="text-sm font-semibold text-foreground">{verdictLabel("no_fix", result.checks)}</h3>
                          <p className="mt-1 break-words text-sm leading-6 text-muted-foreground">
                            {result.vulnerability_analysis || result.verification_reasons?.[0] ||
                              result.changes_made[0] || "The model did not return an applicable edit."}
                          </p>
                        </div>
                      </div>
                      {result.fix_explanation && (
                        <section className="rounded-md border border-border bg-card px-5 py-4">
                          <h4 className="text-sm font-semibold">Manual repair guidance</h4>
                          <p className="mt-2 whitespace-pre-line text-sm leading-6">{result.fix_explanation}</p>
                          <p className="mt-3 text-xs leading-5 text-muted-foreground">
                            This guidance comes from the rule library. It has not been tested against your project.
                          </p>
                        </section>
                      )}
                    </div>
                  </div>
                )}
              </section>

              <aside
                aria-label="Fix details"
                className="flex max-h-[45%] w-full shrink-0 flex-col overflow-y-auto border-t border-border bg-card/30 md:max-h-none md:w-[340px] md:border-l md:border-t-0 xl:w-[380px]"
              >
                <InspectorRail result={result} vulnerability={vulnerability} />
              </aside>
            </>
          ) : null}
        </div>

        {/* ── Action bar ────────────────────────────────────────────── */}
        {result && !isLoading && !error && (
          <footer className="flex flex-shrink-0 flex-col gap-3 border-t border-border bg-card/60 px-4 py-2.5 sm:flex-row sm:items-center sm:justify-between sm:px-5">
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              {progress.updated_at && progress.created_at && (
                <span>{Math.max(0, progress.updated_at - progress.created_at).toFixed(1)} s</span>
              )}
              {!hasPatch ? <span>Review required</span> : feedback ? (
                <span className={`inline-flex items-center gap-1.5 ${feedback === "accepted" ? "text-success" : "text-warning"}`}>
                  <Check className="h-3.5 w-3.5" />
                  {feedback === "accepted" ? "Marked useful" : "Marked for review"}
                </span>
              ) : (
                <>
                  <span className="hidden sm:inline">Was this fix useful?</span>
                  <button
                    onClick={() => sendFeedback(false)}
                    disabled={sendingFeedback}
                    className="rounded border border-border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
                  >
                    Not useful
                  </button>
                  <button
                    onClick={() => sendFeedback(true)}
                    disabled={sendingFeedback}
                    className="rounded border border-border px-2.5 py-1 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
                  >
                    Useful
                  </button>
                </>
              )}
              {feedbackError && <span className="text-destructive">{feedbackError}</span>}
            </div>

            <div className="flex items-center gap-2">
              <button className="text-xs text-primary" onClick={() => {
                forget(jobKey);
                setRetryCount(count => count + 1);
              }}>{hasPatch ? "Regenerate" : "Try again"}</button>
              {hasPatch ? (
                <>
                  {patchText && <DownloadPatchButton patch={patchText} fileName={vulnerability.location.file} />}
                  <CopyButton text={result.diff || result.fixed_code} label={result.diff ? "Copy diff" : "Copy fix"} />
                </>
              ) : (
                <span className="text-xs text-muted-foreground">No file changes</span>
              )}
            </div>
          </footer>
        )}
      </div>
    </div>
  );
}
