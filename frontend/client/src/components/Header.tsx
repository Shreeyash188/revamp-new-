import { Link } from 'react-router-dom';
import { Button } from './ui/button';
import { Github, ArrowUpRight } from 'lucide-react';
import { AuthService } from '../lib/auth';
import { useState, useEffect } from 'react';
import { cn } from '../lib/utils';
import Logo from './Logo';

const NAV_ITEMS = [
  { label: 'Product', id: 'product' },
  { label: 'Capabilities', id: 'features' },
  { label: 'Pipeline', id: 'pipeline' },
  { label: 'Findings', id: 'findings' },
  { label: 'Pricing', id: 'pricing' },
];

export function Header() {
  const [scrolled, setScrolled] = useState(false);
  const [progress, setProgress] = useState(0);
  const [activeSection, setActiveSection] = useState<string>('');

  useEffect(() => {
    const handleScroll = () => {
      const offset = window.scrollY;
      setScrolled(offset > 12);
      const height = document.documentElement.scrollHeight - window.innerHeight;
      setProgress(height > 0 ? Math.min(1, offset / height) : 0);
    };
    handleScroll();
    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, []);

  useEffect(() => {
    const sections = NAV_ITEMS.map((item) => document.getElementById(item.id)).filter(
      (element): element is HTMLElement => Boolean(element)
    );
    if (!sections.length) return;

    const observer = new IntersectionObserver(
      (entries) => {
        const visible = entries
          .filter((entry) => entry.isIntersecting)
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
        if (visible) setActiveSection(visible.target.id);
      },
      { rootMargin: '-45% 0px -50% 0px', threshold: [0, 0.2, 0.6] }
    );

    sections.forEach((section) => observer.observe(section));
    return () => observer.disconnect();
  }, []);

  const handleGitHubSignIn = () => {
    AuthService.startGitHubAuth();
  };

  const scrollToSection = (id: string) => {
    const element = document.getElementById(id);
    if (element) {
      element.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };

  return (
    <header
      className={cn(
        'fixed top-0 inset-x-0 z-50 transition-all duration-300',
        scrolled
          ? 'border-b border-[rgb(var(--od-border)/0.6)] bg-[rgb(var(--od-bg)/0.82)] backdrop-blur-xl'
          : 'border-b border-transparent'
      )}
    >
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between gap-4 px-6">
        <button
          onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })}
          className="group flex items-center gap-3"
          aria-label="Back to top"
        >
          <Logo />
        </button>

        <nav className="hidden lg:block">
          <ul className="flex items-center gap-1">
            {NAV_ITEMS.map((item) => {
              const active = activeSection === item.id;
              return (
                <li key={item.id}>
                  <button
                    onClick={() => scrollToSection(item.id)}
                    className={cn(
                      'relative rounded-md px-3.5 py-2 text-sm font-medium transition-colors',
                      active
                        ? 'text-[rgb(var(--od-fg))]'
                        : 'text-[rgb(var(--od-muted))] hover:text-[rgb(var(--od-fg))]'
                    )}
                  >
                    {item.label}
                    <span
                      className={cn(
                        'absolute inset-x-3 -bottom-0.5 h-px origin-left bg-[rgb(var(--od-accent))] transition-transform duration-300',
                        active ? 'scale-x-100' : 'scale-x-0'
                      )}
                    />
                  </button>
                </li>
              );
            })}
          </ul>
        </nav>

        <div className="flex items-center gap-2">
          <Button
            asChild
            variant="ghost"
            className="hidden gap-1.5 text-[rgb(var(--od-muted))] hover:bg-transparent hover:text-[rgb(var(--od-fg))] md:inline-flex"
          >
            <Link to="/docs">
              Docs
              <ArrowUpRight className="h-3.5 w-3.5" />
            </Link>
          </Button>
          <Button
            onClick={handleGitHubSignIn}
            className="gap-2 rounded-md bg-[rgb(var(--od-fg))] px-4 font-semibold text-[rgb(var(--od-bg))] transition-colors hover:bg-[rgb(var(--od-accent))]"
          >
            <Github className="h-4 w-4" />
            Sign in
          </Button>
        </div>
      </div>

      {/* Scroll progress */}
      <div
        className="h-px origin-left bg-[rgb(var(--od-accent))]"
        style={{ transform: `scaleX(${progress})` }}
      />
    </header>
  );
}
