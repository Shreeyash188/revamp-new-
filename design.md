# ReVAMP — Design System

> **ReVAMP** = Repository Vulnerability Assessment & Monitoring Platform.
> This document is the single source of truth for the product's visual language,
> design tokens, components, and motion — for **both light and dark backgrounds**.

---

## 1. Scope & Purpose

ReVAMP is a security tooling product. The interface must feel **precise, calm,
and trustworthy** — closer to a professional IDE / observability console than a
consumer marketing site.

This document defines:

- The **theme architecture** (CSS variables + Tailwind), and how light/dark are switched.
- The **color system** for both themes, including the security severity palette.
- **Typography, spacing, shape, elevation, and motion** rules.
- **Component-level** specifications.
- **Accessibility** requirements (contrast, focus, reduced motion).
- An **implementation checklist** to enable light mode.

**Status today:** the app ships **dark-only**. `ThemeProvider` forces `dark`, and
`index.css` defines one `:root` block of dark values. Section 11 shows exactly how
to make the documented **light theme** real with no component rewrites.

---

## 2. Design Principles

1. **Security signals first.** Severity/status colors are reserved and never reused
   as decoration. Critical is red. Success is green. Nothing else is.
2. **Calm surfaces, loud alerts.** Chrome is low-contrast and neutral; findings,
   alerts, and scan states carry all the saturation.
3. **Token-driven, theme-agnostic components.** Components reference semantic
   tokens (`bg-background`, `text-muted-foreground`), never literal colors
   (`bg-black`, `text-zinc-400`).
4. **Monospace for machines, sans for humans.** Code, SHAs, file paths, rule IDs,
   and timings use mono. Everything else uses Inter.
5. **Motion is feedback, not decoration.** Short (150–600ms), purposeful, and
   fully disabled under `prefers-reduced-motion`.
6. **One radius, one grid.** Consistent 4px spacing scale and a single base radius.

---

## 3. Theme Architecture

### 3.1 Two token families

| Family | Format | Prefix | Used by |
| --- | --- | --- | --- |
| **Core UI (shadcn)** | HSL triplet `H S% L%` → `hsl(var(--token) / <alpha-value>)` | `--background`, `--card`, … | App shell, dashboard, tables, UI primitives (`components/ui/*`) |
| **Landing ("O.D.")** | RGB triplet `R G B` → `rgb(var(--token) / <alpha-value>)` | `--od-*` | Marketing/landing components (Hero, Features, LandingPage, DocumentationPreview) |
| **Severity** | RGB triplet | `--sev-*` | Vulnerability badges, charts |
| **Status** | HSL / RGB | `--success/-warning/-info`, `status.*` | Scan status, toasts |

Both families are declared in `frontend/client/src/index.css` and mapped in
`frontend/tailwind.config.ts`.

### 3.2 Switching strategy

Tailwind is configured with `darkMode: ["class"]`. Author all new UI so that:

- **`:root` holds the LIGHT theme.**
- **`.dark` (on `<html>`) overrides with DARK values.**
- `html { color-scheme: … }` follows the active theme.

> In the current code `:root` holds the *dark* values and there is no light
> block. Section 11 provides the exact migration to the convention above.

The `.od` landing tokens live only in `:root` today; they need a `.dark`
override too (see §5.3) so the landing page responds to the toggle.

### 3.3 Rules

- **Never** hardcode a hex/rgb/hsl in a component. Add/consume a token.
- **Never** branch a component on `theme === 'dark'` for color; let tokens do it.
- Status/severity/numeric meaning must survive grayscale (see §10).

---

## 4. Color System — Semantic Tokens

All core tokens ship as `hsl(H S% L%)`. Values below are the **canonical set**.
Dark values match the current implementation; light values are the defined target.

### 4.1 Backgrounds & text

| Token | Purpose | **Dark (current)** | **Light (target)** |
| --- | --- | --- | --- |
| `--background` | App canvas | `218 23% 6%` | `210 20% 98%` |
| `--foreground` | Primary text | `0 0% 96%` | `222 25% 12%` |
| `--muted` | Quiet fill | `218 20% 12%` | `214 18% 95%` |
| `--muted-foreground` | Secondary text | `0 0% 68%` | `215 15% 42%` |
| `--border` | Hairlines / dividers | `218 20% 14%` | `214 20% 88%` |
| `--input` | Input borders | `218 18% 16%` | `214 20% 86%` |
| `--ring` | Focus ring | `210 85% 75%` | `210 80% 45%` |

