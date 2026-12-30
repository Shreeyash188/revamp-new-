import { Link } from 'react-router-dom';
import { Github, ArrowRight, BookOpen } from 'lucide-react';
import { Button } from './ui/button';
import { AuthService } from '../lib/auth';
import { Reveal } from './Reveal';
import { Section, Eyebrow } from './landing/kit';

const DOC_TOPICS = [
  'Quick start guide',
  'Severity levels',
  'How scanning works',
  'Reading a finding',
  'Branches',
  'REST API',
];

export function DocumentationPreview() {
  const handleGetStarted = () => {
    AuthService.startGitHubAuth();
  };

  return (
    <Section id="docs" contentClassName="!py-16 lg:!py-20">
      <Reveal>
        <div className="relative overflow-hidden rounded-3xl border border-[rgb(var(--od-border-strong)/0.5)] bg-[rgb(var(--od-bg-elevated))] px-8 py-16 text-center md:px-16 md:py-20">
          <div className="absolute inset-0 od-grid od-grid-fade opacity-30" />
          <div className="absolute left-1/2 top-0 h-72 w-[640px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-[rgb(var(--od-accent)/0.1)] blur-[110px]" />

          <div className="relative z-10 mx-auto max-w-2xl">
            <div className="flex justify-center">
              <Eyebrow index="08">Get started</Eyebrow>
            </div>

            <div className="mt-6 inline-flex items-center gap-2 rounded-full border border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface)/0.6)] px-3.5 py-1.5 text-xs font-medium text-[rgb(var(--od-muted))] backdrop-blur-sm">
              <BookOpen className="h-3.5 w-3.5 text-[rgb(var(--od-accent))]" />
              Documentation &amp; getting started
            </div>

            <h2 className="mt-7 font-display text-3xl font-semibold leading-[1.08] tracking-tight text-[rgb(var(--od-fg))] md:text-5xl">
              Get your first risk score
              <br />
              <span className="bg-gradient-to-r from-[rgb(var(--od-accent))] to-[rgb(var(--od-accent-2))] bg-clip-text text-transparent">
                in a few minutes.
              </span>
            </h2>

            <p className="mx-auto mt-5 max-w-xl text-base leading-relaxed text-[rgb(var(--od-muted))] md:text-lg">
              Sign in with GitHub, pick a repository, and ReVAMP runs the full
              pipeline — findings, risk score, and history included.
            </p>

            <div className="mt-9 flex flex-col justify-center gap-3 sm:flex-row">
              <Button
                onClick={handleGetStarted}
                size="lg"
                className="h-12 gap-2 rounded-lg bg-[rgb(var(--od-fg))] px-7 text-[15px] font-semibold text-[rgb(var(--od-bg))] transition-colors hover:bg-[rgb(var(--od-accent))]"
              >
                <Github className="h-5 w-5" />
                Sign in with GitHub
              </Button>
              <Button
                asChild
                size="lg"
                variant="outline"
                className="h-12 gap-2 rounded-lg border-[rgb(var(--od-border)/0.8)] bg-[rgb(var(--od-surface)/0.4)] px-7 text-[15px] text-[rgb(var(--od-fg))] backdrop-blur-sm hover:bg-[rgb(var(--od-surface-2)/0.7)]"
              >
                <Link to="/docs">
                  Read the docs
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </Button>
            </div>

            <div className="mt-10 flex flex-wrap items-center justify-center gap-2">
              {DOC_TOPICS.map((topic) => (
                <Link
                  key={topic}
                  to="/docs"
                  className="rounded-md border border-[rgb(var(--od-border)/0.7)] bg-[rgb(var(--od-surface)/0.5)] px-3 py-1.5 font-mono text-[11px] text-[rgb(var(--od-muted))] transition-colors hover:border-[rgb(var(--od-accent)/0.4)] hover:text-[rgb(var(--od-fg))]"
                >
                  {topic}
                </Link>
              ))}
            </div>
          </div>
        </div>
      </Reveal>
    </Section>
  );
}
