import { Github, ShieldCheck, Sparkles, ArrowRight, Play, Zap, Eye } from "lucide-react";
import { AuthService } from "../lib/auth";
import ShaderHero from "./ui/animated-shader-hero";

/**
 * Premium hero — shader ambient + editorial headline + floating preview teaser.
 * Feels like Linear × Vercel: confident typography, soft shader, no clutter.
 */
export function Hero() {
  const handleGetStarted = () => AuthService.startGitHubAuth();
  const scrollToFindings = () =>
    document.getElementById("findings")?.scrollIntoView({ behavior: "smooth", block: "start" });

  return (
    <section className="relative bg-[rgb(var(--od-bg))]">
      <ShaderHero
        className="min-h-[92vh] pt-16 pb-10"
        trustBadge={{
          text: "AI-assisted remediation is live  ·  Free during beta",
          icons: [<Sparkles key="s" className="h-3.5 w-3.5" />],
        }}
        headline={{
          line1: "Find vulnerabilities",
          line2: "before they ship.",
        }}
        subtitle="Connect a GitHub repo. ReVAMP clones, detects the language, runs Semgrep, Bandit and ESLint Security in parallel — and returns a deduplicated, severity-ranked backlog with a verified AI patch for every finding."
        buttons={{
          primary: { text: "Scan a repository  →", onClick: handleGetStarted },
          secondary: { text: "See live findings", onClick: scrollToFindings },
        }}
      />

      {/* Floating proof strip — overlaps the shader bottom edge */}
      <div className="relative z-20 mx-auto -mt-14 max-w-6xl px-6">
        <div className="grid grid-cols-2 gap-3 rounded-2xl border border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg-elevated)/0.9)] p-3 backdrop-blur-xl sm:grid-cols-4 sm:p-4">
          {[
            { k: "4 engines", v: "Semgrep · Bandit · ESLint · CodeQL", icon: Zap },
            { k: "7+ languages", v: "Python, TS, Go, Java & more", icon: Eye },
            { k: "Zero config", v: "OAuth only — no YAML, no CLI", icon: ShieldCheck },
            { k: "Verified patches", v: "Syntax check + local verification", icon: Sparkles },
          ].map((item) => (
            <div
              key={item.k}
              className="flex items-center gap-3 rounded-xl border border-[rgb(var(--od-border)/0.5)] bg-[rgb(var(--od-surface)/0.6)] px-3 py-3 sm:px-4"
            >
              <div className="hidden h-8 w-8 items-center justify-center rounded-lg border border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg)/0.6)] text-[rgb(var(--od-accent))] sm:flex">
                <item.icon className="h-4 w-4" />
              </div>
              <div className="min-w-0">
                <p className="text-[13px] font-semibold leading-none text-[rgb(var(--od-fg))]">{item.k}</p>
                <p className="mt-1 truncate text-[11px] leading-none text-[rgb(var(--od-muted))]">{item.v}</p>
              </div>
            </div>
          ))}
        </div>

        <p className="mt-3 text-center font-mono text-[11px] text-[rgb(var(--od-faint))]">
          No credit card · Scans up to 500 MB · 5 concurrent scans free
        </p>
      </div>
    </section>
  );
}

export const HERO_POINTS = [
  { icon: ShieldCheck, label: "Open-source analyzers", detail: "No vendor lock-in" },
  { icon: Github, label: "GitHub-native", detail: "OAuth, no setup" },
  { icon: Sparkles, label: "AI-verified patches", detail: "Reviewed before you merge" },
  { icon: Play, label: "Live findings", detail: "Filter by severity" },
];