### 4.2 Surfaces (card / popover / sidebar)

| Token | Purpose | **Dark** | **Light** |
| --- | --- | --- | --- |
| `--card` | Elevated panel | `218 20% 9%` | `0 0% 100%` |
| `--card-foreground` | Text on card | `0 0% 94%` | `222 25% 14%` |
| `--card-border` | Card hairline | `218 18% 16%` | `214 20% 90%` |
| `--popover` | Menus, tooltips, dialogs | `218 20% 9%` | `0 0% 100%` |
| `--popover-foreground` | Text on popover | `0 0% 94%` | `222 25% 14%` |
| `--popover-border` | Popover hairline | `218 18% 16%` | `214 20% 90%` |
| `--sidebar` | Nav rail | `218 22% 8%` | `210 20% 97%` |
| `--sidebar-foreground` | Nav text | `0 0% 94%` | `222 25% 14%` |
| `--sidebar-border` | Nav hairline | `218 20% 13%` | `214 20% 88%` |

### 4.3 Brand & interactive

| Token | Purpose | **Dark** | **Light** |
| --- | --- | --- | --- |
| `--primary` | Primary action, links, active nav | `210 85% 75%` | `210 80% 45%` |
| `--primary-foreground` | Text on primary | `218 23% 6%` | `0 0% 100%` |
| `--secondary` | Secondary button/fill | `218 18% 18%` | `214 20% 94%` |
| `--secondary-foreground` | Text on secondary | `0 0% 88%` | `222 25% 20%` |
| `--accent` | Hover/highlight, cyan accent | `200 90% 78%` | `200 85% 45%` |
| `--accent-foreground` | Text on accent | `218 23% 6%` | `0 0% 100%` |
| `--destructive` | Delete / errors | `0 85% 62%` | `0 72% 50%` |
| `--destructive-foreground` | Text on destructive | `0 0% 100%` | `0 0% 100%` |

### 4.4 Sidebar accents

| Token | **Dark** | **Light** |
| --- | --- | --- |
| `--sidebar-primary` | `210 85% 75%` | `210 80% 45%` |
| `--sidebar-primary-foreground` | `218 23% 6%` | `0 0% 100%` |
| `--sidebar-accent` | `218 25% 15%` | `210 20% 92%` |
| `--sidebar-accent-foreground` | `210 85% 75%` | `210 80% 35%` |
| `--sidebar-ring` | `210 85% 75%` | `210 80% 45%` |

### 4.5 Status colors

| Token | Meaning | **Dark** | **Light** |
| --- | --- | --- | --- |
| `--success` | Scan passed, healthy | `142 70% 55%` | `142 66% 38%` |
| `--warning` | Needs attention | `35 95% 62%` | `32 90% 45%` |
| `--info` | Neutral information | `200 90% 78%` | `200 85% 45%` |
| `--destructive` | Failure / error | `0 85% 62%` | `0 72% 50%` |

### 4.6 Charts

| Token | **Dark** | **Light** |
| --- | --- | --- |
| `--chart-1` | `210 85% 75%` | `210 80% 45%` |
| `--chart-2` | `142 70% 55%` | `142 66% 38%` |
| `--chart-3` | `35 95% 62%` | `32 90% 45%` |
| `--chart-4` | `280 70% 75%` | `280 65% 45%` |
| `--chart-5` | `320 65% 70%` | `320 60% 45%` |

---

## 5. Security Palette

These are **semantic, reserved**. Do not use them for non-security UI.

### 5.1 Severity (`--sev-*`, RGB)

| Token | Level | **Dark (current)** | **Light (target)** | Hex (light) |
| --- | --- | --- | --- | --- |
| `--sev-critical` | Critical | `244 63 94` | `225 29 72` | `#e11d48` |
| `--sev-high` | High | `251 146 60` | `234 88 12` | `#ea580c` |
| `--sev-medium` | Medium | `234 179 8` | `202 138 4` | `#ca8a04` |
| `--sev-low` | Low | `96 165 250` | `37 99 235` | `#2563eb` |
| `--sev-info` | Info | `161 161 170` | `113 113 122` | `#71717a` |

