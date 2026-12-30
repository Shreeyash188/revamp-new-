import { useState } from 'react';
import { cn } from '../lib/utils';
import { Reveal } from './Reveal';
import { FileCode2 } from 'lucide-react';
import { Section, SectionHeading, Note } from './landing/kit';

type Severity = 'critical' | 'high' | 'medium' | 'low';

interface Finding {
  severity: Severity;
  rule: string;
  location: string;
  engine: string;
  detail: string;
}

const FINDINGS: Finding[] = [
  {
    severity: 'critical',
    rule: 'SQL Injection',
    location: 'src/api/users.py:42',
    engine: 'Semgrep',
    detail: 'Unsanitized input concatenated into a SQL query string.',
  },
  {
    severity: 'critical',
    rule: 'Command Injection',
    location: 'src/utils/runner.js:87',
    engine: 'Semgrep',
    detail: 'User-controlled value passed to a shell command.',
  },
  {
    severity: 'high',
    rule: 'Hardcoded Secret',
    location: '.env.example:9',
    engine: 'Bandit',
    detail: 'Possible hardcoded password or API key detected.',
  },
  {
    severity: 'high',
    rule: 'Reflected XSS',
    location: 'src/views/profile.tsx:31',
    engine: 'ESLint Security',
    detail: 'Untrusted input rendered into the DOM unsanitized.',
  },
  {
    severity: 'medium',
    rule: 'Insecure Deserialization',
    location: 'src/utils/cache.ts:18',
    engine: 'Bandit',
    detail: 'Untrusted pickle.loads() on deserialization path.',
  },
  {
    severity: 'medium',
    rule: 'Missing CSRF Token',
    location: 'src/routes/forms.py:120',
    engine: 'Semgrep',
    detail: 'State-changing endpoint lacks CSRF protection.',
  },
  {
    severity: 'low',
    rule: 'Weak Hash Algorithm',
    location: 'src/hash/hasher.py:66',
    engine: 'Bandit',
    detail: 'MD5 is not suitable for cryptographic use.',
  },
  {
    severity: 'low',
    rule: 'Log Information Disclosure',
    location: 'src/logger.ts:14',
    engine: 'ESLint Security',
    detail: 'Sensitive request data may be written to logs.',
  },
];

const SEVERITY_ORDER: Severity[] = ['critical', 'high', 'medium', 'low'];

const SEVERITY_BADGE: Record<Severity, string> = {
  critical: 'text-sev-critical border-sev-critical/40 bg-sev-critical/10',
  high: 'text-sev-high border-sev-high/40 bg-sev-high/10',
  medium: 'text-sev-medium border-sev-medium/40 bg-sev-medium/10',
  low: 'text-sev-low border-sev-low/40 bg-sev-low/10',
};

type Filter = 'all' | Severity;

export function FindingsDemo() {
  const [filter, setFilter] = useState<Filter>('all');

  const filtered =
    filter === 'all' ? FINDINGS : FINDINGS.filter((f) => f.severity === filter);

  return (
    <Section id="findings" backdrop="grid-soft">
      <div className="grid lg:grid-cols-12 gap-12 items-start">
        {/* Left */}
        <Reveal className="lg:col-span-5">
          <SectionHeading
            index="04"
            eyebrow="Findings"
            title={
              <>
                One issue, one row —{" "}
                <span className="text-[rgb(var(--od-accent))]">no noise.</span>
              </>
            }
            lead="Each result carries its severity, exact location, the engine that caught it, and a human-readable explanation — deduplicated across every analyzer."
          />

          <div className="mt-8 space-y-3">
            {SEVERITY_ORDER.map((sev) => (
              <div
                key={sev}
                className="flex items-center gap-3 text-sm text-[rgb(var(--od-muted))]"
              >
                <span
                  className={cn(
                    'w-2 h-2 rounded-full',
                    sev === 'critical' && 'bg-sev-critical',
                    sev === 'high' && 'bg-sev-high',
                    sev === 'medium' && 'bg-sev-medium',
                    sev === 'low' && 'bg-sev-low'
                  )}
                />
                <span className="capitalize">{sev}</span>
                <span className="text-[rgb(var(--od-faint))]">
                  {FINDINGS.filter((f) => f.severity === sev).length} sample
                </span>
              </div>
            ))}
          </div>

          <div className="mt-8">
            <Note>
              Interactive demo of the findings view — sample data for
              illustration.
            </Note>
          </div>
        </Reveal>

          {/* Right — findings list */}
          <Reveal className="lg:col-span-7" delay={100}>
            <div className="overflow-hidden rounded-2xl border border-[rgb(var(--od-border-strong)/0.5)] bg-[rgb(var(--od-surface)/0.5)] shadow-[0_40px_90px_-60px_rgba(0,0,0,1)]">
              {/* Toolbar */}
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg-elevated)/0.8)] px-5 py-3">
                <div className="flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.18em] text-[rgb(var(--od-faint))]">
                  <FileCode2 className="h-3.5 w-3.5" />
                  findings · {filtered.length} shown
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {(['all', ...SEVERITY_ORDER] as Filter[]).map((f) => (
                    <button
                      key={f}
                      onClick={() => setFilter(f)}
                      className={cn(
                        'rounded-md px-2.5 py-1 text-[11px] font-medium capitalize transition-colors',
                        filter === f
                          ? 'bg-[rgb(var(--od-accent))] text-[rgb(var(--od-bg))]'
                          : 'border border-[rgb(var(--od-border)/0.8)] text-[rgb(var(--od-muted))] hover:border-[rgb(var(--od-accent)/0.4)] hover:text-[rgb(var(--od-fg))]'
                      )}
                    >
                      {f}
                    </button>
                  ))}
                </div>
              </div>

              {/* Rows */}
              <div className="divide-y divide-[rgb(var(--od-border)/0.45)]">
                {filtered.map((finding) => (
                  <div
                    key={`${finding.rule}-${finding.location}`}
                    className="group relative flex items-start gap-4 px-5 py-4 transition-colors hover:bg-[rgb(var(--od-surface-2)/0.45)]"
                  >
                    <span
                      className={cn(
                        'absolute left-0 top-0 h-full w-[2px] opacity-70 transition-opacity group-hover:opacity-100',
                        finding.severity === 'critical' && 'bg-sev-critical',
                        finding.severity === 'high' && 'bg-sev-high',
                        finding.severity === 'medium' && 'bg-sev-medium',
                        finding.severity === 'low' && 'bg-sev-low'
                      )}
                    />
                    <div className="min-w-0 flex-1 pl-3">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <span
                          className={cn(
                            'rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider',
                            SEVERITY_BADGE[finding.severity]
                          )}
                        >
                          {finding.severity}
                        </span>
                        <span className="text-sm font-medium text-[rgb(var(--od-fg))]">
                          {finding.rule}
                        </span>
                      </div>
                      <p className="mt-1.5 font-mono text-[11px] text-[rgb(var(--od-faint))]">
                        {finding.location}
                      </p>
                      <p className="mt-2 text-xs leading-relaxed text-[rgb(var(--od-muted))]">
                        {finding.detail}
                      </p>
                    </div>
                    <span className="mt-0.5 shrink-0 rounded border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.5)] px-1.5 py-0.5 font-mono text-[10px] text-[rgb(var(--od-muted))]">
                      {finding.engine}
                    </span>
                  </div>
                ))}

                {filtered.length === 0 && (
                  <div className="px-5 py-12 text-center text-sm text-[rgb(var(--od-faint))]">
                    No findings at this severity in the sample set.
                  </div>
                )}
              </div>
            </div>
          </Reveal>
        </div>
    </Section>
  );
}
