// components/Logo.tsx
import React from "react";

interface LogoProps {
  showText?: boolean; // Controls whether to show the "ReVAMP" text
  className?: string; // Allows you to add custom margins/padding from outside
}

const Logo: React.FC<LogoProps> = ({ showText = true, className = "" }) => {
  return (
    <div className={`flex items-center gap-3 min-w-0 cursor-pointer select-none ${className}`}>
      {/* ReVAMP Mark */}
      <div className="relative w-8 h-8 shrink-0">
        <svg viewBox="0 0 100 100" className="w-full h-full fill-none">
          <defs>
            <linearGradient id="odLogoGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor="rgb(var(--od-accent))" />
              <stop offset="100%" stopColor="rgb(var(--od-accent-2))" />
            </linearGradient>
          </defs>
          {/* Hexagon */}
          <path
            d="M50 5 L90 25 L90 65 L50 95 L10 65 L10 25 Z"
            stroke="url(#odLogoGrad)"
            strokeWidth={5}
            strokeLinejoin="round"
          />
          {/* Inner structure */}
          <path
            d="M50 24 L50 46 M30 35 L50 46 L70 35 M50 46 L50 76"
            stroke="rgb(var(--od-fg))"
            strokeWidth={3}
            strokeLinecap="round"
            strokeLinejoin="round"
            opacity={0.85}
          />
          {/* Center node */}
          <circle cx={50} cy={50} r={8} fill="rgb(var(--od-accent))" opacity={0.9} />
          <circle cx={50} cy={50} r={8} stroke="rgb(var(--od-accent) / 0.4)" strokeWidth={2} />
        </svg>
      </div>

      {/* Brand Text */}
      {showText && (
        <div className="flex flex-col min-w-0 overflow-hidden">
          <span className="font-display text-base font-semibold tracking-tight text-white truncate leading-none">
            Re<span className="text-[rgb(var(--od-accent))]">VAMP</span>
          </span>
          <span className="text-[10px] text-[rgb(var(--od-faint))] tracking-wide uppercase truncate mt-1">
            Security Platform
          </span>
        </div>
      )}
    </div>
  );
};

export default Logo;
