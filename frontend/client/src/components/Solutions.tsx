import { useState } from 'react';
import { Code2, ShieldCheck, FileCheck2, ChevronRight, FileText } from 'lucide-react';
import { Button } from './ui/button';
import { cn } from '../lib/utils';
import { Reveal } from './Reveal';
import { Section, SectionHeading, WindowChrome } from './landing/kit';

type Tab = 'developers' | 'secops' | 'compliance';

const TABS: {
  id: Tab;
  label: string;
  desc: string;
  icon: typeof Code2;
}[] = [
  { id: 'developers', label: 'Developers', desc: 'Fix issues where you work', icon: Code2 },
  { id: 'secops', label: 'Security Ops', desc: 'Triaged, deduplicated findings', icon: ShieldCheck },
  { id: 'compliance', label: 'Compliance', desc: 'Reports from real scan data', icon: FileCheck2 },
];

const SAMPLE_SEVERITY = [
  { key: 'critical', label: 'Critical', count: 3 },
  { key: 'high', label: 'High', count: 5 },
  { key: 'medium', label: 'Medium', count: 9 },
  { key: 'low', label: 'Low', count: 12 },
] as const;

const BAR_COLORS: Record<string, string> = {
  critical: 'bg-sev-critical',
  high: 'bg-sev-high',
  medium: 'bg-sev-medium',
  low: 'bg-sev-low',
};

