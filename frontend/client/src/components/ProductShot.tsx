import { Sparkles, Terminal } from "lucide-react";
import { WindowChrome, Section, SectionHeading, ProofBand } from "./landing/kit";

const CONSOLE_FINDINGS = [
  { severity: "critical", title: "SQL Injection", location: "src/api/users.py:42", engine: "semgrep" },
  { severity: "high", title: "Command Injection", location: "src/utils/runner.js:87", engine: "semgrep" },
  { severity: "high", title: "Hardcoded Secret", location: ".env.example:9", engine: "bandit" },
  { severity: "medium", title: "Reflected XSS", location: "src/views/profile.tsx:31", engine: "eslint" },
] as const;

const SEVERITY_BAR: Record<string, string> = {
  critical: "bg-sev-critical",
  high: "bg-sev-high",
  medium: "bg-sev-medium",
  low: "bg-sev-low",
};

const ENGINES = ["Semgrep", "Bandit", "ESLint Security", "CodeQL"];

const LANGUAGES = ["Python", "TypeScript", "Java", "Go", "Ruby", "PHP", "C#"];

/** Static product shot — mirrors the real findings + AI patch surface. */
function ConsoleMock() {
  return (
    <div className="relative">
      <div className="absolute -inset-10 -z-10 rounded-full bg-[rgb(var(--od-accent)/0.07)] blur-[110px]" />

      <WindowChrome
        title={
          <span className="inline-flex items-center gap-2">
            <Terminal className="h-3 w-3" />
            revamp · acme-api · main
          </span>
        }
        meta={
          <span className="inline-flex items-center gap-1.5">
            <span className="od-pulse-dot !h-1.5 !w-1.5" />
            scanning
          </span>
        }
      >
        <div className="grid grid-cols-1 sm:grid-cols-[minmax(0,0.9fr)_minmax(0,1.35fr)]">
          {/* Findings rail */}
          <div className="border-b border-[rgb(var(--od-border)/0.6)] sm:border-b-0 sm:border-r">
            <div className="flex items-center justify-between border-b border-[rgb(var(--od-border)/0.5)] px-4 py-2.5">
              <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-[rgb(var(--od-faint))]">
                findings
              </span>
              <span className="font-mono text-[10px] text-[rgb(var(--od-faint))]">52</span>
            </div>
            <ul>
              {CONSOLE_FINDINGS.map((finding, index) => (
                <li
                  key={finding.title}
                  className={`flex items-start gap-2.5 border-b border-[rgb(var(--od-border)/0.4)] px-4 py-2.5 last:border-b-0 ${
                    index === 0 ? "bg-[rgb(var(--od-surface-2)/0.55)]" : ""
                  }`}
                >
                  <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${SEVERITY_BAR[finding.severity]}`} />
                  <div className="min-w-0 flex-1">
                    <p
                      className={`truncate text-[13px] ${
                        index === 0
                          ? "font-medium text-[rgb(var(--od-fg))]"
                          : "text-[rgb(var(--od-muted))]"
                      }`}
                    >
                      {finding.title}
                    </p>
                    <p className="truncate font-mono text-[10px] text-[rgb(var(--od-faint))]">{finding.location}</p>
                  </div>
                  <span className="shrink-0 font-mono text-[10px] text-[rgb(var(--od-faint))]">{finding.engine}</span>
                </li>
              ))}
            </ul>
          </div>

          {/* Detail + AI patch */}
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2 border-b border-[rgb(var(--od-border)/0.5)] px-4 py-2.5">
              <span className="rounded border border-sev-critical/40 bg-sev-critical/10 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-sev-critical">
                critical
              </span>
              <span className="truncate font-mono text-[10px] text-[rgb(var(--od-faint))]">
                CWE-89 · src/api/users.py
              </span>
              <span className="ml-auto inline-flex items-center gap-1.5 rounded-md border border-[rgb(var(--od-accent)/0.35)] bg-[rgb(var(--od-accent)/0.12)] px-2 py-1 text-[10px] font-medium text-[rgb(var(--od-accent))]">
                <Sparkles className="h-3 w-3" />
                AI patch
              </span>
            </div>

            <div className="px-4 py-3">
              <p className="text-[12px] leading-relaxed text-[rgb(var(--od-muted))]">
                User input is concatenated into a SQL statement — an attacker can alter the query and read the
                whole database.
              </p>

              <div className="mt-3 overflow-hidden rounded-lg border border-[rgb(var(--od-border)/0.7)] font-mono text-[11px] leading-5">
                <div className="flex items-center justify-between border-b border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg-elevated)/0.6)] px-3 py-1.5">
                  <span className="text-[rgb(var(--od-faint))]">users.py · 42</span>
                  <span className="text-[rgb(var(--od-faint))]">verified</span>
                </div>
                <div className="px-3 py-2">
                  <div className="flex gap-3 text-[rgb(var(--od-faint))]">
                    <span className="w-5 shrink-0 text-right">41</span>
                    <span>query = f&quot;SELECT * FROM users WHERE id = {'{'}user_id{'}'}&quot;</span>
                  </div>
                  <div className="flex gap-3 bg-sev-critical/10 text-sev-critical">
                    <span className="w-5 shrink-0 text-right opacity-70">42</span>
                    <span>- cursor.execute(query)</span>
                  </div>
                  <div className="flex gap-3 bg-[rgb(var(--od-mint)/0.12)] text-[rgb(var(--od-mint))]">
                    <span className="w-5 shrink-0 text-right opacity-70">42</span>
                    <span>+ cursor.execute(&quot;SELECT * FROM users WHERE id = %s&quot;, (user_id,))</span>
                  </div>
                  <div className="flex gap-3 text-[rgb(var(--od-faint))]">
                    <span className="w-5 shrink-0 text-right">43</span>
                    <span>return cursor.fetchone()</span>
                  </div>
                </div>
              </div>
            </div>

            <div className="flex items-center gap-3 border-t border-[rgb(var(--od-border)/0.5)] px-4 py-2 font-mono text-[10px] text-[rgb(var(--od-faint))]">
              <span>semgrep</span>
              <span className="h-2 w-px bg-[rgb(var(--od-border))]" />
              <span>bandit</span>
              <span className="h-2 w-px bg-[rgb(var(--od-border))]" />
              <span>eslint-security</span>
              <span className="ml-auto">12,408 lines · 1m 04s</span>
            </div>
          </div>
        </div>
      </WindowChrome>
    </div>
  );
}

export function ProductShot() {
  return (
    <Section id="product" tone="elevated" backdrop="grid-soft">
      <div className="grid gap-10 lg:grid-cols-12 lg:gap-14">
        <div className="lg:col-span-4">
          <SectionHeading
            index="01"
            eyebrow="The product"
            title={
              <>
                One screen,{" "}
                <span className="text-[rgb(var(--od-accent))]">every finding.</span>
              </>
            }
            lead="Findings arrive ranked, deduplicated and explained — with the exact file, the exact line and a patch you can read before you accept it."
          />

          <div className="mt-8 space-y-4">
            {[
              { label: "Engines", items: ENGINES },
              { label: "Languages", items: LANGUAGES },
            ].map((row) => (
              <div key={row.label}>
                <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-[rgb(var(--od-faint))]">
                  {row.label}
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {row.items.map((item) => (
                    <span
                      key={item}
                      className="rounded-md border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface-2)/0.5)] px-2 py-1 font-mono text-[11px] text-[rgb(var(--od-muted))]"
                    >
                      {item}
                    </span>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="lg:col-span-8">
          <ConsoleMock />
        </div>
      </div>

      <div className="mt-14">
        <ProofBand
          items={[
            { label: "Analyzers", value: "4" },
            { label: "Languages", value: "7+" },
            { label: "Deduplicated", value: "100%" },
            { label: "Setup time", value: "0 min" },
          ]}
        />
      </div>
    </Section>
  );
}