> **Backend contract:** the API returns severity as an **uppercase** string
> (`CRITICAL | HIGH | MEDIUM | LOW | INFO`, plus `WARNING`). The `severity_summary`
> object uses **lowercase** keys. Always render the *level*, never the raw enum,
> and map to `sev-*`.

### 5.2 Severity utility classes (HSL `--critical/-medium/-low`)

- `.glow-critical`, `.glow-medium`, `.glow-low` — halo for high-emphasis rows.
- Badge recipe: `bg-{sev}/10 border border-{sev}/30 text-{sev}`.

### 5.3 Landing ("O.D.") tokens (`--od-*`, RGB)

| Token | Purpose | **Dark (current)** | **Light (target)** |
| --- | --- | --- | --- |
| `--od-bg` | Page background | `8 10 14` | `247 249 252` |
| `--od-bg-elevated` | Raised section | `12 15 21` | `255 255 255` |
| `--od-surface` | Card | `16 20 27` | `255 255 255` |
| `--od-surface-2` | Nested panel | `23 28 37` | `241 245 249` |
| `--od-border` | Hairline | `38 44 56` | `226 232 240` |
| `--od-border-strong` | Emphasis border | `62 70 86` | `203 213 225` |
| `--od-fg` | Primary text | `232 238 246` | `15 23 42` |
| `--od-muted` | Secondary text | `140 149 165` | `71 85 105` |
| `--od-faint` | Tertiary text | `90 98 112` | `100 116 139` |
| `--od-accent` | Sky accent / CTA | `56 189 248` | `2 132 199` |
| `--od-accent-2` | Indigo accent | `129 140 248` | `79 70 229` |
| `--od-mint` | Success / live dot | `52 211 153` | `5 150 105` |

> **Migration note:** `--od-*` currently only exists in `:root`. When light mode
> is enabled, keep the *dark* values here and move them under `.dark` (§11).

---

## 6. Typography

### 6.1 Families

| Role | Family | Token | Use |
| --- | --- | --- | --- |
| Sans (body/UI) | **Inter** | `--font-sans` | Everything default |
| Display | **Space Grotesk** | `--font-display` | Marketing headlines, hero, section titles |
| Mono | **JetBrains Mono** | `--font-mono` | Code, SHAs, file paths, rule IDs, badges, timings |
| Serif | Inter (alias) | `--font-serif` | Reserved |

Self-hosted as variable fonts via Fontsource (`@fontsource-variable/{inter,space-grotesk,jetbrains-mono}`), imported at the top of `client/src/index.css` — no third-party font requests at runtime. Tailwind maps them as
`font-sans`, `font-display`, `font-mono`, `font-serif`.

### 6.2 Scale

| Style | Class | Weight | Tracking | Use |
| --- | --- | --- | --- | --- |
| Display XL | `text-5xl` | 700 | `tracking-tight` | Hero |
| H1 | `text-3xl` | 600 | `tracking-tight` | Page title |
| H2 | `text-2xl` | 600 | `tracking-tight` | Section |
| H3 | `text-lg` | 600 | normal | Card title |
| Body | `text-sm` (14px) | 400 | normal | Default UI |
| Small | `text-xs` (12px) | 500 | normal | Meta, captions |
| Micro/label | `text-[10px]` | 600 | `tracking-wider uppercase` | Sidebar group labels, badges |
| Code | `font-mono text-xs` | 400–500 | normal | SHAs, paths |

**Rules**

- Body copy is **14px** in-product. Marketing may use `text-base`/`text-lg`.
- Never go below `12px` except the `10px` uppercase micro-label pattern.
- Numbers in tables/charts use `font-mono` + `tabular-nums` for alignment.
- Headline emphasis uses a gradient: `bg-gradient-to-r from-od-accent to-od-accent-2 bg-clip-text text-transparent`.

---

## 7. Layout, Spacing & Shape

### 7.1 Spacing

4px base scale (`--spacing: 0.25rem`): `1=4`, `2=8`, `3=12`, `4=16`, `6=24`,
`8=32`, `12=48`, `16=64`.

