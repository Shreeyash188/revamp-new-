/**
 * Shared finding model + presentation helpers.
 *
 * The API returns raw scanner output; these helpers normalise it into the
 * shapes the UI renders (readable titles, CWE id/name pairs, stable paths).
 */

export interface Vulnerability {
  id?: string;
  scanner: string;
  rule_id: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "INFO" | "WARNING";
  message: string;
  vulnerability_type: string;
  location: { file: string; start_line: number; end_line: number };
  code_snippet?: string;
  cwe?: string[];
  owasp?: string[];
}

export interface SeveritySummary {
  critical: number;
  high: number;
  medium: number;
  low: number;
  info: number;
  warning: number;
}

export interface ScanResult {
  error_message?: string | null;
  scan_id: string;
  repo_owner: string;
  repo_name: string;
  status: string;
  total_issues: number;
  severity_summary: SeveritySummary;
  vulnerabilities: Vulnerability[];
  scan_duration?: number;
  completed_at?: string;
  scanner_used?: string;
  detected_languages?: string[];
}

const GENERIC_TITLES = new Set([
  "security issue",
  "issue",
  "vulnerability",
  "security vulnerability",
  "security finding",
  "finding",
  "unknown",
]);

/**
 * The API returns CWE identifiers in a few shapes: `489`, `CWE-489` or
 * `CWE-489: Active Debug Code`. Split them into an id and an optional title.
 */
export function cweParts(value?: string): { id: string; name?: string } {
  if (!value) return { id: "" };
  const [id, ...rest] = value.split(":");
  const name = rest.join(":").trim();
  const trimmed = id.trim();
  const normalizedId = trimmed.toUpperCase().startsWith("CWE-") ? trimmed : `CWE-${trimmed}`;
  return { id: normalizedId, name: name || undefined };
}

/**
 * Scanners frequently report a generic title ("Security Issue"). Derive a
 * readable one from the CWE name or the rule id so lists are scannable.
 */
export function findingTitle(vulnerability: Vulnerability): string {
  const type = (vulnerability.vulnerability_type ?? "").trim();
  if (type && !GENERIC_TITLES.has(type.toLowerCase())) return type;

  const cweName = vulnerability.cwe?.map((cwe) => cweParts(cwe).name).find(Boolean);
  if (cweName) return cweName;

  const rule = vulnerability.rule_id ?? "";
  const segment = rule.split(".").filter(Boolean).pop() ?? "";
  const words = segment.replace(/[-_]+/g, " ").trim();
  if (words) return words.replace(/\b\w/g, (character) => character.toUpperCase());

  const cwe = vulnerability.cwe?.[0];
  if (cwe) return cweParts(cwe).id;

  return type || "Finding";
}

export function compactFilePath(filePath: string) {
  const parts = filePath.split(/[\\/]/).filter(Boolean);
  if (parts.length <= 2) return filePath;
  return `.../${parts[parts.length - 2]}/${parts[parts.length - 1]}`;
}

export function normalizedCwe(value: string) {
  return cweParts(value).id;
}

/** Fills in the fields some scanners omit, using the dashboard payload shape. */
export function normalizeDashboardVulnerability(value: Vulnerability): Vulnerability {
  const raw = value as Vulnerability & {
    scanner_name?: string;
    file_path?: string;
    start_line?: number;
    end_line?: number;
    cwe_ids?: string[];
    owasp_categories?: string[];
  };

  return {
    ...value,
    scanner: value.scanner || raw.scanner_name || "Unknown scanner",
    severity: value.severity?.toUpperCase() as Vulnerability["severity"],
    location: value.location || {
      file: raw.file_path || "Unknown file",
      start_line: raw.start_line || 1,
      end_line: raw.end_line || raw.start_line || 1,
    },
    cwe: value.cwe || raw.cwe_ids,
    owasp: value.owasp || raw.owasp_categories,
  };
}
