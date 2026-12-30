import type { ReactNode } from "react";
import { cn } from "../../lib/utils";

/**
 * Shared landing-page primitives.
 *
 * Every section of the marketing site is built from these so spacing,
 * surfaces, headings and hairlines stay identical across the page.
 */

/* ------------------------------------------------------------------ *
 * Surfaces
 * ------------------------------------------------------------------ */

export const hairline =
  "absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[rgb(var(--od-border)/0.8)] to-transparent";

export const surface = "rounded-2xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface)/0.55)]";

export const surfaceStrong =
  "rounded-2xl border border-[rgb(var(--od-border-strong)/0.6)] bg-[rgb(var(--od-surface-2)/0.7)]";

export const mono = "font-mono text-[11px] text-[rgb(var(--od-faint))]";

/* ------------------------------------------------------------------ *
 * Section
 * ------------------------------------------------------------------ */

export function Section({
  id,
  children,
  tone = "base",
  className,
  contentClassName,
  backdrop = "none",
}: {
  id?: string;
  children: ReactNode;
  tone?: "base" | "elevated";
  className?: string;
  contentClassName?: string;
  backdrop?: "none" | "grid" | "grid-soft";
}) {
  return (
    <section
      id={id}
      className={cn(
        "relative overflow-hidden",
        tone === "elevated" ? "bg-[rgb(var(--od-bg-elevated))]" : "bg-[rgb(var(--od-bg))]",
        className
      )}
    >
      <div className={hairline} />
      {backdrop !== "none" && (
        <div
          className={cn(
            "pointer-events-none absolute inset-0 od-grid",
            backdrop === "grid" ? "opacity-40" : "opacity-20"
          )}
        />
      )}
      <div className={cn("relative z-10 mx-auto max-w-7xl px-6 py-24 lg:py-28", contentClassName)}>
        {children}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ *
 * Heading
 * ------------------------------------------------------------------ */

export function Eyebrow({ children, index }: { children: ReactNode; index?: string }) {
  return (
    <p className="flex items-center gap-2.5 font-mono text-[11px] uppercase tracking-[0.18em] text-[rgb(var(--od-accent))]">
      <span className="h-px w-6 bg-[rgb(var(--od-accent)/0.7)]" />
      {index && <span className="text-[rgb(var(--od-faint))]">{index}</span>}
      {children}
    </p>
  );
}

export function SectionHeading({
  eyebrow,
  index,
  title,
  lead,
  align = "left",
  className,
  children,
}: {
  eyebrow?: string;
  /** Chapter number, e.g. "01" — keeps the page navigable and structured. */
  index?: string;
  title: ReactNode;
  lead?: ReactNode;
  align?: "left" | "center";
  className?: string;
  children?: ReactNode;
}) {
  return (
    <div
      className={cn(
        "max-w-2xl",
        align === "center" && "mx-auto text-center",
        className
      )}
    >
      {eyebrow && (
        <div className={cn(align === "center" && "flex justify-center")}>
          <Eyebrow index={index}>{eyebrow}</Eyebrow>
        </div>
      )}
      <h2 className="mt-4 text-balance font-display text-3xl font-semibold leading-[1.1] tracking-tight text-[rgb(var(--od-fg))] md:text-[2.75rem]">
        {title}
      </h2>
      {lead && (
        <p className="mt-5 text-pretty text-base leading-relaxed text-[rgb(var(--od-muted))] md:text-lg">{lead}</p>
      )}
      {children}
    </div>
  );
}

/** Accent gradient used for the last few words of a headline. */
export function GradientText({ children }: { children: ReactNode }) {
  return (
    <span className="bg-gradient-to-r from-[rgb(var(--od-accent))] via-[rgb(var(--od-accent))] to-[rgb(var(--od-accent-2))] bg-clip-text text-transparent">
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ *
 * Panel
 * ------------------------------------------------------------------ */

export function Panel({
  children,
  className,
  interactive = false,
}: {
  children: ReactNode;
  className?: string;
  interactive?: boolean;
}) {
  return (
    <div
      className={cn(
        "group relative overflow-hidden rounded-2xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface)/0.5)]",
        interactive &&
          "transition-all duration-300 hover:-translate-y-0.5 hover:border-[rgb(var(--od-accent)/0.35)] hover:bg-[rgb(var(--od-surface-2)/0.6)] hover:shadow-[0_24px_60px_-32px_rgba(0,0,0,0.9)]",
        className
      )}
    >
      {children}
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * App window chrome
 * ------------------------------------------------------------------ */

export function WindowChrome({
  title,
  meta,
  children,
  className,
}: {
  title: ReactNode;
  meta?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "overflow-hidden rounded-2xl border border-[rgb(var(--od-border-strong)/0.55)] bg-[rgb(var(--od-surface)/0.55)] shadow-[0_40px_90px_-50px_rgba(0,0,0,1)] backdrop-blur-sm",
        className
      )}
    >
      <div className="flex items-center gap-3 border-b border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg-elevated)/0.85)] px-4 py-2.5">
        <div className="flex gap-1.5">
          <span className="h-2.5 w-2.5 rounded-full bg-[rgb(var(--sev-critical)/0.6)]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[rgb(var(--sev-medium)/0.6)]" />
          <span className="h-2.5 w-2.5 rounded-full bg-[rgb(var(--sev-low)/0.6)]" />
        </div>
        <div className="min-w-0 flex-1 truncate text-center font-mono text-[11px] text-[rgb(var(--od-faint))]">
          {title}
        </div>
        <div className="min-w-[6rem] text-right font-mono text-[11px] text-[rgb(var(--od-faint))]">
          {meta}
        </div>
      </div>
      {children}
    </div>
  );
}

/* ------------------------------------------------------------------ *
 * Misc
 * ------------------------------------------------------------------ */

export function Chip({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface-2)/0.5)] px-2 py-1 font-mono text-[11px] text-[rgb(var(--od-muted))]",
        className
      )}
    >
      {children}
    </span>
  );
}

export function Note({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-lg border border-dashed border-[rgb(var(--od-border)/0.9)] bg-[rgb(var(--od-bg)/0.4)] px-3.5 py-2.5 text-[11px] leading-relaxed text-[rgb(var(--od-faint))]">
      {children}
    </p>
  );
}

/* ------------------------------------------------------------------ *
 * Proof band — slim, single-purpose strip between sections
 * ------------------------------------------------------------------ */

export function ProofBand({ items }: { items: { label: string; value: string }[] }) {
  return (
    <div className="grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-border)/0.7)] sm:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="bg-[rgb(var(--od-bg))] px-5 py-6 text-center">
          <p className="font-display text-2xl font-semibold tracking-tight text-[rgb(var(--od-fg))]">
            {item.value}
          </p>
          <p className="mt-1.5 font-mono text-[11px] uppercase tracking-[0.14em] text-[rgb(var(--od-faint))]">
            {item.label}
          </p>
        </div>
      ))}
    </div>
  );
}
