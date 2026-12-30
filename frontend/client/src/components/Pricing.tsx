import { Github, Check, Sparkles, Info } from 'lucide-react';
import { Button } from './ui/button';
import { cn } from '../lib/utils';
import { AuthService } from '../lib/auth';
import { Reveal } from './Reveal';
import { Section, SectionHeading } from './landing/kit';

const FREE_FEATURES = [
  'GitHub OAuth sign-in — no credit card',
  'Scan any repository up to 500 MB',
  'Semgrep, Bandit & ESLint Security',
  'Deduplicated, severity-graded findings',
  'Risk score + full scan history',
  'Reports from recorded scans',
];

const FREE_LIMITS = [
  { label: 'Scans per repo', value: '5 — resets on new commits' },
  { label: 'Concurrent scans', value: '5' },
  { label: 'Clone timeout', value: '120 s' },
];

export function Pricing() {
  const handleGetStarted = () => {
    AuthService.startGitHubAuth();
  };

  return (
    <Section id="pricing" tone="elevated" backdrop="grid-soft">
      <Reveal>
        <SectionHeading
          index="07"
          eyebrow="Pricing"
          title={
            <>
              Free to use,{" "}
              <span className="text-[rgb(var(--od-accent))]">open about limits.</span>
            </>
          }
          lead="ReVAMP is currently free. There are no paid tiers yet — and when they ship, we'll price them here."
        />
      </Reveal>

        <div className="mt-14 grid md:grid-cols-2 gap-6 max-w-4xl">
          {/* Featured — Free */}
          <Reveal>
            <div className="relative h-full rounded-2xl border border-[rgb(var(--od-accent)/0.35)] bg-[rgb(var(--od-surface)/0.7)] p-8">
              <span className="absolute -top-3 left-8 inline-flex items-center gap-1.5 rounded-full bg-[rgb(var(--od-accent))] px-3 py-1 text-xs font-semibold text-[rgb(var(--od-bg))]">
                <Sparkles className="h-3 w-3" />
                Current offering
              </span>

              <h3 className="font-display text-xl font-semibold text-[rgb(var(--od-fg))]">
                Free
              </h3>
              <div className="mt-3 flex items-end gap-2">
                <span className="font-display text-5xl font-semibold text-[rgb(var(--od-fg))]">
                  $0
                </span>
                <span className="pb-1.5 text-sm text-[rgb(var(--od-faint))]">
                  per user, today
                </span>
              </div>
              <p className="mt-4 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                Everything the platform does today, unlocked with a GitHub
                sign-in.
              </p>

              <ul className="mt-6 space-y-3">
                {FREE_FEATURES.map((feat) => (
                  <li key={feat} className="flex items-start gap-3 text-sm text-[rgb(var(--od-muted))]">
                    <Check className="mt-0.5 h-4 w-4 shrink-0 text-[rgb(var(--od-mint))]" />
                    {feat}
                  </li>
                ))}
              </ul>

              <div className="mt-6 rounded-xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-bg)/0.5)] p-4">
                <div className="text-xs font-mono uppercase tracking-widest text-[rgb(var(--od-faint))]">
                  Current limits
                </div>
                <dl className="mt-3 space-y-2.5">
                  {FREE_LIMITS.map((lim) => (
                    <div key={lim.label} className="flex items-baseline justify-between gap-4 text-sm">
                      <dt className="text-[rgb(var(--od-muted))]">{lim.label}</dt>
                      <dd className="text-right font-mono text-xs text-[rgb(var(--od-fg))]">
                        {lim.value}
                      </dd>
                    </div>
                  ))}
                </dl>
              </div>

              <Button
                onClick={handleGetStarted}
                className="mt-7 w-full h-12 bg-[rgb(var(--od-fg))] text-[rgb(var(--od-bg))] hover:bg-[rgb(var(--od-accent))] font-semibold"
              >
                <Github className="h-5 w-5" />
                Sign in with GitHub
              </Button>
            </div>
          </Reveal>

          {/* Roadmap / scale */}
          <Reveal delay={120}>
            <div className="h-full rounded-2xl border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface)/0.5)] p-8 flex flex-col">
              <h3 className="font-display text-xl font-semibold text-[rgb(var(--od-fg))]">
                At scale
              </h3>
              <p className="mt-3 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                Self-hosted deployments, SSO, and SLAs are under consideration
                for teams that need them. Pricing will be published here when
                these ship.
              </p>

              <div className="mt-6 flex-1 space-y-3">
                {[
                  'Self-hosted / on-prem deployment',
                  'Custom rule sets & engines',
                  'SSO / SAML for organizations',
                  'Dedicated support & SLA',
                ].map((item) => (
                  <div
                    key={item}
                    className="flex items-center gap-3 rounded-lg border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-bg)/0.4)] px-4 py-3 text-sm text-[rgb(var(--od-muted))]"
                  >
                    <Info className="h-4 w-4 shrink-0 text-[rgb(var(--od-faint))]" />
                    {item}
                  </div>
                ))}
              </div>

              <div className={cn(
                'mt-6 rounded-lg border border-dashed border-[rgb(var(--od-border)/0.9)] px-4 py-3 text-xs leading-snug text-[rgb(var(--od-faint))]'
              )}>
                No paid tiers exist yet — nothing here is being sold.
              </div>
            </div>
          </Reveal>
        </div>
    </Section>
  );
}
