import { useState } from 'react';
import { Minus, Plus } from 'lucide-react';
import { cn } from '../lib/utils';
import { Reveal } from './Reveal';
import { Section, SectionHeading } from './landing/kit';

const SEVERITY_LEVELS = [
  {
    level: 'Critical',
    text: 'text-sev-critical',
    dot: 'bg-sev-critical',
    weight: 10,
    blurb:
      'Immediate exploitation risk with no prerequisites — SQL injection, RCE, XXE. Fix these first.',
  },
  {
    level: 'High',
    text: 'text-sev-high',
    dot: 'bg-sev-high',
    weight: 5,
    blurb:
      'Serious weakness exploitable under common conditions — XSS, CSRF, hardcoded secrets, insecure deserialization.',
  },
  {
    level: 'Medium',
    text: 'text-sev-medium',
    dot: 'bg-sev-medium',
    weight: 2,
    blurb:
      'Moderate risk requiring specific conditions — weak cryptography, missing input validation, insecure redirects.',
  },
  {
    level: 'Low',
    text: 'text-sev-low',
    dot: 'bg-sev-low',
    weight: 0.5,
    blurb:
      'Minor issues with limited direct impact — deprecated usage, info disclosure, missing headers.',
  },
];

const WEIGHTS = { critical: 10, high: 5, medium: 2, low: 0.5 } as const;
type Key = keyof typeof WEIGHTS;

const STEP_COLORS: Record<Key, { dot: string; text: string }> = {
  critical: { dot: 'bg-sev-critical', text: 'text-sev-critical' },
  high: { dot: 'bg-sev-high', text: 'text-sev-high' },
  medium: { dot: 'bg-sev-medium', text: 'text-sev-medium' },
  low: { dot: 'bg-sev-low', text: 'text-sev-low' },
};

const DEFAULT_COUNTS: Record<Key, number> = {
  critical: 1,
  high: 3,
  medium: 5,
  low: 8,
};