- Page padding: `p-6` mobile → `p-8` desktop (`lg:`).
- Card padding: `p-4` / `p-6`.
- Stack gaps: `gap-2` (tight), `gap-4` (default), `gap-6` (sections).
- Landing sections: `px-8 py-16 md:px-16`.

### 7.2 Radius

| Token | Value | Use |
| --- | --- | --- |
| `--radius` | `0.8rem` (12.8px) | Panels explicitly using `rounded-[var(--radius)]` |
| `rounded-lg` | `9px` | Cards, dialogs |
| `rounded-md` | `6px` | Buttons, inputs, badges |
| `rounded-sm` | `3px` | Chips |
| `rounded-full` | `9999px` | Pills, avatars, status dots |

### 7.3 Borders

- Hairlines are `1px hsl(var(--border))` — low-contrast on purpose.
- Emphasis borders use `/0.8` alpha of the `od-border` / card border token.
- Grid backdrop: `.od-grid` / `.bg-grid-pattern` at `0.35` / `0.04` alpha.

---

## 8. Elevation & Shadows

| Level | Token / utility | Use |
| --- | --- | --- |
| Base | none | Page background |
| Raised | `--shadow-primary` `0 8px 32px hsl(primary/0.12)` | Primary cards |
| Overlay | `0 20px 40px -20px rgba(0,0,0,.8)` | Modals, hero windows (`.surface-primary`) |
| Hover lift | `.hover-elevate` `translateY(-2px) scale(1.01)` | Interactive cards |
| Focus glow | `--shadow-glow` `0 0 20px hsl(primary/0.15)` | `:focus-visible` |
| Severity halo | `.glow-critical/-medium/-low` | High-emphasis findings |

**Theme note:** shadows tuned for dark backgrounds (`rgba(0,0,0,.8)`) are too
heavy on light. In light mode reduce opacity (~`0.12`) and prefer borders over
shadow for separation.

> Current `--shadow-sm … --shadow-2xl` are effectively **empty** (alpha `0.00`).
> Treat them as placeholders; use `--shadow-primary/-accent/-glow` or the
> `surface-*` classes.

---

## 9. Motion

### 9.1 Tokens

| Utility | Keyframe | Duration / easing | Use |
| --- | --- | --- | --- |
| `.slide-in` | `slideIn` | 0.5s `cubic-bezier(.25,.46,.45,.94)` | Panels entering |
| `.fade-in-scale` | `fadeInScale` | 0.6s | Cards/modals |
| `.bounce-in` | `bounceIn` | 0.6s | CTAs |
| `.stagger-animation` | `slideInStagger` | 0.5s | List items |
| `.float` / `.animate-float` | `float` | 3–6s infinite | Hero accents |
| `.pulse-glow` | `pulseGlow` | 2s infinite | Live/scanning |
| `.od-scan-line` | `odScan` | 2.6s infinite | Security scan motif |
| `.od-flow-dot` | `odFlow` | 3.2s linear infinite | Pipeline flow |
| `.od-pulse-dot` | `odPing` | 2s infinite | Realtime status dot |
| `animate-accordion-down/up` | — | 0.2s ease-out | Collapsibles |

### 9.2 Rules

- Interactive transitions: **150ms** (focus/color), **200ms** (hover transform).
- Infinite animation is reserved for **live status** (scanning, realtime).
- **Always** honor `prefers-reduced-motion` (already wired globally — keep it).
- No parallax/auto-scroll that fights keyboard users.

---

## 10. Accessibility

- **Contrast:** body text ≥ **4.5:1**, large text/UI ≥ **3:1**, both themes.
  Light `--muted-foreground` (`215 15% 42%`) is chosen to pass on `#fff`.
- **Never encode meaning by color alone.** Pair severity with the label/icon
  (e.g. `● CRITICAL`), and scan status with text (`Scanning…`, `Failed`).
- **Focus:** a visible 2px `ring` + glow is required on all interactive
  elements (`:focus-visible` rule in `index.css`). Do not remove it.
- **Targets:** minimum 32×32px hit area; 40px for primary actions.
- **Motion:** respect `prefers-reduced-motion` (global override exists).
- **Alerts:** use `role="alert"`/`aria-live` for scan state changes and toasts.

---

## 11. Enabling Light Mode (implementation guide)

The documented light theme becomes real with these steps — no component rewrites:

