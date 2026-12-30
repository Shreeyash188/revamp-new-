import { Toaster as Sonner, type ToasterProps } from "sonner"

/**
 * App-wide toast surface (sonner).
 *
 * Styled from DESIGN.md semantic tokens (§4, §12): card surface, card
 * hairline, 9px radius. Status toasts (success / warning / error) keep the
 * `{token}/10 background + {token} text + {token}/30 border` recipe via the
 * `toastOptions.classNames` theme below.
 */
export function Toaster(props: ToasterProps) {
  return (
    <Sonner
      position="bottom-right"
      className="toaster group"
      style={
        {
          "--normal-bg": "hsl(var(--card))",
          "--normal-text": "hsl(var(--card-foreground))",
          "--normal-border": "hsl(var(--card-border))",
          "--border-radius": "9px",
        } as React.CSSProperties
      }
      toastOptions={{
        className: "font-sans text-sm",
        classNames: {
          success:
            "!bg-success/10 !text-success !border-success/30",
          error:
            "!bg-destructive/10 !text-destructive !border-destructive/30",
          warning:
            "!bg-warning/10 !text-warning !border-warning/30",
        },
      }}
      {...props}
    />
  )
}
