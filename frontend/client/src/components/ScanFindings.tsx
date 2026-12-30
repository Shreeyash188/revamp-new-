import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  X,
  Search,
  Copy,
  Check,
  Eye,
  FileCode2,
  ExternalLink,
  Wand2,
  ShieldCheck,
  ShieldAlert,
  ChevronRight,
  AlertTriangle,
  SearchX,
} from "lucide-react";
import { AIFixButton, AIFixModal } from "@/components/AIFixReview";
import { highlightLine, languageForPath } from "@/lib/syntax";
import { SEVERITY_ORDER, severityTone } from "@/lib/severity";
import {
  compactFilePath,
  cweParts,
  findingTitle,
  normalizeDashboardVulnerability,
  type ScanResult,
  type Vulnerability,
} from "@/lib/findings";

export type { ScanResult, SeveritySummary, Vulnerability } from "@/lib/findings";

/** Renders markdown-ish links and inline code inside a finding message. */
function FindingDescription({ text }: { text: string }) {
  const tokenPattern = /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)|`([^`]+)`/g;
  const content: React.ReactNode[] = [];
  let cursor = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = tokenPattern.exec(text)) !== null) {
    if (match.index > cursor) content.push(text.slice(cursor, match.index));
    if (match[1] && match[2]) {
      content.push(
        <a
          key={`link-${key++}`}
          href={match[2]}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-primary underline underline-offset-4 hover:opacity-80"
        >
          {match[1]}
          <ExternalLink className="h-3 w-3" />
        </a>
      );
    } else if (match[3]) {
      content.push(
        <code key={`code-${key++}`} className="rounded bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground">
          {match[3]}
        </code>
      );
    }
    cursor = match.index + match[0].length;
  }

  if (cursor < text.length) content.push(text.slice(cursor));
  return <>{content.length ? content : text}</>;
}

/* ------------------------------------------------------------------ *
 * Primitives
 * ------------------------------------------------------------------ */

function SeverityChip({ severity, className = "" }: { severity: string; className?: string }) {
  const tone = severityTone(severity);
  return (
    <span
      className={`inline-flex shrink-0 items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${tone.bg} ${tone.text} ${tone.border} ${className}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${tone.solid}`} />
      {tone.label}
    </span>
  );
}

function CweChip({ value }: { value: string }) {
  const { id, name } = cweParts(value);
  return (
    <span
      title={name ? `${id} ${name}` : id}
      className="inline-flex max-w-[24rem] items-center gap-1.5 rounded border border-border bg-muted px-2 py-1 text-[11px]"
    >
      <span className="font-mono text-muted-foreground">{id}</span>
      {name && <span className="truncate text-foreground/90">{name}</span>}
    </span>
  );
}

function MetaChip({ children, title }: { children: React.ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className="inline-flex max-w-[22rem] items-center truncate rounded border border-border bg-muted px-2 py-1 font-mono text-[11px] text-muted-foreground"
    >
      {children}
    </span>
  );
}

function IconButton({
  onClick,
  label,
  children,
  className = "",
}: {
  onClick: () => void;
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <button
      onClick={onClick}
      aria-label={label}
      title={label}
      className={`inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground ${className}`}
    >
      {children}
    </button>
  );
}

function SeverityDistribution({ counts }: { counts: { severity: string; count: number }[] }) {
  const total = counts.reduce((sum, entry) => sum + entry.count, 0);
  if (!total) return null;

  return (
    <div className="hidden min-w-[220px] flex-col gap-1.5 lg:flex">
      <div className="flex h-1.5 w-full overflow-hidden rounded-full bg-muted">
        {counts
          .filter((entry) => entry.count > 0)
          .map((entry) => (
            <span
              key={entry.severity}
              title={`${severityTone(entry.severity).label}: ${entry.count}`}
              className={`${severityTone(entry.severity).solid} h-full`}
              style={{ width: `${(entry.count / total) * 100}%` }}
            />
          ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-muted-foreground">
        {counts
          .filter((entry) => entry.count > 0)
          .map((entry) => (
            <span key={entry.severity} className="inline-flex items-center gap-1.5">
              <span className={`h-1.5 w-1.5 rounded-full ${severityTone(entry.severity).solid}`} />
              {severityTone(entry.severity).label}
              <span className="font-mono text-foreground/80">{entry.count}</span>
            </span>
          ))}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Code evidence
 * ------------------------------------------------------------------ */

function CodeEvidence({ vulnerability }: { vulnerability: Vulnerability }) {
  const [copied, setCopied] = useState(false);
  const snippet = vulnerability.code_snippet;
  const lang = languageForPath(vulnerability.location.file);

  if (!snippet) return null;

  const lines = snippet.split("\n");
  const startLine = vulnerability.location.start_line;
  const endLine = vulnerability.location.end_line;

  const copy = () => {
    navigator.clipboard.writeText(snippet).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    });
  };

  return (
    <section className="overflow-hidden rounded-lg border border-border bg-card">
      <div className="flex items-center gap-3 border-b border-border bg-muted/40 px-4 py-2.5">
        <FileCode2 className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
        <span className="min-w-0 flex-1 truncate font-mono text-xs text-muted-foreground" title={vulnerability.location.file}>
          {vulnerability.location.file}
        </span>
        <span className="shrink-0 rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
          L{startLine}-{endLine}
        </span>
        <button
          onClick={copy}
          className="inline-flex shrink-0 items-center gap-1.5 rounded px-2 py-1 text-[11px] text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-success" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full border-collapse font-mono text-xs leading-6">
          <tbody>
            {lines.map((line, index) => {
              const lineNumber = startLine + index;
              const flagged = lineNumber >= startLine && lineNumber <= endLine;
              return (
                <tr key={`${index}-${line}`} className={flagged ? "bg-destructive/[0.07]" : "hover:bg-muted/30"}>
                  <td
                    className={`w-14 select-none border-r border-border px-3 text-right ${
                      flagged ? "text-destructive/80" : "text-muted-foreground/50"
                    }`}
                  >
                    {lineNumber}
                  </td>
                  <td className={`whitespace-pre px-4 ${flagged ? "text-foreground" : "text-foreground/80"}`}>
                    {highlightLine(line, lang)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ *
 * Finding metadata
 * ------------------------------------------------------------------ */

function MetadataGrid({ vulnerability }: { vulnerability: Vulnerability }) {
  const rows: { label: string; value: React.ReactNode }[] = [
    { label: "Severity", value: <SeverityChip severity={vulnerability.severity} /> },
    { label: "Scanner", value: <span className="font-mono text-sm text-foreground">{vulnerability.scanner}</span> },
    {
      label: "CWE",
      value: vulnerability.cwe?.length ? (
        <span className="flex flex-wrap gap-1.5">
          {vulnerability.cwe.map((cwe) => (
            <CweChip key={cwe} value={cwe} />
          ))}
        </span>
      ) : (
        <span className="text-sm text-muted-foreground">Not classified</span>
      ),
    },
    {
      label: "OWASP",
      value: vulnerability.owasp?.length ? (
        <span className="flex flex-wrap gap-1.5">
          {vulnerability.owasp.map((entry) => (
            <span key={entry} className="rounded border border-border bg-muted px-1.5 py-0.5 font-mono text-[11px] text-foreground">
              {entry}
            </span>
          ))}
        </span>
      ) : (
        <span className="text-sm text-muted-foreground">Not mapped</span>
      ),
    },
    {
      label: "Location",
      value: (
        <span className="truncate font-mono text-[11px] text-foreground" title={`${vulnerability.location.file}:${vulnerability.location.start_line}`}>
          {vulnerability.location.file}:{vulnerability.location.start_line}
        </span>
      ),
    },
    {
      label: "Rule",
      value: (
        <span className="truncate font-mono text-[11px] text-foreground" title={vulnerability.rule_id}>
          {vulnerability.rule_id}
        </span>
      ),
    },
  ];

  return (
    <dl className="grid grid-cols-1 gap-px overflow-hidden rounded-lg border border-border bg-border sm:grid-cols-2">
      {rows.map((row) => (
        <div key={row.label} className="bg-card px-4 py-3">
          <dt className="text-[10px] font-semibold uppercase tracking-widest text-muted-foreground">{row.label}</dt>
          <dd className="mt-1.5 flex min-w-0 items-center text-sm">{row.value}</dd>
        </div>
      ))}
    </dl>
  );
}

/* ------------------------------------------------------------------ *
 * Code viewer (full file)
 * ------------------------------------------------------------------ */

function CodeViewerModal({
  vulnerability,
  repoOwner,
  repoName,
  onClose,
  onFixWithAI,
}: {
  vulnerability: Vulnerability;
  repoOwner: string;
  repoName: string;
  onClose: () => void;
  onFixWithAI: () => void;
}) {
  const [fileContent, setFileContent] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const lineRefs = React.useRef<Record<number, HTMLTableRowElement | null>>({});

  const startLine = vulnerability.location.start_line;
  const endLine = vulnerability.location.end_line;
  const lang = languageForPath(vulnerability.location.file);

  useEffect(() => {
    const fetchFile = async () => {
      setLoading(true);
      setError(null);
      try {
        const encodedPath = encodeURIComponent(vulnerability.location.file);
        const res = await fetch(
          `${API_BASE_URL}/api/github/repos/${repoOwner}/${repoName}/file-content?path=${encodedPath}&ref=main`,
          { credentials: "include" }
        );
        if (!res.ok) {
          const e = await res.json().catch(() => ({ detail: res.statusText }));
          throw new Error(e.detail || "Failed to load file");
        }
        const data = await res.json();
        setFileContent(data.content);
      } catch (err: any) {
        setError(err.message || "Could not load file content");
      } finally {
        setLoading(false);
      }
    };
    fetchFile();
  }, [vulnerability.location.file, repoOwner, repoName]);

  useEffect(() => {
    if (fileContent && lineRefs.current[startLine]) {
      setTimeout(() => {
        lineRefs.current[startLine]?.scrollIntoView({ behavior: "smooth", block: "center" });
      }, 100);
    }
  }, [fileContent, startLine]);

  const tone = severityTone(vulnerability.severity);
  const lines = fileContent ? fileContent.split("\n") : [];
  const fileParts = vulnerability.location.file.split("/");

  return (
    <div className="fixed inset-0 z-[70] flex flex-col bg-background text-foreground">
      <div className="flex h-12 flex-shrink-0 items-center gap-3 border-b border-border bg-card/60 px-4">
        <div className="flex min-w-0 flex-1 items-center gap-1 overflow-hidden text-xs text-muted-foreground">
          <span className="shrink-0 font-mono font-medium text-foreground">
            {repoOwner}/{repoName}
          </span>
          {fileParts.map((part, index) => (
            <React.Fragment key={`${part}-${index}`}>
              <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted-foreground/40" />
              <span
                className={`truncate font-mono ${
                  index === fileParts.length - 1 ? "text-foreground" : "text-muted-foreground"
                }`}
              >
                {part}
              </span>
            </React.Fragment>
          ))}
        </div>
        <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
          L{startLine}–{endLine}
        </span>
        <IconButton onClick={onClose} label="Close file viewer">
          <X className="h-4 w-4" />
        </IconButton>
      </div>

      <div className={`flex flex-shrink-0 items-center gap-3 border-b border-border bg-card/30 px-4 py-2.5 ${tone.bg}`}>
        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${tone.solid}`} />
        <SeverityChip severity={vulnerability.severity} />
        <span className="min-w-0 flex-1 truncate text-sm font-medium text-foreground">{findingTitle(vulnerability)}</span>
        <span className="hidden shrink-0 font-mono text-[11px] text-muted-foreground sm:block">{vulnerability.rule_id}</span>
        <button
          onClick={onFixWithAI}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-md border border-primary/30 bg-primary/10 px-3 py-1.5 text-xs font-medium text-primary transition-colors hover:bg-primary/20"
        >
          <Wand2 className="h-3.5 w-3.5" />
          Fix with AI
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-hidden">
        {loading ? (
          <div className="flex h-full flex-col items-center justify-center gap-4">
            <div className="flex gap-1">
              {[0, 1, 2].map((i) => (
                <span
                  key={i}
                  className="h-1.5 w-1.5 animate-pulse rounded-full bg-muted-foreground"
                  style={{ animationDelay: `${i * 150}ms` }}
                />
              ))}
            </div>
            <p className="text-sm text-muted-foreground">Loading file…</p>
          </div>
        ) : error ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 px-8 text-center">
            <div className="flex h-11 w-11 items-center justify-center rounded-md border border-destructive/30 bg-destructive/10 text-destructive">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <p className="text-sm font-medium text-foreground">Could not load the file</p>
            <p className="max-w-md text-xs leading-5 text-muted-foreground">{error}</p>
          </div>
        ) : (
          <div className="h-full overflow-auto">
            <table className="w-full border-collapse font-mono text-xs leading-6">
              <tbody>
                {lines.map((line, index) => {
                  const lineNumber = index + 1;
                  const flagged = lineNumber >= startLine && lineNumber <= endLine;
                  return (
                    <tr
                      key={lineNumber}
                      ref={(element) => {
                        lineRefs.current[lineNumber] = element;
                      }}
                      className={flagged ? "bg-destructive/[0.07]" : "hover:bg-muted/30"}
                    >
                      <td
                        className={`w-16 select-none border-r border-border px-3 text-right ${
                          flagged ? "text-destructive/80" : "text-muted-foreground/50"
                        }`}
                      >
                        {lineNumber}
                      </td>
                      <td className={`whitespace-pre px-4 ${flagged ? "text-foreground" : "text-foreground/80"}`}>
                        {highlightLine(line, lang)}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

const API_BASE_URL = "http://localhost:8000";

/* ------------------------------------------------------------------ *
 * Findings workbench
 * ------------------------------------------------------------------ */

export function ScanResultsModal({ result, onClose }: { result: ScanResult; onClose: () => void }) {
  const [selected, setSelected] = useState<Vulnerability | null>(null);
  const [severityFilter, setSeverityFilter] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [fixingVuln, setFixingVuln] = useState<Vulnerability | null>(null);
  const [viewingVuln, setViewingVuln] = useState<Vulnerability | null>(null);
  /* Below `md` the detail pane becomes a full-screen sheet. */
  const [sheetOpen, setSheetOpen] = useState(false);

  const vulnerabilities = useMemo(
    () => result.vulnerabilities.map(normalizeDashboardVulnerability),
    [result.vulnerabilities]
  );

  const counts = useMemo(() => {
    const tally = vulnerabilities.reduce<Record<string, number>>((accumulator, vulnerability) => {
      accumulator[vulnerability.severity] = (accumulator[vulnerability.severity] || 0) + 1;
      return accumulator;
    }, {});
    const summary = (result.severity_summary || {}) as unknown as Record<string, number>;
    return SEVERITY_ORDER.map((severity) => ({
      severity,
      count: Number(summary[severity.toLowerCase()] ?? tally[severity] ?? 0),
    }));
  }, [vulnerabilities, result.severity_summary]);

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return vulnerabilities.filter((vulnerability) => {
      if (severityFilter && vulnerability.severity !== severityFilter) return false;
      if (!needle) return true;
      return (
        findingTitle(vulnerability).toLowerCase().includes(needle) ||
        vulnerability.rule_id.toLowerCase().includes(needle) ||
        vulnerability.location.file.toLowerCase().includes(needle) ||
        vulnerability.message.toLowerCase().includes(needle)
      );
    });
  }, [vulnerabilities, severityFilter, query]);

  useEffect(() => {
    if (filtered.length === 0) {
      setSelected(null);
      return;
    }
    if (!selected || !filtered.some((vulnerability) => vulnerability === selected)) {
      setSelected(filtered[0]);
    }
  }, [filtered, selected]);

  const moveSelection = useCallback(
    (delta: number) => {
      if (!filtered.length) return;
      const currentIndex = selected ? filtered.findIndex((vulnerability) => vulnerability === selected) : -1;
      const nextIndex = (currentIndex + delta + filtered.length) % filtered.length;
      setSelected(filtered[nextIndex]);
    },
    [filtered, selected]
  );

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        if (sheetOpen) {
          setSheetOpen(false);
          return;
        }
        if (!viewingVuln && !fixingVuln) onClose();
        return;
      }
      if (event.target instanceof HTMLInputElement) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        moveSelection(1);
      } else if (event.key === "ArrowUp") {
        event.preventDefault();
        moveSelection(-1);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [moveSelection, onClose, viewingVuln, fixingVuln, sheetOpen]);

  const githubUrl = selected
    ? `https://github.com/${result.repo_owner}/${result.repo_name}/blob/HEAD/${selected.location.file}#L${selected.location.start_line}`
    : null;

  const total = vulnerabilities.length;

  return (
    <div className="fixed inset-0 z-50 flex flex-col overflow-hidden bg-background text-foreground">
      {/* ── Title bar ──────────────────────────────────────────────── */}
      <header className="flex h-14 flex-shrink-0 items-center gap-4 border-b border-border bg-card/60 px-4">
        <div className="flex min-w-0 items-center gap-3">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-border bg-background text-muted-foreground">
            <ShieldCheck className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold tracking-tight text-foreground">{result.repo_name}</h2>
            <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
              {result.repo_owner} · {total} finding{total === 1 ? "" : "s"} · {result.scan_duration?.toFixed(1) ?? "—"}s
            </p>
          </div>
        </div>

        <div className="ml-auto flex min-w-0 items-center gap-4">
          <SeverityDistribution counts={counts} />
          <IconButton onClick={onClose} label="Close security findings">
            <X className="h-4 w-4" />
          </IconButton>
        </div>
      </header>
      {result.error_message && (
        <p role="status" className="shrink-0 border-b border-amber-500/30 bg-amber-500/10 px-5 py-3 text-sm text-amber-500">
          {result.error_message}
        </p>
      )}

      <div className="flex min-h-0 flex-1 overflow-hidden">
        {/* ── Findings list ─────────────────────────────────────────── */}
        <aside className="flex w-full flex-shrink-0 flex-col border-r border-border bg-card/30 md:w-[380px]">
          <div className="flex-shrink-0 space-y-3 border-b border-border p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Filter by title, rule or file…"
                aria-label="Filter findings"
                className="h-8 w-full rounded-md border border-border bg-background pl-8 pr-7 text-xs text-foreground placeholder:text-muted-foreground focus-visible:border-primary/50 focus-visible:outline-none"
              />
              {query && (
                <button
                  onClick={() => setQuery("")}
                  aria-label="Clear filter"
                  className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-1 text-muted-foreground transition-colors hover:text-foreground"
                >
                  <X className="h-3 w-3" />
                </button>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                onClick={() => setSeverityFilter(null)}
                className={`rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
                  !severityFilter
                    ? "border-border bg-muted text-foreground"
                    : "border-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                }`}
              >
                All
                <span className="ml-1.5 font-mono text-muted-foreground">{total}</span>
              </button>
              {counts
                .filter((entry) => entry.count > 0)
                .map((entry) => {
                  const tone = severityTone(entry.severity);
                  const active = severityFilter === entry.severity;
                  return (
                    <button
                      key={entry.severity}
                      onClick={() => setSeverityFilter(active ? null : entry.severity)}
                      className={`inline-flex items-center gap-1.5 rounded border px-2 py-1 text-[11px] font-medium transition-colors ${
                        active ? `${tone.bg} ${tone.text} ${tone.border}` : "border-transparent text-muted-foreground hover:bg-muted/60 hover:text-foreground"
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${tone.solid}`} />
                      {tone.label}
                      <span className="font-mono text-muted-foreground">{entry.count}</span>
                    </button>
                  );
                })}
            </div>
          </div>

          <div className="flex flex-shrink-0 items-center justify-between border-b border-border px-4 py-2 text-[11px] text-muted-foreground">
            <span>
              {filtered.length} of {total} finding{total === 1 ? "" : "s"}
            </span>
            <span className="hidden font-mono sm:inline">↑↓ to navigate</span>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto">
            {filtered.length === 0 ? (
              <div className="flex flex-col items-center gap-3 px-8 py-16 text-center">
                <div className="flex h-11 w-11 items-center justify-center rounded-md border border-border bg-muted text-muted-foreground">
                  <SearchX className="h-5 w-5" />
                </div>
                <p className="text-sm font-medium text-foreground">No findings match</p>
                <p className="text-xs leading-5 text-muted-foreground">
                  {total === 0
                    ? "This scan did not report any issues."
                    : "Adjust the severity filter or clear the search to see the rest of the results."}
                </p>
                {(severityFilter || query) && (
                  <button
                    onClick={() => {
                      setSeverityFilter(null);
                      setQuery("");
                    }}
                    className="mt-1 rounded-md border border-border px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-muted"
                  >
                    Clear filters
                  </button>
                )}
              </div>
            ) : (
              <ul role="list">
                {filtered.map((vulnerability, index) => {
                  const tone = severityTone(vulnerability.severity);
                  const active = selected === vulnerability;
                  return (
                    <li key={`${vulnerability.rule_id}-${vulnerability.location.file}-${vulnerability.location.start_line}-${index}`}>
                      <button
                        onClick={() => {
                          setSelected(vulnerability);
                          setSheetOpen(true);
                        }}
                        aria-current={active}
                        className={`relative block w-full border-b border-border/60 px-4 py-3 text-left transition-colors ${
                          active ? "bg-muted" : "hover:bg-muted/50"
                        }`}
                      >
                        <span
                          className={`absolute left-0 top-0 h-full w-[2px] ${tone.solid} ${
                            active ? "opacity-100" : "opacity-40"
                          }`}
                        />
                        <div className="flex items-start justify-between gap-3 pl-2">
                          <span className="min-w-0 flex-1 text-sm font-medium leading-5 text-foreground">
                            <span className="line-clamp-2">{findingTitle(vulnerability)}</span>
                          </span>
                          <SeverityChip severity={vulnerability.severity} />
                        </div>
                        <div className="mt-1.5 flex min-w-0 items-center gap-2 pl-2">
                          <span
                            className="min-w-0 flex-1 truncate font-mono text-[11px] text-muted-foreground"
                            title={`${vulnerability.location.file}:${vulnerability.location.start_line}`}
                          >
                            {compactFilePath(vulnerability.location.file)}:{vulnerability.location.start_line}
                          </span>
                          <span className="shrink-0 font-mono text-[10px] text-muted-foreground/70">
                            {vulnerability.scanner}
                          </span>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </div>
        </aside>

        {/* ── Finding detail ────────────────────────────────────────── */}
        <main
          className={`${
            sheetOpen ? "fixed inset-x-0 bottom-0 top-14 z-[55] flex flex-col bg-background" : "hidden"
          } min-w-0 flex-1 overflow-y-auto md:static md:flex md:z-auto`}
        >
          {selected ? (
            <div className="mx-auto w-full max-w-3xl px-6 py-6 sm:px-8">
              <div className="sticky top-0 z-10 -mx-6 -mt-6 mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-border bg-background/95 px-6 py-3 backdrop-blur sm:-mx-8 sm:px-8">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <button
                    onClick={() => setSheetOpen(false)}
                    className="inline-flex h-8 items-center gap-1 rounded-md border border-border px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground md:hidden"
                  >
                    <ChevronRight className="h-3.5 w-3.5 rotate-180" />
                    Findings
                  </button>
                  <SeverityChip severity={selected.severity} />
                  {selected.cwe?.map((cwe) => (
                    <CweChip key={cwe} value={cwe} />
                  ))}
                  <MetaChip>{selected.scanner}</MetaChip>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  {githubUrl && (
                    <a
                      href={githubUrl}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                      aria-label="Open on GitHub"
                      title="Open on GitHub"
                    >
                      <ExternalLink className="h-3.5 w-3.5" />
                    </a>
                  )}
                  <button
                    onClick={() => setViewingVuln(selected)}
                    className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border bg-card px-3 text-xs font-medium text-foreground transition-colors hover:bg-muted"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    View in file
                  </button>
                  <AIFixButton onClick={() => setFixingVuln(selected)} />
                </div>
              </div>

              <h1 className="text-xl font-semibold tracking-tight text-foreground">{findingTitle(selected)}</h1>

              <div className="mt-2 flex min-w-0 items-center gap-2">
                <span className="min-w-0 truncate font-mono text-xs text-muted-foreground" title={selected.rule_id}>
                  {selected.rule_id}
                </span>
                <button
                  onClick={() => navigator.clipboard.writeText(selected.rule_id)}
                  aria-label="Copy rule ID"
                  className="shrink-0 rounded p-1 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                >
                  <Copy className="h-3.5 w-3.5" />
                </button>
              </div>

              <p className="mt-4 text-sm leading-relaxed text-foreground/85">
                <FindingDescription text={selected.message} />
              </p>

              <div className="mt-6">
                <CodeEvidence vulnerability={selected} />
              </div>

              <div className="mt-6">
                <MetadataGrid vulnerability={selected} />
              </div>
            </div>
          ) : (
            <div className="flex h-full flex-col items-center justify-center gap-3 text-center">
              <div className="flex h-12 w-12 items-center justify-center rounded-md border border-border bg-muted text-muted-foreground">
                <ShieldAlert className="h-5 w-5" />
              </div>
              <p className="text-sm font-medium text-foreground">Select a finding</p>
              <p className="max-w-xs text-xs leading-5 text-muted-foreground">
                Choose an issue from the list to inspect the evidence, classification and remediation options.
              </p>
            </div>
          )}
        </main>
      </div>

      {viewingVuln && (
        <CodeViewerModal
          vulnerability={viewingVuln}
          repoOwner={result.repo_owner}
          repoName={result.repo_name}
          onClose={() => setViewingVuln(null)}
          onFixWithAI={() => {
            setFixingVuln(viewingVuln);
            setViewingVuln(null);
          }}
        />
      )}
      {fixingVuln && (
        <AIFixModal
          vulnerability={fixingVuln}
          scanId={result.scan_id}
          repoOwner={result.repo_owner}
          repoName={result.repo_name}
          onClose={() => setFixingVuln(null)}
        />
      )}
    </div>
  );
}
