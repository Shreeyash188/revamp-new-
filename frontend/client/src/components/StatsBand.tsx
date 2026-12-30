import { ShieldCheck, Zap, Clock3, Layers, Sparkles, GitBranch } from "lucide-react";
import { Reveal } from "./Reveal";
import { AnimatedNumber } from "./ui/animated-number";

type Stat = {
  value: number | string;
  prefix?: string;
  suffix?: string;
  label: string;
  sub: string;
  icon: typeof Layers;
};

const STATS: Stat[] = [
  { value: 4, label: "analyzers", sub: "Semgrep · Bandit · ESLint · CodeQL", icon: Layers },
  { value: 7, suffix: "+", label: "languages", sub: "PY · TS · Go · Java · PHP · Ruby · C#", icon: GitBranch },
  { value: 2, prefix: "< ", suffix: "m", label: "median scan", sub: "Parallel execution", icon: Clock3 },
  { value: 100, suffix: "%", label: "deduplicated", sub: "One issue, once", icon: ShieldCheck },
  { value: "∞", label: "AI patches", sub: "Verified by syntax + rescan", icon: Sparkles },
  { value: 0, label: "config files", sub: "OAuth and go", icon: Zap },
];

export function StatsBand() {
  return (
    <section className="relative border-y border-[rgb(var(--od-border)/0.55)] bg-[rgb(var(--od-bg-elevated))] py-10">
      <div className="pointer-events-none absolute inset-0 od-grid opacity-20 od-grid-fade" />
      <div className="relative mx-auto max-w-7xl px-6">
        <Reveal>
          <div className="grid grid-cols-2 gap-px overflow-hidden rounded-2xl border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-border)/0.65)] md:grid-cols-3 lg:grid-cols-6">
            {STATS.map((s) => (
              <div key={s.label} className="bg-[rgb(var(--od-surface)/0.7)] px-5 py-6 text-center backdrop-blur-sm">
                <div className="mx-auto flex h-8 w-8 items-center justify-center rounded-lg border border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg)/0.6)] text-[rgb(var(--od-accent))]">
                  <s.icon className="h-4 w-4" />
                </div>
                <p className="mt-3 font-display text-2xl font-semibold tracking-tight text-[rgb(var(--od-fg))] sm:text-[1.7rem]">
                  {typeof s.value === "number" ? (
                    <AnimatedNumber value={s.value} prefix={s.prefix} suffix={s.suffix} />
                  ) : (
                    s.value
                  )}
                </p>
                <p className="mt-1 font-mono text-[11px] uppercase tracking-[0.14em] text-[rgb(var(--od-faint))]">
                  {s.label}
                </p>
                <p className="mt-1 font-mono text-[11px] leading-snug text-[rgb(var(--od-muted))]">
                  {s.sub}
                </p>
              </div>
            ))}
          </div>
        </Reveal>
      </div>
    </section>
  );
}
