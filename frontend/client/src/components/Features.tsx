import {
  Github,
  Languages,
  Cpu,
  ListFilter,
  Gauge,
  History,
  Sparkles,
  ArrowUpRight,
} from "lucide-react";
import { Reveal } from "./Reveal";
import { Section, SectionHeading, GradientText, Panel, Note } from "./landing/kit";

const capabilities = [
  {
    title: 'GitHub-driven scans',
    description:
      'Authenticate with GitHub and pick any repository and branch. No CLI, no YAML, no setup.',
    icon: Github,
    tag: 'auth + selection',
  },
  {
    title: 'Automatic language detection',
    description:
      'Each repository is cloned and analyzed to detect the language before routing to the right tooling.',
    icon: Languages,
    tag: 'clone → detect',
  },
  {
    title: 'Parallel static analysis',
    description:
      'Semgrep, Bandit, and ESLint Security run concurrently, with results merged into a single view.',
    icon: Cpu,
    tag: '3 engines',
  },
  {
    title: 'Deduplicated findings',
    description:
      'Results are normalized and deduplicated across engines so one issue shows up once — not three times.',
    icon: ListFilter,
    tag: 'merge → dedupe',
  },
  {
    title: 'Severity risk score',
    description:
      'A weighted score derived from each finding severity gives you an at-a-glance posture for a repo.',
    icon: Gauge,
    tag: 'critical×10 · high×5',
  },
  {
    title: 'History & reports',
    description:
      'Every scan is recorded. Re-open past results and regenerate reports from your dashboard.',
    icon: History,
    tag: 'audit trail',
  },
];

function FeatureIcon({ icon: Icon }: { icon: typeof Github }) {
  return (
    <div className="flex h-10 w-10 items-center justify-center rounded-lg border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-bg)/0.6)] text-[rgb(var(--od-accent))] transition-colors group-hover:border-[rgb(var(--od-accent)/0.4)] group-hover:bg-[rgb(var(--od-accent)/0.1)]">
      <Icon className="h-5 w-5" />
    </div>
  );
}

export function Features() {
  return (
    <Section id="features" backdrop="grid-soft">
      <SectionHeading
        index="02"
        eyebrow="Capabilities"
        title={
          <>
            A complete scan pipeline,{" "}
            <GradientText>not a point tool.</GradientText>
          </>
        }
        lead="From GitHub handshake to risk score, every step is handled automatically — so security reviews stop being a project and start being a routine."
      />

      {/* Bento: one feature card + one AI card, then the rest */}
      <div className="mt-14 grid grid-cols-1 gap-5 lg:grid-cols-6">
        <Reveal className="lg:col-span-4">
          <Panel interactive className="h-full p-8">
            <div className="flex flex-wrap items-start justify-between gap-6">
              <div className="max-w-md">
                <FeatureIcon icon={capabilities[0].icon} />
                <h3 className="mt-5 font-display text-2xl font-medium tracking-tight text-[rgb(var(--od-fg))]">
                  {capabilities[0].title}
                </h3>
                <p className="mt-3 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                  {capabilities[0].description}
                </p>
              </div>

              {/* Mini repo picker */}
              <div className="w-full max-w-xs rounded-xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-bg)/0.5)] p-3">
                <div className="flex items-center gap-2 px-1 pb-2 font-mono text-[10px] uppercase tracking-[0.18em] text-[rgb(var(--od-faint))]">
                  <Github className="h-3 w-3" />
                  repositories
                </div>
                {[
                  { name: 'acme-api', branch: 'main', lang: 'python' },
                  { name: 'auth-service', branch: 'develop', lang: 'typescript' },
                  { name: 'billing-app', branch: 'main', lang: 'go' },
                ].map((repo, index) => (
                  <div
                    key={repo.name}
                    className={`flex items-center gap-2 rounded-lg px-2 py-2 ${
                      index === 0 ? "bg-[rgb(var(--od-surface-2)/0.7)]" : ""
                    }`}
                  >
                    <span
                      className={`h-1.5 w-1.5 rounded-full ${
                        index === 0 ? "bg-[rgb(var(--od-accent))]" : "bg-[rgb(var(--od-border-strong))]"
                      }`}
                    />
                    <span className="font-mono text-[11px] text-[rgb(var(--od-fg))]">{repo.name}</span>
                    <span className="ml-auto font-mono text-[10px] text-[rgb(var(--od-faint))]">
                      {repo.lang}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          </Panel>
        </Reveal>

        <Reveal delay={80} className="lg:col-span-2">
          <Panel interactive className="flex h-full flex-col p-8">
            <div className="flex items-center justify-between">
              <FeatureIcon icon={Sparkles} />
              <span className="rounded-full border border-[rgb(var(--od-accent)/0.3)] bg-[rgb(var(--od-accent)/0.1)] px-2.5 py-1 font-mono text-[10px] uppercase tracking-wider text-[rgb(var(--od-accent))]">
                new
              </span>
            </div>
            <h3 className="mt-5 font-display text-xl font-medium tracking-tight text-[rgb(var(--od-fg))]">
              AI-generated fixes
            </h3>
            <p className="mt-3 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
              Every finding can be turned into a patch. The model proposes a
              change, and the pipeline verifies it before
              you ever see a diff.
            </p>
            <ul className="mt-5 space-y-2 text-[13px] text-[rgb(var(--od-muted))]">
              {['Syntax + rescan verification', 'Minimal-diff guardrails', 'Reviewable unified diff'].map((item) => (
                <li key={item} className="flex items-center gap-2.5">
                  <span className="h-1 w-1 rounded-full bg-[rgb(var(--od-accent))]" />
                  {item}
                </li>
              ))}
            </ul>
          </Panel>
        </Reveal>

        {capabilities.slice(1).map((cap, index) => (
          <Reveal
            key={cap.title}
            delay={index * 70}
            className={index < 3 ? "lg:col-span-2" : "lg:col-span-3"}
          >
            <Panel interactive className="h-full p-7">
              <div className="flex items-center justify-between">
                <FeatureIcon icon={cap.icon} />
                <span className="font-mono text-[10px] uppercase tracking-[0.16em] text-[rgb(var(--od-faint))]">
                  {cap.tag}
                </span>
              </div>
              <h3 className="mt-5 font-display text-lg font-medium tracking-tight text-[rgb(var(--od-fg))]">
                {cap.title}
              </h3>
              <p className="mt-2 text-sm leading-relaxed text-[rgb(var(--od-muted))]">
                {cap.description}
              </p>
            </Panel>
          </Reveal>
        ))}
      </div>

      <Reveal delay={120}>
        <div className="mt-8 flex flex-wrap items-center justify-between gap-4">
          <Note>
            Every capability above runs on the same scan — one repository, one
            pass, one report.
          </Note>
          <a
            href="#methodology"
            className="inline-flex items-center gap-1.5 font-mono text-[11px] uppercase tracking-[0.16em] text-[rgb(var(--od-accent))] transition-opacity hover:opacity-80"
          >
            how severity is decided
            <ArrowUpRight className="h-3.5 w-3.5" />
          </a>
        </div>
      </Reveal>
    </Section>
  );
}
