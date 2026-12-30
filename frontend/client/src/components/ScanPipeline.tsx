import { GitBranch, Languages, Cpu, ListFilter } from 'lucide-react';
import { Reveal } from './Reveal';
import { Section, SectionHeading } from './landing/kit';

const stages = [
  {
    title: 'Select',
    description:
      'Authenticate with GitHub and choose a repository and branch to scan.',
    icon: GitBranch,
    tag: 'auth + selection',
  },
  {
    title: 'Clone & detect',
    description:
      'The repository is cloned into a workspace and its language is detected.',
    icon: Languages,
    tag: 'language routing',
  },
  {
    title: 'Analyze',
    description:
      'Semgrep, Bandit, and ESLint Security run in parallel across the codebase.',
    icon: Cpu,
    tag: 'parallel engines',
  },
  {
    title: 'Dedupe & score',
    description:
      'Findings are merged, deduplicated, and weighted into a severity risk score.',
    icon: ListFilter,
    tag: 'risk score',
  },
];

export function ScanPipeline() {
  return (
    <Section id="pipeline" tone="elevated" backdrop="grid-soft">
      <Reveal>
        <SectionHeading
          index="03"
          eyebrow="Scan pipeline"
          title="From repository to risk score in one pass"
          lead="ReVAMP orchestrates the entire scan as a single pipeline — no tooling to install, no config to maintain."
        />
      </Reveal>

        <div className="relative mt-16">
          {/* Connector line + traveling pulse (desktop only) */}
          <div className="absolute top-[22px] inset-x-8 hidden lg:block h-px bg-gradient-to-r from-[rgb(var(--od-border)/0.3)] via-[rgb(var(--od-border-strong)/0.6)] to-[rgb(var(--od-border)/0.3)]">
            <span className="od-flow-dot" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-10 lg:gap-6">
            {stages.map((stage, i) => (
              <Reveal key={stage.title} delay={i * 110}>
                <div className="relative flex flex-col items-center lg:items-start text-center lg:text-left">
                  {/* Node */}
                  <div className="relative z-10 flex h-11 w-11 items-center justify-center rounded-full border border-[rgb(var(--od-border-strong)/0.8)] bg-[rgb(var(--od-bg-elevated))] text-[rgb(var(--od-accent))]">
                    <stage.icon className="h-5 w-5" />
                    <span className="absolute -top-1.5 -right-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-[rgb(var(--od-accent))] font-mono text-[10px] font-bold text-[rgb(var(--od-bg))]">
                      {i + 1}
                    </span>
                  </div>

                  {/* Text */}
                  <div className="mt-5 flex h-full flex-col">
                    <h3 className="font-display text-lg font-medium text-[rgb(var(--od-fg))]">
                      {stage.title}
                    </h3>
                    <p className="mt-2 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                      {stage.description}
                    </p>
                    <span className="mt-3 inline-flex items-center gap-1.5 self-center lg:self-start font-mono text-[10px] uppercase tracking-widest text-[rgb(var(--od-faint))]">
                      <span className="h-1 w-1 rounded-full bg-[rgb(var(--od-accent))]" />
                      {stage.tag}
                    </span>
                  </div>
                </div>
              </Reveal>
            ))}
          </div>
        </div>
    </Section>
  );
}
