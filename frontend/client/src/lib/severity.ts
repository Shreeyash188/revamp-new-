/**
 * Severity tokens shared by every security surface (findings list, AI fix
 * review, dashboards). Severity colours are reserved: they always carry
 * security meaning and are never used as decoration.
 */

export interface SeverityTone {
  /** Text colour, e.g. `text-sev-critical`. */
  text: string;
  /** Tinted background, e.g. `bg-sev-critical/10`. */
  bg: string;
  /** Border colour, e.g. `border-sev-critical/30`. */
  border: string;
  /** Solid colour used for bars and dots, e.g. `bg-sev-critical`. */
  solid: string;
  /** Human label. */
  label: string;
}

export const SEVERITY_TONES: Record<string, SeverityTone> = {
  CRITICAL: {
    text: "text-sev-critical",
    bg: "bg-sev-critical/10",
    border: "border-sev-critical/30",
    solid: "bg-sev-critical",
    label: "Critical",
  },
  HIGH: {
    text: "text-sev-high",
    bg: "bg-sev-high/10",
    border: "border-sev-high/30",
    solid: "bg-sev-high",
    label: "High",
  },
  MEDIUM: {
    text: "text-sev-medium",
    bg: "bg-sev-medium/10",
    border: "border-sev-medium/30",
    solid: "bg-sev-medium",
    label: "Medium",
  },
  LOW: {
    text: "text-sev-low",
    bg: "bg-sev-low/10",
    border: "border-sev-low/30",
    solid: "bg-sev-low",
    label: "Low",
  },
  WARNING: {
    text: "text-warning",
    bg: "bg-warning/10",
    border: "border-warning/30",
    solid: "bg-warning",
    label: "Warning",
  },
  INFO: {
    text: "text-muted-foreground",
    bg: "bg-muted",
    border: "border-border",
    solid: "bg-muted-foreground",
    label: "Info",
  },
};

/** Display order (most severe first). */
export const SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "WARNING", "INFO"] as const;

export function severityTone(severity: string): SeverityTone {
  return SEVERITY_TONES[String(severity ?? "").toUpperCase()] ?? SEVERITY_TONES.INFO;
}
