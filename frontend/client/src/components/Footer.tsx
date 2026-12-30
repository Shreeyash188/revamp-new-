import { Github, ArrowUpRight, ArrowUp } from 'lucide-react';
import { Link } from 'react-router-dom';
import Logo from './Logo';
import { AuthService } from '../lib/auth';

const PRODUCT_LINKS = [
  { label: 'Features', id: 'features' },
  { label: 'Pipeline', id: 'pipeline' },
  { label: 'Findings', id: 'findings' },
  { label: 'Methodology', id: 'methodology' },
  { label: 'Pricing', id: 'pricing' },
];

const ENGINES = ['Semgrep', 'Bandit', 'ESLint Security', 'CodeQL'];

function FooterHeading({ children }: { children: React.ReactNode }) {
  return (
    <h4 className="font-mono text-[11px] font-semibold uppercase tracking-[0.18em] text-[rgb(var(--od-fg))]">
      {children}
    </h4>
  );
}

export function Footer() {
  const scrollToSection = (id: string) => {
    const element = document.getElementById(id);
    if (element) {
      element.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <footer className="relative border-t border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-bg-elevated))]">
      <div className="pointer-events-none absolute inset-0 od-grid opacity-10" />

      <div className="relative mx-auto max-w-7xl px-6 py-16">
        <div className="grid grid-cols-1 gap-12 md:grid-cols-12">
          {/* Brand */}
          <div className="md:col-span-5">
            <Logo />
            <p className="mt-5 max-w-sm text-sm leading-relaxed text-[rgb(var(--od-muted))]">
              Repository vulnerability assessment &amp; monitoring for GitHub —
              static analysis that fits into your existing workflow, with
              verified AI patches attached to every finding.
            </p>
            <div className="mt-6 flex flex-wrap gap-2">
              {ENGINES.map((engine) => (
                <span
                  key={engine}
                  className="rounded-md border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface)/0.5)] px-2 py-1 font-mono text-[11px] text-[rgb(var(--od-muted))]"
                >
                  {engine}
                </span>
              ))}
            </div>
          </div>

          {/* Product */}
          <div className="md:col-span-3">
            <FooterHeading>Product</FooterHeading>
            <ul className="mt-5 space-y-3">
              {PRODUCT_LINKS.map((link) => (
                <li key={link.id}>
                  <button
                    onClick={() => scrollToSection(link.id)}
                    className="text-sm text-[rgb(var(--od-muted))] transition-colors hover:text-[rgb(var(--od-accent))]"
                  >
                    {link.label}
                  </button>
                </li>
              ))}
            </ul>
          </div>

          {/* Resources */}
          <div className="md:col-span-2">
            <FooterHeading>Resources</FooterHeading>
            <ul className="mt-5 space-y-3 text-sm">
              <li>
                <Link
                  to="/docs"
                  className="inline-flex items-center gap-1 text-[rgb(var(--od-muted))] transition-colors hover:text-[rgb(var(--od-accent))]"
                >
                  Documentation
                  <ArrowUpRight className="h-3.5 w-3.5" />
                </Link>
              </li>
              <li>
                <button
                  onClick={() => AuthService.startGitHubAuth()}
                  className="inline-flex items-center gap-1 text-[rgb(var(--od-muted))] transition-colors hover:text-[rgb(var(--od-accent))]"
                >
                  Sign in with GitHub
                  <Github className="h-3.5 w-3.5" />
                </button>
              </li>
            </ul>
          </div>

          {/* Legal */}
          <div className="md:col-span-2">
            <FooterHeading>Legal</FooterHeading>
            <ul className="mt-5 space-y-3 text-sm text-[rgb(var(--od-muted))]">
              <li>
                <a href="#" className="transition-colors hover:text-[rgb(var(--od-accent))]">
                  Privacy
                </a>
              </li>
              <li>
                <a href="#" className="transition-colors hover:text-[rgb(var(--od-accent))]">
                  Terms
                </a>
              </li>
            </ul>
          </div>
        </div>

        <div className="mt-14 flex flex-col items-center justify-between gap-4 border-t border-[rgb(var(--od-border)/0.7)] pt-6 md:flex-row">
          <p className="text-xs text-[rgb(var(--od-faint))]">
            © {new Date().getFullYear()} ReVAMP — Repository Vulnerability
            Assessment &amp; Monitoring Platform.
          </p>
          <div className="flex items-center gap-5">
            <span className="text-xs text-[rgb(var(--od-faint))]">
              Powered by open-source static analysis.
            </span>
            <button
              onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-[rgb(var(--od-border)/0.7)] text-[rgb(var(--od-muted))] transition-colors hover:border-[rgb(var(--od-accent)/0.4)] hover:text-[rgb(var(--od-fg))]"
              aria-label="Back to top"
            >
              <ArrowUp className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </footer>
  );
}