export function Solutions() {
  const [activeTab, setActiveTab] = useState<Tab>('developers');

  return (
    <Section id="solutions" backdrop="grid-soft">
      <Reveal>
        <SectionHeading
          index="06"
          eyebrow="Built for every role"
          title={
            <>
              The same findings,{" "}
              <span className="text-[rgb(var(--od-accent))]">served per role.</span>
            </>
          }
          lead="One scan produces the data each team needs — developers get exact locations, security gets triage, compliance gets reports."
        />
      </Reveal>

        <div className="mt-14 grid grid-cols-1 lg:grid-cols-12 gap-10 items-start">
          {/* LEFT RAIL */}
          <Reveal className="lg:col-span-4">
            <div className="space-y-3">
              {TABS.map((tab) => {
                const active = activeTab === tab.id;
                return (
                  <button
                    key={tab.id}
                    onClick={() => setActiveTab(tab.id)}
                    className={cn(
                      'w-full text-left p-4 rounded-xl border transition-all duration-300 flex items-center gap-4',
                      active
                        ? 'border-[rgb(var(--od-accent)/0.4)] bg-[rgb(var(--od-surface-2)/0.6)]'
                        : 'border-transparent hover:bg-[rgb(var(--od-surface)/0.5)]'
                    )}
                  >
                    <div
                      className={cn(
                        'p-3 rounded-lg border',
                        active
                          ? 'bg-[rgb(var(--od-accent)/0.12)] border-[rgb(var(--od-accent)/0.3)] text-[rgb(var(--od-accent))]'
                          : 'bg-[rgb(var(--od-surface-2))] border-[rgb(var(--od-border)/0.7)] text-[rgb(var(--od-muted))]'
                      )}
                    >
                      <tab.icon className="h-5 w-5" />
                    </div>

                    <div className="flex-1">
                      <h3 className="font-display font-medium text-[rgb(var(--od-fg))]">
                        {tab.label}
                      </h3>
                      <p className="text-xs text-[rgb(var(--od-faint))]">{tab.desc}</p>
                    </div>

                    <ChevronRight
                      className={cn(
                        'h-4 w-4 transition-transform',
                        active
                          ? 'translate-x-1 text-[rgb(var(--od-accent))]'
                          : 'text-[rgb(var(--od-faint))]'
                      )}
                    />
                  </button>
                );
              })}
            </div>
          </Reveal>

          {/* RIGHT WINDOW */}
          <Reveal className="lg:col-span-8" delay={100}>
            <WindowChrome
              title={`workspace · ${activeTab}`}
              meta={
                <span className="inline-flex items-center gap-1.5">
                  <span className="od-pulse-dot !h-1.5 !w-1.5" />
                  live
                </span>
              }
            >
              <div className="relative p-6 md:p-8 min-h-[420px]">
                {/* DEVELOPERS */}
                {activeTab === 'developers' && (
                  <div className="space-y-5 animate-fade-in">
                    <div>
                      <h3 className="font-display text-lg font-medium text-[rgb(var(--od-fg))]">
                        Exact location, no digging
                      </h3>
                      <p className="mt-1 text-sm text-[rgb(var(--od-muted))]">
                        Every finding points to the file and line to fix, with
                        the engine that caught it.
                      </p>
                    </div>

                    <div className="rounded-xl border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.6)] font-mono text-sm overflow-hidden">
                      <div className="flex items-center justify-between border-b border-[rgb(var(--od-border)/0.6)] px-4 py-2">
                        <span className="text-[rgb(var(--od-faint))]">src/api/users.py</span>
                        <span className="rounded border border-sev-critical/40 bg-sev-critical/10 px-1.5 py-0.5 text-[10px] font-semibold text-sev-critical">
                          critical
                        </span>
                      </div>
                      <pre className="p-4 text-[13px] leading-relaxed text-[rgb(var(--od-muted))]">
                        <span className="text-[rgb(var(--od-faint))]">12</span>{" "}
                        query = f"SELECT * FROM users WHERE id = {"{"}
                        <span className="rounded bg-sev-critical/15 px-1 text-sev-critical">
                          req.params.id
                        </span>
                        {"}"}"
                        <br />
                        <span className="text-[rgb(var(--od-faint))]">13</span>{" "}
                        cursor.execute(query)
                        <br />
                        <br />
                        <span className="text-[rgb(var(--od-accent))]">
                          # SQL injection — validate and use parameterized queries
                        </span>
                      </pre>
                    </div>

                    <div className="flex flex-wrap gap-2 text-xs text-[rgb(var(--od-muted))]">
                      <span className="rounded-md border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface-2)/0.6)] px-2 py-1">
                        rule · <span className="text-[rgb(var(--od-fg))]">sql-injection</span>
                      </span>
                      <span className="rounded-md border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface-2)/0.6)] px-2 py-1">
                        engine · <span className="text-[rgb(var(--od-fg))]">Semgrep</span>
                      </span>
                      <span className="rounded-md border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface-2)/0.6)] px-2 py-1">
                        deduplicated · <span className="text-[rgb(var(--od-mint))]">1 of 1</span>
                      </span>
                    </div>
                  </div>
                )}

                {/* SECOPS */}
                {activeTab === 'secops' && (
                  <div className="space-y-5 animate-fade-in">
                    <div>
                      <h3 className="font-display text-lg font-medium text-[rgb(var(--od-fg))]">
                        Triage in one view
                      </h3>
                      <p className="mt-1 text-sm text-[rgb(var(--od-muted))]">
                        Filter by severity, search findings, and track a risk
                        score derived from the scan. Counts below are sample
                        values for illustration.
                      </p>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                      {SAMPLE_SEVERITY.map((s) => (
                        <div
                          key={s.key}
                          className="rounded-lg border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.5)] p-4"
                        >
                          <div className="flex items-center justify-between text-sm">
                            <span className="capitalize text-[rgb(var(--od-fg))]">
                              {s.label}
                            </span>
                            <span className="font-mono text-[rgb(var(--od-muted))]">
                              {s.count}
                            </span>
                          </div>
                          <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-[rgb(var(--od-border)/0.5)]">
                            <div
                              className={cn('h-full rounded-full', BAR_COLORS[s.key])}
                              style={{ width: `${(s.count / 12) * 100}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>

                    <p className="text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                      The risk score —{' '}
                      <span className="font-mono text-[rgb(var(--od-fg))]">
                        (Critical ×10) + (High ×5) + (Medium ×2) + (Low ×0.5)
                      </span>{' '}
                      — turns the list into a single number you can trend over
                      time from the scan history.
                    </p>
                  </div>
                )}

                {/* COMPLIANCE */}
                {activeTab === 'compliance' && (
                  <div className="space-y-5 animate-fade-in">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                      <div>
                        <h3 className="font-display text-lg font-medium text-[rgb(var(--od-fg))]">
                          Reports from real scan data
                        </h3>
                        <p className="mt-1 text-sm text-[rgb(var(--od-muted))]">
                          Export the findings of any recorded scan. Sample
                          filenames shown — generated from your actual results.
                        </p>
                      </div>
                      <Button size="sm" className="bg-[rgb(var(--od-fg))] text-[rgb(var(--od-bg))] hover:bg-[rgb(var(--od-accent))]">
                        <FileText className="h-4 w-4" />
                        New report
                      </Button>
                    </div>

                    <div className="space-y-2.5">
                      {[
                        'Scan report — acme-api — 2026-08-05',
                        'Scan report — auth-service — 2026-08-04',
                        'Scan report — billing-app — 2026-08-02',
                      ].map((name, i) => (
                        <div
                          key={name}
                          className="flex items-center justify-between rounded-lg border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.5)] px-4 py-3"
                        >
                          <div className="flex items-center gap-3">
                            <FileText className="h-4 w-4 text-[rgb(var(--od-accent))]" />
                            <span className="text-sm text-[rgb(var(--od-fg))]">{name}</span>
                          </div>
                          <span className="font-mono text-[11px] text-[rgb(var(--od-faint))]">
                            {i === 0 ? '3 cr · 5 hi · 9 md · 12 lo' : '1 cr · 2 hi · 6 md · 4 lo'}
                          </span>
                        </div>
                      ))}
                    </div>

                    <p className="text-sm text-[rgb(var(--od-muted))]">
                      Combined with the full scan history, reports give an
                      audit trail of when each repository was last assessed and
                      how its risk score changed.
                    </p>
                  </div>
                )}
              </div>
            </WindowChrome>
          </Reveal>
        </div>
    </Section>
  );
}
