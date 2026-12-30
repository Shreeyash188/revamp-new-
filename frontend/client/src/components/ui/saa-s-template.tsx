import React from "react";
import { ArrowRight, Menu, X } from "lucide-react";

/**
 * Marketing landing template (SaaS landing kit).
 *
 * Integrated into the ReVAMP app:
 *  - Icons come from `lucide-react` (project convention) instead of inline SVG.
 *  - Typography uses the `font-sans` family (loaded in `index.html`), with
 *    the `fadeIn` / `slideDown` keyframes defined in `styles/globals.css`
 *    rather than an inline `<style>` block.
 *  - Images point at stable Unsplash assets.
 */

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "default" | "secondary" | "ghost" | "gradient";
  size?: "default" | "sm" | "lg";
  children: React.ReactNode;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ variant = "default", size = "default", className = "", children, ...props }, ref) => {
    const baseStyles =
      "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-md font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 disabled:pointer-events-none disabled:opacity-50";

    const variants = {
      default: "bg-white text-black hover:bg-gray-100",
      secondary: "bg-gray-800 text-white hover:bg-gray-700",
      ghost: "hover:bg-gray-800/50 text-white",
      gradient:
        "bg-gradient-to-b from-white via-white/95 to-white/60 text-black hover:scale-105 active:scale-95",
    };

    const sizes = {
      default: "h-10 px-4 py-2 text-sm",
      sm: "h-10 px-5 text-sm",
      lg: "h-12 px-8 text-base",
    };

    return (
      <button
        ref={ref}
        className={`${baseStyles} ${variants[variant]} ${sizes[size]} ${className}`}
        {...props}
      >
        {children}
      </button>
    );
  }
);

Button.displayName = "Button";

const NAV_LINKS = [
  { label: "Getting started", href: "#getting-started" },
  { label: "Components", href: "#components" },
  { label: "Documentation", href: "#documentation" },
];

/* ------------------------------------------------------------------ *
 * Navigation
 * ------------------------------------------------------------------ */

const Navigation = React.memo(() => {
  const [mobileMenuOpen, setMobileMenuOpen] = React.useState(false);

  return (
    <header className="fixed top-0 z-50 w-full border-b border-gray-800/50 bg-black/80 backdrop-blur-md">
      <nav className="mx-auto max-w-7xl px-6 py-4">
        <div className="flex items-center justify-between">
          <div className="font-sans text-xl font-semibold text-white">ReVAMP</div>

          <div className="absolute left-1/2 top-1/2 hidden -translate-x-1/2 -translate-y-1/2 items-center justify-center gap-8 md:flex">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="font-sans text-sm text-white/60 transition-colors hover:text-white"
              >
                {link.label}
              </a>
            ))}
          </div>

          <div className="hidden items-center gap-4 md:flex">
            <Button type="button" variant="ghost" size="sm">
              Sign in
            </Button>
            <Button type="button" variant="default" size="sm">
              Sign Up
            </Button>
          </div>

          <button
            type="button"
            className="text-white md:hidden"
            onClick={() => setMobileMenuOpen(!mobileMenuOpen)}
            aria-label="Toggle menu"
            aria-expanded={mobileMenuOpen}
          >
            {mobileMenuOpen ? <X size={24} /> : <Menu size={24} />}
          </button>
        </div>
      </nav>

      {mobileMenuOpen && (
        <div className="animate-[slideDown_0.3s_ease-out] border-t border-gray-800/50 bg-black/95 backdrop-blur-md md:hidden">
          <div className="flex flex-col gap-4 px-6 py-4">
            {NAV_LINKS.map((link) => (
              <a
                key={link.href}
                href={link.href}
                className="font-sans py-2 text-sm text-white/60 transition-colors hover:text-white"
                onClick={() => setMobileMenuOpen(false)}
              >
                {link.label}
              </a>
            ))}
            <div className="flex flex-col gap-2 border-t border-gray-800/50 pt-4">
              <Button type="button" variant="ghost" size="sm">
                Sign in
              </Button>
              <Button type="button" variant="default" size="sm">
                Sign Up
              </Button>
            </div>
          </div>
        </div>
      )}
    </header>
  );
});

Navigation.displayName = "Navigation";

/* ------------------------------------------------------------------ *
 * Hero
 * ------------------------------------------------------------------ */

const HERO_GLOW =
  "https://images.unsplash.com/photo-1526374965328-7f61d4dc18c5?auto=format&fit=crop&w=1600&q=80";

const HERO_PREVIEW =
  "https://images.unsplash.com/photo-1555066931-4365d14bab8c?auto=format&fit=crop&w=1600&q=80";

const Hero = React.memo(() => {
  return (
    <section
      className="relative flex min-h-screen flex-col items-center justify-start px-6 py-20 md:py-24"
      style={{ animation: "fadeIn 0.6s ease-out" }}
    >
      <aside className="mb-8 inline-flex max-w-full flex-wrap items-center justify-center gap-2 rounded-full border border-gray-700 bg-gray-800/50 px-4 py-2 backdrop-blur-sm">
        <span className="whitespace-nowrap text-center text-xs text-gray-400">
          New version of template is out!
        </span>
        <a
          href="#new-version"
          className="flex items-center gap-1 whitespace-nowrap text-xs text-gray-400 transition-all hover:text-white active:scale-95"
          aria-label="Read more about the new version"
        >
          Read more
          <ArrowRight size={12} />
        </a>
      </aside>

      <h1 className="mb-6 max-w-3xl bg-gradient-to-b from-white via-white to-white/60 bg-clip-text px-6 text-center font-sans text-4xl font-medium leading-tight tracking-tight text-transparent md:text-5xl lg:text-6xl">
        Give your big idea <br /> the website it deserves
      </h1>

      <p className="mb-10 max-w-2xl px-6 text-center text-sm text-gray-400 md:text-base">
        Landing page kit template with React, Shadcn/ui and Tailwind <br />
        that you can copy/paste into your project.
      </p>

      <div className="relative z-10 mb-16 flex items-center gap-4">
        <Button
          type="button"
          variant="gradient"
          size="lg"
          className="flex items-center justify-center rounded-lg"
          aria-label="Get started with the template"
        >
          Get started
        </Button>
      </div>

      <div className="relative w-full max-w-5xl pb-20">
        <div
          className="pointer-events-none absolute left-1/2 z-0 w-[90%] -translate-x-1/2 opacity-40 mix-blend-screen"
          style={{ top: "-23%" }}
          aria-hidden="true"
        >
          <img src={HERO_GLOW} alt="" className="h-auto w-full" loading="eager" />
        </div>

        <div className="relative z-10">
          <img
            src={HERO_PREVIEW}
            alt="Dashboard preview showing analytics and metrics interface"
            className="h-auto w-full rounded-lg shadow-2xl ring-1 ring-white/10"
            loading="eager"
          />
        </div>
      </div>
    </section>
  );
});

Hero.displayName = "Hero";

/* ------------------------------------------------------------------ *
 * Root
 * ------------------------------------------------------------------ */

export default function Component() {
  return (
    <main className="min-h-screen bg-black text-white">
      <Navigation />
      <Hero />
    </main>
  );
}

export { Button, Navigation, Hero };