**1. Flip `:root` to light, move dark under `.dark`** (`client/src/index.css`):
Replace the single `:root { … }` dark block with:
```css
:root            { /* LIGHT values from §4–§6 */ }
.dark            { /* DARK values (current :root contents) */ }
```
Do the same for the `--od-*` and `--sev-*` blocks (§5.3).

**2. Drive `color-scheme` from the active theme:**
```css
html        { color-scheme: light; }
html.dark   { color-scheme: dark; }
```

**3. Make `ThemeProvider` support both themes** (`components/ThemeProvider.tsx`):
```ts
type Theme = 'light' | 'dark';
const [theme, setTheme] = useState<Theme>(() =>
  (localStorage.getItem('theme') as Theme) ?? 'dark');
useEffect(() => {
  document.documentElement.classList.toggle('dark', theme === 'dark');
  document.documentElement.style.colorScheme = theme;
  localStorage.setItem('theme', theme);
}, [theme]);
```

**4. Replace literal colors in components with tokens.** These currently fight
the theme system and must be migrated:
- `styles/globals.css`: `body { @apply bg-black text-zinc-100 }` → `bg-background text-foreground`.
- `surface-primary/-secondary/-hover`, dashboard `bg-black`, sidebar `bg-zinc-950`,
  and the many `text-zinc-*`/`border-zinc-*` classes → semantic tokens
  (`bg-background`, `bg-card`, `text-muted-foreground`, `border-border`, …).
- Status pills `bg-emerald-500/10 text-emerald-400` → `bg-success/10 text-success`, etc.
  (use the `/10`, `/20` alpha recipe so it works in both themes).

**5. Audit severity + charts** against §5 and §4.6 in the light theme.

**6. QA both themes:** contrast (§10), focus rings, charts, empty/loading/error
states, and the landing page.

---

## 12. Component Guidelines

### Buttons
- **Primary:** `bg-primary text-primary-foreground` → hover `bg-primary/90`. One per view.
- **Secondary:** `bg-secondary text-secondary-foreground`.
- **Ghost:** transparent, hover `bg-elevate-1`.
- **Destructive:** `bg-destructive text-destructive-foreground`.
- Height: `h-9` default, `h-12` hero/CTA. Radius `rounded-md`. Use `hover-elevate`
  where a lift is wanted.
- Auto border via `--{variant}-border` (computed from `--opaque-button-border-intensity: 12`).

### Cards / Panels
- `bg-card border border-card-border rounded-lg`, padding `p-4`/`p-6`.
- Landing uses `.surface-primary` / `.surface-secondary` with `surface-hover`.
- Interactive cards get `.hover-elevate`.

### Inputs
- `bg-transparent border-input rounded-md h-9 px-3 text-sm`.
- Placeholder `text-muted-foreground`. Focus = ring + glow (§10).

### Badges / Pills
- Shape `rounded-full`, micro-label type (`text-[10px] uppercase tracking-wider`).
- Severity: `bg-{sev}/10 border-{sev}/30 text-{sev}`.

### Tables
- Header: `text-[10px] uppercase tracking-wider text-muted-foreground`.
- Rows: `border-b border-border`, hover `bg-elevate-1`.
- Numeric cells: `font-mono tabular-nums text-right`.

### Sidebar / Nav
- Rail `bg-sidebar text-sidebar-foreground border-r border-sidebar-border`.
- Item: `rounded-md px-2 text-sm text-muted-foreground`, hover `bg-sidebar-accent`,
  active `text-sidebar-primary-foreground` on `bg-sidebar-primary/10`.
- Group labels use the `10px` uppercase pattern.

### Charts
- Use `--chart-1..5`; grid/axis `--border`; labels `--muted-foreground`.
- Donut/radial for severity breakdown; line/area for trends.

### Toasts / Alerts
- Neutral: card surface. Success/warn/error: `{token}/10` background + `{token}` text
  + `{token}/30` border. Icon + text always accompany color.

---

## 13. Iconography

- Library: **lucide-react**.
- Sizes: `14` inline/badges, `16` buttons/nav, `20` section headers, `24`+ hero.
- Stroke width default (2); `1.5` for large/display icons.
- Icons inherit `currentColor`. Pair with text for status (never color-only).
- Security motifs available: `Shield`, `ShieldCheck`, `ScanLine`, `Bug`, `Lock`.