export function Methodology() {
  const [counts, setCounts] = useState<Record<Key, number>>(DEFAULT_COUNTS);

  const adjust = (key: Key, delta: number) => {
    setCounts((prev) => ({
      ...prev,
      [key]: Math.max(0, Math.min(99, prev[key] + delta)),
    }));
  };

  const total = (
    Object.keys(WEIGHTS) as Key[]
  ).reduce((acc, key) => acc + counts[key] * WEIGHTS[key], 0);

  const isHighRisk = total > 50;
  const fillPct = Math.min(100, (total / 100) * 100);

  return (
    <Section id="methodology" tone="elevated" backdrop="grid-soft">
      <div className="grid lg:grid-cols-2 gap-14 items-start">
        {/* Left — severity methodology */}
        <Reveal>
          <SectionHeading
            index="05"
            eyebrow="Methodology"
            title={
              <>
                Severity by exploitability,{" "}
                <span className="text-[rgb(var(--od-accent))]">not vibes.</span>
              </>
            }
            lead="Every finding is assigned one of four severity levels based on exploitability and impact. Scores roll up into a single risk number per repository."
          />

            <div className="mt-8 space-y-5">
              {SEVERITY_LEVELS.map((s) => (
                <div
                  key={s.level}
                  className="flex gap-4 rounded-lg border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface)/0.5)] p-4"
                >
                  <div className="flex flex-col items-center gap-1.5 pt-0.5">
                    <span className={cn('h-2.5 w-2.5 rounded-full', s.dot)} />
                    <span className="font-mono text-[10px] text-[rgb(var(--od-faint))]">
                      ×{s.weight}
                    </span>
                  </div>
                  <div>
                    <div className={cn('font-display font-semibold uppercase tracking-wide text-sm', s.text)}>
                      {s.level}
                    </div>
                    <p className="mt-1 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                      {s.blurb}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </Reveal>

          {/* Right — live risk calculator demo */}
          <Reveal delay={120}>
            <div className="rounded-2xl border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface)/0.7)] p-6">
              <div className="flex items-center justify-between">
                <h3 className="font-display text-lg font-medium text-[rgb(var(--od-fg))]">
                  Risk score calculator
                </h3>
                <span className="rounded-md border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.5)] px-2 py-1 font-mono text-[10px] text-[rgb(var(--od-faint))]">
                  live demo
                </span>
              </div>

              <p className="mt-2 text-sm text-[rgb(var(--od-muted))]">
                Adjust the finding counts to see the documented formula play out:
              </p>

              <div className="mt-5 space-y-3">
                {(Object.keys(WEIGHTS) as Key[]).map((key) => (
                  <div
                    key={key}
                    className="flex items-center justify-between rounded-lg border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-bg)/0.5)] px-3.5 py-2.5"
                  >
                    <div className="flex items-center gap-2.5">
                      <span className={cn('h-2 w-2 rounded-full', STEP_COLORS[key].dot)} />
                      <span className="text-sm font-medium capitalize text-[rgb(var(--od-fg))]">
                        {key}
                      </span>
                      <span className="font-mono text-xs text-[rgb(var(--od-faint))]">
                        ×{WEIGHTS[key]}
                      </span>
                    </div>
                    <div className="flex items-center gap-3">
                      <button
                        onClick={() => adjust(key, -1)}
                        aria-label={`Decrease ${key}`}
                        className="flex h-7 w-7 items-center justify-center rounded-md border border-[rgb(var(--od-border)/0.8)] text-[rgb(var(--od-muted))] transition-colors hover:text-[rgb(var(--od-fg))] hover:bg-[rgb(var(--od-border)/0.4)]"
                      >
                        <Minus className="h-3.5 w-3.5" />
                      </button>
                      <span className="w-8 text-center font-mono text-sm text-[rgb(var(--od-fg))]">
                        {counts[key]}
                      </span>
                      <button
                        onClick={() => adjust(key, 1)}
                        aria-label={`Increase ${key}`}
                        className="flex h-7 w-7 items-center justify-center rounded-md border border-[rgb(var(--od-border)/0.8)] text-[rgb(var(--od-muted))] transition-colors hover:text-[rgb(var(--od-fg))] hover:bg-[rgb(var(--od-border)/0.4)]"
                      >
                        <Plus className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>

              {/* Result */}
              <div className="mt-6 rounded-xl border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.6)] p-5">
                <div className="flex items-end justify-between gap-4">
                  <div>
                    <div className="text-xs font-mono uppercase tracking-widest text-[rgb(var(--od-faint))]">
                      Risk score
                    </div>
                    <div className="mt-1 font-display text-4xl font-semibold text-[rgb(var(--od-fg))]">
                      {Math.round(total)}
                    </div>
                  </div>
                  <span
                    className={cn(
                      'rounded-md border px-2.5 py-1 text-xs font-semibold',
                      isHighRisk
                        ? 'border-sev-critical/40 bg-sev-critical/10 text-sev-critical'
                        : 'border-sev-low/40 bg-sev-low/10 text-sev-low'
                    )}
                  >
                    {isHighRisk ? 'HIGH RISK' : 'LOW RISK'}
                  </span>
                </div>

                <div className="mt-4 h-2 overflow-hidden rounded-full bg-[rgb(var(--od-border)/0.5)]">
                  <div
                    className={cn(
                      'h-full rounded-full transition-all duration-500',
                      isHighRisk
                        ? 'bg-gradient-to-r from-sev-medium to-sev-critical'
                        : 'bg-gradient-to-r from-sev-low to-sev-medium'
                    )}
                    style={{ width: `${fillPct}%` }}
                  />
                </div>

                <div className="mt-3 flex justify-between font-mono text-[10px] text-[rgb(var(--od-faint))]">
                  <span>0 · clean</span>
                  <span>50 · high-risk threshold</span>
                </div>

                <p className="mt-4 border-t border-[rgb(var(--od-border)/0.6)] pt-3 font-mono text-[11px] leading-relaxed text-[rgb(var(--od-faint))]">
                  (Critical ×10) + (High ×5) + (Medium ×2) + (Low ×0.5) — score
                  &gt; 50 = HIGH RISK.
                  <br />
                  Demo of the formula used by the dashboard. Sample inputs only.
                </p>
              </div>
            </div>
          </Reveal>
        </div>
    </Section>
  );
}
