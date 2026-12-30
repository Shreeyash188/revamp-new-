import NumberFlow from "@number-flow/react";
import { useEffect, useRef, useState } from "react";
import { cn } from "../../lib/utils";

interface AnimatedNumberProps {
  /** Target numeric value. */
  value: number;
  /** Static text rendered before the digits (e.g. "< "). */
  prefix?: string;
  /** Static text rendered after the digits (e.g. "%", "m"). */
  suffix?: string;
  /**
   * When true (default) the count-up starts only once the element enters
   * the viewport, mirroring the Reveal system used across the landing page.
   */
  inView?: boolean;
  /** Intl.NumberFormat options (grouping, decimals, …). */
  format?: Intl.NumberFormatOptions;
  className?: string;
}

/**
 * Animated tabular numeral (NumberFlow).
 *
 * DESIGN.md §6.2 — numbers in data UIs use `font-mono` + `tabular-nums`;
 * pair this component with those classes at the call site. Motion respects
 * `prefers-reduced-motion` natively and via the in-view gate below.
 */
export function AnimatedNumber({
  value,
  prefix,
  suffix,
  inView = true,
  format,
  className,
}: AnimatedNumberProps) {
  const ref = useRef<HTMLSpanElement>(null);
  const [active, setActive] = useState(!inView);

  useEffect(() => {
    if (!inView || active) return;
    const node = ref.current;
    if (!node) return;

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setActive(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActive(true);
            observer.disconnect();
          }
        }
      },
      { threshold: 0.3, rootMargin: "0px 0px -40px 0px" }
    );
    observer.observe(node);
    return () => observer.disconnect();
  }, [inView, active]);

  return (
    <span ref={ref} className={cn("tabular-nums", className)}>
      <NumberFlow
        value={active ? value : 0}
        prefix={prefix}
        suffix={suffix}
        format={format}
        willChange
      />
    </span>
  );
}