---

## 14. Do / Don't

| ✅ Do | ❌ Don't |
| --- | --- |
| Use semantic tokens (`bg-card`, `text-muted-foreground`) | Hardcode `bg-black`, `text-zinc-400`, `#0f172a` |
| Reserve severity/status colors for security meaning | Reuse red/green for decoration |
| Add new values as tokens in `index.css` | Inline one-off colors in components |
| Keep motion ≤ 600ms and disable under reduced-motion | Animate for decoration or block input |
| Pair status color with text/icon | Signal severity by color alone |
| Verify contrast in **both** themes | Tune only for the dark theme |
| Use `font-mono` for SHAs/paths/IDs | Use sans for code or mono for prose |

---

## 15. Token Quick Reference (Light)

Copy-paste block that, combined with §11, produces the light theme
(dark stays in `.dark`):

```css
:root {
  /* surfaces & text */
  --background: 210 20% 98%;
  --foreground: 222 25% 12%;
  --muted: 214 18% 95%;
  --muted-foreground: 215 15% 42%;
  --border: 214 20% 88%;
  --input: 214 20% 86%;
  --ring: 210 80% 45%;

  --card: 0 0% 100%;
  --card-foreground: 222 25% 14%;
  --card-border: 214 20% 90%;
  --popover: 0 0% 100%;
  --popover-foreground: 222 25% 14%;
  --popover-border: 214 20% 90%;

  --sidebar: 210 20% 97%;
  --sidebar-foreground: 222 25% 14%;
  --sidebar-border: 214 20% 88%;
  --sidebar-primary: 210 80% 45%;
  --sidebar-primary-foreground: 0 0% 100%;
  --sidebar-accent: 210 20% 92%;
  --sidebar-accent-foreground: 210 80% 35%;
  --sidebar-ring: 210 80% 45%;

  /* brand & interaction */
  --primary: 210 80% 45%;
  --primary-foreground: 0 0% 100%;
  --secondary: 214 20% 94%;
  --secondary-foreground: 222 25% 20%;
  --accent: 200 85% 45%;
  --accent-foreground: 0 0% 100%;
  --destructive: 0 72% 50%;
  --destructive-foreground: 0 0% 100%;

  /* status */
  --success: 142 66% 38%;
  --warning: 32 90% 45%;
  --info: 200 85% 45%;

  /* severity (HSL used by glow utilities) */
  --critical: 0 72% 50%;
  --critical-foreground: 0 0% 100%;
  --medium: 30 95% 45%;
  --medium-foreground: 0 0% 100%;
  --low: 142 66% 38%;
  --low-foreground: 0 0% 100%;

  /* charts */
  --chart-1: 210 80% 45%;
  --chart-2: 142 66% 38%;
  --chart-3: 32 90% 45%;
  --chart-4: 280 65% 45%;
  --chart-5: 320 60% 45%;

  /* landing (O.D.) RGB */
  --od-bg: 247 249 252;
  --od-bg-elevated: 255 255 255;
  --od-surface: 255 255 255;
  --od-surface-2: 241 245 249;
  --od-border: 226 232 240;
  --od-border-strong: 203 213 225;
  --od-fg: 15 23 42;
  --od-muted: 71 85 105;
  --od-faint: 100 116 139;
  --od-accent: 2 132 199;
  --od-accent-2: 79 70 229;
  --od-mint: 5 150 105;

  /* severity RGB */
  --sev-critical: 225 29 72;
  --sev-high: 234 88 12;
  --sev-medium: 202 138 4;
  --sev-low: 37 99 235;
  --sev-info: 113 113 122;

  --radius: 0.8rem;
}
```

---

### Appendix — Source of truth

| Concern | File |
| --- | --- |
| Tokens, utilities, keyframes | `frontend/client/src/index.css` |
| Extra base/utilities | `frontend/client/src/styles/globals.css` |
| Tailwind mapping | `frontend/tailwind.config.ts` |
| Theme switching | `frontend/client/src/components/ThemeProvider.tsx` |
| shadcn config | `frontend/components.json` |
| Fonts | `frontend/client/src/index.css` (self-hosted via Fontsource) |

_Last updated: 2026-10-15._
