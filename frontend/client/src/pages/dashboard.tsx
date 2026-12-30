import { useCallback, useEffect, useMemo, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Boxes,
  ChevronRight,
  Download,
  FileCode2,
  GitBranch,
  RefreshCw,
  Search,
  Sparkles,
} from "lucide-react";
import { severityTone } from "../lib/severity";

const API_BASE = "http://localhost:8000/api/scanning";
const AUTO_REFRESH_MS = 30_000;

type Range = 7 | 30 | 90;

interface TrendPoint {
  name: string;
  critical: number;
  high: number;
  medium: number;
}

interface DashboardData {
  stats: {
    totalRepos?: number;
    totalScans?: number;
    criticalVulns?: number;
    highVulns?: number;
    mediumVulns?: number;
    lowVulns?: number;
    filesScanned?: number;
    recentAlerts?: number;
  };
  trends: TrendPoint[];
  previous: TrendPoint[];
  recentActivity: { id: string; repo: string; status: string; time: string; issues: number }[];
  vulnerableFiles: { file: string; type: string; severity: string }[];
  repos: { name: string; owner: string; risk: number; issues: number; severities: Record<string, number>; scanned: string }[];
}

const EMPTY_DATA: DashboardData = {
  stats: {},
  trends: [],
  previous: [],
  recentActivity: [],
  vulnerableFiles: [],
  repos: [],
};

const SEVERITY_KEYS = ["CRITICAL", "HIGH", "MEDIUM", "LOW"] as const;

const riskOf = (severities: Record<string, number>) =>
  (severities.CRITICAL ?? 0) * 10 +
  (severities.HIGH ?? 0) * 5 +
  (severities.MEDIUM ?? 0) * 2 +
  (severities.LOW ?? 0) * 0.5;

const sum = (points: TrendPoint[], key: keyof Omit<TrendPoint, "name">) =>
  points.reduce((total, point) => total + (point[key] ?? 0), 0);

/* ------------------------------------------------------------------ *
 * Theme-aware chart palette (SVG attributes cannot use CSS variables)
 * ------------------------------------------------------------------ */

function useChartPalette() {
  const [palette, setPalette] = useState({
    critical: "#f43f5e",
    high: "#fb923c",
    medium: "#eab308",
    low: "#60a5fa",
    grid: "hsl(218 20% 18%)",
    axis: "hsl(0 0% 55%)",
  });

  useEffect(() => {
    const root = document.documentElement;
    const readRgb = (name: string, fallback: string) => {
      const value = getComputedStyle(root).getPropertyValue(name).trim();
      return value ? `rgb(${value})` : fallback;
    };
    const readHsl = (name: string, fallback: string) => {
      const value = getComputedStyle(root).getPropertyValue(name).trim();
      return value ? `hsl(${value})` : fallback;
    };
    setPalette({
      critical: readRgb("--sev-critical", "#f43f5e"),
      high: readRgb("--sev-high", "#fb923c"),
      medium: readRgb("--sev-medium", "#eab308"),
      low: readRgb("--sev-low", "#60a5fa"),
      grid: readHsl("--border", "hsl(218 20% 18%)"),
      axis: readHsl("--muted-foreground", "hsl(0 0% 55%)"),
    });
  }, []);

  return palette;
}

/* ------------------------------------------------------------------ *
 * Motion helpers
 * ------------------------------------------------------------------ */

function useCountUp(value: number, duration = 700) {
  const [display, setDisplay] = useState(0);

  useEffect(() => {
    if (typeof window === "undefined") return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setDisplay(value);
      return;
    }

    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplay(Math.round(value * eased));
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);

    /* Safety net: if the tab is throttled and rAF never fires, still land on
       the real value instead of showing a zero. */
    const fallback = window.setTimeout(() => {
      cancelAnimationFrame(frame);
      setDisplay(value);
    }, duration + 250);

    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(fallback);
    };
  }, [value, duration]);

  return display;
}

/* ------------------------------------------------------------------ *
 * Primitives
 * ------------------------------------------------------------------ */

function Sparkline({
  values,
  color,
  width = 108,
  height = 32,
}: {
  values: number[];
  color: string;
  width?: number;
  height?: number;
}) {
  if (values.length < 2) return <div style={{ width, height }} aria-hidden />;

  const max = Math.max(...values, 1);
  const step = width / (values.length - 1);
  const points = values.map((value, index) => [
    index * step,
    height - (value / max) * (height - 6) - 3,
  ]);
  const line = points
    .map(([x, y], index) => `${index === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`)
    .join(" ");
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden className="overflow-visible">
      <path d={line} fill="none" stroke={color} strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
      <circle
        cx={points[points.length - 1][0]}
        cy={points[points.length - 1][1]}
        r={2}
        fill={color}
      />
    </svg>
  );
}

function TelemetryDelta({ label, change, invert = false }: { label: string; change?: number; invert?: boolean }) {
  const hasChange = typeof change === "number";
  const up = (change ?? 0) > 0;
  const good = invert ? !up : up;
  const tone = !hasChange || change === 0 ? "border-white/10 bg-white/[0.04] text-white/40" : good ? "border-emerald-300/20 bg-emerald-300/[0.08] text-emerald-200/80" : "border-rose-300/20 bg-rose-300/[0.08] text-rose-200/80";

  return (
    <span className={`inline-flex shrink-0 items-center gap-1 rounded border px-1.5 py-0.5 font-mono text-[10px] ${tone}`}>
      {hasChange && change !== 0 ? (up ? <ArrowUpRight className="h-3 w-3" /> : <ArrowDownRight className="h-3 w-3" />) : null}
      {hasChange && change !== 0 ? `${up ? "+" : "−"}${Math.abs(change)} ` : ""}{label}
    </span>
  );
}

function Panel({
  title,
  subtitle,
  action,
  children,
  className = "",
  bodyClassName = "",
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  bodyClassName?: string;
}) {
  const reduceMotion = useReducedMotion();

  return (
    <motion.section
      initial={reduceMotion ? false : { opacity: 0, y: 18 }}
      whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.12 }}
      transition={{ duration: 0.65, ease: [0.16, 1, 0.3, 1] }}
      className={`dashboard-panel flex flex-col overflow-hidden ${className}`}
    >
      <header className="flex items-start justify-between gap-4 border-b border-white/10 px-6 py-5">
        <div className="min-w-0">
          <h2 className="font-display text-sm font-medium tracking-tight text-white/90">{title}</h2>
          {subtitle && <p className="mt-1 text-xs leading-5 text-white/40">{subtitle}</p>}
        </div>
        {action}
      </header>
      <div className={bodyClassName}>{children}</div>
    </motion.section>
  );
}

function ChartTooltip({
  active,
  payload,
  label,
}: {
  active?: boolean;
  payload?: { name: string; value: number; color: string }[];
  label?: string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg border border-border bg-popover px-3 py-2 shadow-xl">
      <p className="mb-2 font-mono text-[11px] text-muted-foreground">{label}</p>
      <div className="space-y-1">
        {payload.map((entry) => (
          <div key={entry.name} className="flex items-center gap-2 text-xs">
            <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: entry.color }} />
            <span className="capitalize text-muted-foreground">{entry.name}</span>
            <span className="ml-auto font-mono tabular-nums text-foreground">{entry.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function SkeletonBlock({ className = "" }: { className?: string }) {
  return <div className={`animate-pulse rounded-xl bg-white/[0.06] ${className}`} />;
}

/* ------------------------------------------------------------------ *
 * Dashboard
 * ------------------------------------------------------------------ */

export default function Dashboard() {
  const [data, setData] = useState<DashboardData>(EMPTY_DATA);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [range, setRange] = useState<Range>(7);
  const [fileQuery, setFileQuery] = useState("");
  const [updatedAt, setUpdatedAt] = useState<number>(Date.now());
  const [, forceTick] = useState(0);
  const palette = useChartPalette();

  const safeFetch = async (url: string) => {
    try {
      const res = await fetch(url, { credentials: "include" });
      if (!res.ok) return null;
      return await res.json();
    } catch {
      return null;
    }
  };

  const fetchData = useCallback(
    async (showSpinner: boolean) => {
      if (showSpinner) setRefreshing(true);
      try {
        const [statsData, trendsData, activityData, filesData, historyData] = await Promise.all([
          safeFetch(`${API_BASE}/dashboard/stats`),
          safeFetch(`${API_BASE}/dashboard/trends?days=${range * 2}`),
          safeFetch(`${API_BASE}/dashboard/recent-scans?limit=6`),
          safeFetch(`${API_BASE}/dashboard/vulnerable-files?limit=10`),
          safeFetch(`${API_BASE}/scans/history?limit=60`),
        ]);

        if (!statsData) {
          setError("Could not reach the API. Start the backend and try again.");
          setData(EMPTY_DATA);
          return;
        }

        /* Latest completed scan per repository → risk ranking */
        const latestByRepo = new Map<string, { name: string; owner: string; scanned: string; severities: Record<string, number>; issues: number }>();
        for (const scan of historyData?.scans ?? []) {
          if (scan.status !== "completed" || scan.error_message) continue;
          const key = `${scan.repo_owner}/${scan.repo_name}`;
          const current = latestByRepo.get(key);
          const scannedAt = scan.completed_at ?? "";
          if (current && current.scanned >= scannedAt) continue;
          const severities = scan.severity_summary ?? {};
          latestByRepo.set(key, {
            name: scan.repo_name,
            owner: scan.repo_owner,
            scanned: scannedAt,
            severities: {
              CRITICAL: severities.critical ?? 0,
              HIGH: severities.high ?? 0,
              MEDIUM: severities.medium ?? 0,
              LOW: severities.low ?? 0,
            },
            issues: scan.total_issues ?? 0,
          });
        }
        const repos = [...latestByRepo.values()]
          .map((repo) => ({ ...repo, risk: riskOf(repo.severities) }))
          .sort((a, b) => b.risk - a.risk)
          .slice(0, 6);

        const allTrends: TrendPoint[] = trendsData?.trends ?? [];
        const currentTrends = allTrends.slice(Math.max(0, allTrends.length - range));
        const previousTrends = allTrends.slice(0, Math.max(0, allTrends.length - range));

        setData({
          stats: statsData.stats ?? {},
          trends: currentTrends,
          previous: previousTrends,
          recentActivity: activityData?.recentActivity ?? [],
          vulnerableFiles: filesData?.vulnerableFiles ?? [],
          repos,
        });
        setError(null);
        setUpdatedAt(Date.now());
      } catch {
        setError("Unexpected error while loading dashboard data.");
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [range]
  );

  useEffect(() => {
    setLoading(true);
    fetchData(false);
  }, [fetchData]);

  useEffect(() => {
    const interval = setInterval(() => fetchData(true), AUTO_REFRESH_MS);
    return () => clearInterval(interval);
  }, [fetchData]);

  useEffect(() => {
    const timer = setInterval(() => forceTick((tick) => tick + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  const stats = data.stats ?? {};
  const critical = stats.criticalVulns ?? 0;
  const high = stats.highVulns ?? 0;
  const medium = stats.mediumVulns ?? 0;
  const low = stats.lowVulns ?? 0;
  const totalFindings = critical + high + medium + low;

  const rawRiskScore = critical * 10 + high * 5 + medium * 2 + low * 0.5;
  const riskScore = Math.min(100, Math.round((rawRiskScore / Math.max(1, totalFindings * 10)) * 100));
  const riskLabel = riskScore >= 70 ? "High risk" : riskScore >= 35 ? "Moderate risk" : "Low risk";

  const criticalSeries = useMemo(() => data.trends.map((point) => point.critical ?? 0), [data.trends]);
  const highSeries = useMemo(() => data.trends.map((point) => point.high ?? 0), [data.trends]);
  const mediumSeries = useMemo(() => data.trends.map((point) => point.medium ?? 0), [data.trends]);

  const severityMix = useMemo(
    () =>
      SEVERITY_KEYS.map((key) => ({
        key,
        label: severityTone(key).label,
        value: key === "CRITICAL" ? critical : key === "HIGH" ? high : key === "MEDIUM" ? medium : low,
        tone: severityTone(key),
      })),
    [critical, high, medium, low]
  );

  const filteredFiles = useMemo(() => {
    const needle = fileQuery.trim().toLowerCase();
    if (!needle) return data.vulnerableFiles;
    return data.vulnerableFiles.filter(
      (file) =>
        file.file.toLowerCase().includes(needle) ||
        (file.type ?? "").toLowerCase().includes(needle) ||
        (file.severity ?? "").toLowerCase().includes(needle)
    );
  }, [data.vulnerableFiles, fileQuery]);

  const secondsAgo = Math.max(0, Math.round((Date.now() - updatedAt) / 1000));

  const animatedRisk = useCountUp(riskScore);
  const animatedCritical = useCountUp(critical);
  const animatedHigh = useCountUp(high);
  const animatedFiles = useCountUp(stats.filesScanned ?? 0);

  const exportReport = () => {
    const payload = {
      exportedAt: new Date().toISOString(),
      range,
      stats,
      riskScore,
      severityMix: severityMix.map(({ key, label, value }) => ({ key, label, value })),
      trends: data.trends,
      repositoriesAtRisk: data.repos,
      recentScans: data.recentActivity,
      vulnerableFiles: data.vulnerableFiles,
    };
    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `revamp-security-report-${new Date().toISOString().slice(0, 10)}.json`;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="dashboard-page min-h-full px-6 py-10 lg:px-10">
        <div className="mx-auto max-w-[1440px] space-y-6">
          <SkeletonBlock className="h-20 w-full" />
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            {[0, 1, 2, 3].map((index) => (
              <SkeletonBlock key={index} className="h-40 w-full" />
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            <SkeletonBlock className="h-96 w-full lg:col-span-2" />
            <SkeletonBlock className="h-96 w-full" />
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="dashboard-page min-h-full text-white">
      {/* Ambient backdrop */}
      <div className="pointer-events-none absolute inset-x-0 top-0 h-[320px] overflow-hidden" aria-hidden="true">
        <div className="absolute left-1/2 top-[-60%] h-[420px] w-[900px] -translate-x-1/2 rounded-full bg-cyan-200/[0.07] blur-[120px]" />
      </div>

      <div className="relative mx-auto max-w-[1440px] px-6 py-10 lg:px-10 lg:py-12">
        {/* ── Header ─────────────────────────────────────────────── */}
        <header className="flex flex-col gap-6 border-b border-white/10 pb-8 lg:flex-row lg:items-end lg:justify-between">
          <div className="min-w-0">
            <p className="font-mono text-[10px] uppercase tracking-[0.22em] text-cyan-100/55">
              Security overview
            </p>
            <h1 className="mt-3 font-display text-3xl font-medium tracking-[-0.055em] text-white sm:text-4xl">
              Posture across your repositories
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-6 text-white/45">
              {stats.totalRepos ?? 0} repositor{(stats.totalRepos ?? 0) === 1 ? "y" : "ies"} ·{" "}
              {stats.totalScans ?? 0} scans · {(stats.filesScanned ?? 0).toLocaleString()} files analysed ·{" "}
              {totalFindings} open finding{totalFindings === 1 ? "" : "s"}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <div
              role="group"
              aria-label="Time range"
              className="flex items-center gap-0.5 rounded-full border border-white/10 bg-white/[0.035] p-1"
            >
              {([7, 30, 90] as Range[]).map((option) => (
                <button
                  key={option}
                  onClick={() => setRange(option)}
                    className={`rounded-full px-3 py-1.5 text-xs font-medium transition-colors ${
                      range === option
                        ? "bg-white text-black"
                        : "text-white/45 hover:text-white"
                  }`}
                >
                  {option}d
                </button>
              ))}
            </div>

            <Link
              to="/repositories"
              className="inline-flex h-10 items-center gap-1.5 rounded-full bg-white px-4 text-xs font-semibold text-black transition-all hover:bg-cyan-100 hover:shadow-[0_0_24px_rgba(165,243,252,0.16)]"
            >
              <GitBranch className="h-3.5 w-3.5" />
              Scan repository
            </Link>

            <button
              onClick={exportReport}
              className="inline-flex h-10 items-center gap-1.5 rounded-full border border-white/10 bg-white/[0.035] px-4 text-xs font-medium text-white/70 transition-colors hover:bg-white/[0.08] hover:text-white"
            >
              <Download className="h-3.5 w-3.5" />
              Export
            </button>

            <button
              onClick={() => fetchData(true)}
              aria-label="Refresh dashboard"
              className="inline-flex h-10 w-10 items-center justify-center rounded-full border border-white/10 bg-white/[0.035] text-white/45 transition-colors hover:bg-white/[0.08] hover:text-white"
            >
              <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            </button>
          </div>
        </header>

        <div className="dashboard-status-strip mt-6 flex flex-wrap items-center gap-x-5 gap-y-2 border-y border-white/10 py-3 text-[10px] font-mono uppercase tracking-[0.16em] text-white/35">
          <span className="inline-flex items-center gap-2 text-emerald-200/75">
            <span className="relative flex h-1.5 w-1.5">
              <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-300/70" />
              <span className="relative h-1.5 w-1.5 rounded-full bg-emerald-300" />
            </span>
            Monitoring active
          </span>
          <span>Last sync {secondsAgo}s ago</span>
          <span>Auto-refresh {AUTO_REFRESH_MS / 1000}s</span>
          <span className="ml-auto hidden text-cyan-100/55 sm:inline">Live repository posture</span>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-8 flex items-center gap-3 rounded-xl border border-rose-300/20 bg-rose-300/[0.08] px-4 py-3 text-sm text-rose-100"
          >
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
            <button
              onClick={() => fetchData(true)}
              className="ml-auto text-xs font-medium underline underline-offset-4 hover:opacity-80"
            >
              Retry
            </button>
          </div>
        )}

        <div className="dashboard-section-label mt-10">Signal overview</div>
        {/* ── Signal overview bento ────────────────────────────────── */}
        <div className="mt-6 grid grid-cols-1 gap-4 lg:grid-cols-12">
          <section className="flex flex-col justify-between rounded-xl border border-white/[0.08] bg-zinc-950/70 p-6 lg:col-span-5" aria-labelledby="posture-command-title">
            <div className="flex items-start justify-between gap-4">
              <div>
                <p id="posture-command-title" className="font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-white/45">Risk score</p>
                <p className="mt-1 text-xs text-white/25">Posture command</p>
              </div>
              <span className={`rounded border px-2.5 py-0.5 font-mono text-xs uppercase tracking-[0.08em] ${
                riskScore >= 70
                  ? "border-rose-500/20 bg-rose-500/10 text-rose-400"
                  : riskScore >= 35
                  ? "border-amber-500/20 bg-amber-500/10 text-amber-400"
                  : "border-sky-500/20 bg-sky-500/10 text-sky-400"
              }`}>
                {riskLabel}
              </span>
            </div>

            <div className="py-10">
              <div className="flex items-baseline gap-2">
                <span className="font-mono text-5xl font-semibold tabular-nums tracking-tight text-white">{animatedRisk}</span>
                <span className="font-mono text-sm text-white/30">/ 100</span>
              </div>
              <div className="mt-5 flex items-center gap-1.5" role="meter" aria-label={`Risk score ${riskScore} out of 100`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={riskScore}>
                {Array.from({ length: 20 }, (_, index) => {
                  const lit = index < Math.ceil(riskScore / 5);
                  const tone = riskScore >= 70 ? "bg-rose-400" : riskScore >= 35 ? "bg-amber-400" : "bg-sky-400";
                  return <span key={index} className={`h-2 flex-1 rounded-sm ${lit ? tone : "bg-white/10"}`} />;
                })}
              </div>
              <div className="mt-2 flex justify-between font-mono text-[9px] uppercase tracking-[0.14em] text-white/25">
                <span>Low</span>
                <span>Elevated</span>
                <span>High</span>
              </div>
            </div>

            <div className="flex items-end justify-between gap-5 border-t border-white/[0.08] pt-4">
              <p className="max-w-[230px] text-xs leading-5 text-white/45">Severity-weighted exposure across the current repository set.</p>
              <Link to="/vulnerabilities" className="shrink-0 text-xs font-medium text-amber-300 transition-colors hover:text-amber-200">
                Review elevated findings <span aria-hidden="true">→</span>
              </Link>
            </div>
          </section>

          <section className="divide-y divide-white/[0.06] overflow-hidden rounded-xl border border-white/[0.08] bg-zinc-950/70 lg:col-span-7" aria-label="Security telemetry">
            <div className="flex items-center justify-between gap-4 p-4 sm:px-6">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <span className="h-2 w-2 shrink-0 rounded-full bg-rose-400" />
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-white/85">Critical findings</p>
                  <p className="truncate text-xs text-white/35">Immediate exploitation risk</p>
                </div>
              </div>
              <div className="hidden shrink-0 sm:block">
                <Sparkline values={criticalSeries.slice(-8)} color={palette.critical} width={112} height={28} />
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <span className="font-mono text-2xl font-semibold tabular-nums text-white">{animatedCritical}</span>
                <TelemetryDelta label="this week" change={sum(data.trends, "critical") - sum(data.previous, "critical")} invert />
              </div>
            </div>

            <div className="flex items-center justify-between gap-4 p-4 sm:px-6">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <span className="h-2 w-2 shrink-0 rounded-full bg-amber-400" />
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-white/85">High findings</p>
                  <p className="truncate text-xs text-white/35">Elevated exposure requiring review</p>
                </div>
              </div>
              <div className="hidden shrink-0 sm:block">
                <Sparkline values={highSeries.slice(-8)} color={palette.high} width={112} height={28} />
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <span className="font-mono text-2xl font-semibold tabular-nums text-white">{animatedHigh}</span>
                <TelemetryDelta label="today" change={sum(data.trends, "high") - sum(data.previous, "high")} invert />
              </div>
            </div>

            <div className="flex items-center justify-between gap-4 p-4 sm:px-6">
              <div className="flex min-w-0 flex-1 items-center gap-3">
                <span className="h-2 w-2 shrink-0 rounded-full bg-cyan-300" />
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-white/85">Files scanned</p>
                  <p className="truncate text-xs text-white/35">Current coverage footprint</p>
                </div>
              </div>
              <div className="hidden shrink-0 sm:block">
                <Sparkline values={mediumSeries.slice(-8)} color={palette.medium} width={112} height={28} />
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <span className="font-mono text-2xl font-semibold tabular-nums text-white">{animatedFiles.toLocaleString()}</span>
                <TelemetryDelta label="scans" />
              </div>
            </div>
          </section>
        </div>

        <div className="dashboard-section-label mt-12">Trend intelligence</div>
        {/* ── Charts ─────────────────────────────────────────────── */}
        <div className="mt-10 grid gap-5 lg:grid-cols-3">
          <Panel
            className="lg:col-span-2"
            title="Findings over time"
            subtitle={`New issues detected in the last ${range} days`}
            action={
              <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                {[
                  { key: "critical", color: palette.critical },
                  { key: "high", color: palette.high },
                ].map((entry) => (
                  <span key={entry.key} className="inline-flex items-center gap-1.5 capitalize">
                    <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: entry.color }} />
                    {entry.key}
                  </span>
                ))}
              </div>
            }
            bodyClassName="flex-1"
          >
            <div className="h-[300px] w-full px-2 py-4">
              {data.trends.length === 0 ? (
                <div className="flex h-full flex-col items-center justify-center gap-2 text-center">
                  <Activity className="h-6 w-6 text-muted-foreground/60" />
                  <p className="text-sm text-muted-foreground">No trend data for this range yet.</p>
                </div>
              ) : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data.trends} margin={{ top: 4, right: 12, left: -18, bottom: 0 }}>
                    <defs>
                      <linearGradient id="dashCritical" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={palette.critical} stopOpacity={0.28} />
                        <stop offset="100%" stopColor={palette.critical} stopOpacity={0} />
                      </linearGradient>
                      <linearGradient id="dashHigh" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor={palette.high} stopOpacity={0.24} />
                        <stop offset="100%" stopColor={palette.high} stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid stroke={palette.grid} strokeDasharray="3 3" vertical={false} />
                    <XAxis
                      dataKey="name"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: palette.axis, fontSize: 11 }}
                      dy={6}
                    />
                    <YAxis
                      axisLine={false}
                      tickLine={false}
                      tick={{ fill: palette.axis, fontSize: 11 }}
                      width={44}
                    />
                    <Tooltip cursor={{ stroke: palette.grid }} content={<ChartTooltip />} />
                    <Area
                      type="monotone"
                      dataKey="critical"
                      name="critical"
                      stroke={palette.critical}
                      strokeWidth={2}
                      fill="url(#dashCritical)"
                    />
                    <Area
                      type="monotone"
                      dataKey="high"
                      name="high"
                      stroke={palette.high}
                      strokeWidth={2}
                      fill="url(#dashHigh)"
                    />
                  </AreaChart>
                </ResponsiveContainer>
              )}
            </div>
          </Panel>

          <Panel title="Severity mix" subtitle={`${totalFindings} open findings`} bodyClassName="flex-1">
            <div className="flex h-full flex-col p-5">
              <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
                {severityMix.map((entry) =>
                  entry.value > 0 ? (
                    <span
                      key={entry.key}
                      className={entry.tone.solid}
                      style={{ width: `${(entry.value / Math.max(1, totalFindings)) * 100}%` }}
                      title={`${entry.label}: ${entry.value}`}
                    />
                  ) : null
                )}
              </div>

              <ul className="mt-6 space-y-3.5">
                {severityMix.map((entry) => (
                  <li key={entry.key} className="flex items-center gap-3">
                    <span className={`h-2 w-2 rounded-full ${entry.tone.solid}`} />
                    <span className="text-sm text-foreground/90">{entry.label}</span>
                    <span className="ml-auto font-mono tabular-nums text-sm text-foreground">
                      {entry.value}
                    </span>
                    <span className="w-10 text-right font-mono text-[11px] text-muted-foreground">
                      {totalFindings ? Math.round((entry.value / totalFindings) * 100) : 0}%
                    </span>
                  </li>
                ))}
              </ul>

              <div className="mt-auto pt-6">
                <div className="rounded-lg border border-border bg-muted/40 p-4">
                  <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-muted-foreground">
                    Weighted formula
                  </p>
                  <p className="mt-2 font-mono text-[11px] leading-relaxed text-muted-foreground">
                    (Critical ×10) + (High ×5) + (Medium ×2) + (Low ×0.5)
                    <br />
                    Score &gt; 50 = high risk
                  </p>
                </div>
              </div>
            </div>
          </Panel>
        </div>

        <div className="dashboard-section-label mt-12">Repository posture</div>
        {/* ── Repositories at risk + activity ────────────────────── */}
        <div className="mt-10 grid gap-5 lg:grid-cols-3">
          <Panel
            className="lg:col-span-2"
            title="Repositories at risk"
            subtitle="Latest completed scan per repository, ranked by risk score"
            action={
              <Link
                to="/repositories"
                className="inline-flex items-center gap-1 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                Manage
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
            }
          >
            {data.repos.length === 0 ? (
              <div className="flex flex-col items-center gap-2 px-5 py-14 text-center">
                <Boxes className="h-6 w-6 text-muted-foreground/60" />
                <p className="text-sm text-muted-foreground">No completed scans yet.</p>
                <p className="text-xs text-muted-foreground/70">
                  Run a scan to rank your repositories by risk.
                </p>
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[640px] border-collapse text-sm">
                  <thead>
                    <tr className="border-b border-border text-left text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
                      <th className="px-5 py-3 font-semibold">Repository</th>
                      <th className="px-3 py-3 font-semibold">Severity spread</th>
                      <th className="px-3 py-3 text-right font-semibold">Findings</th>
                      <th className="px-3 py-3 text-right font-semibold">Risk</th>
                      <th className="px-5 py-3 text-right font-semibold">Scanned</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.repos.map((repo) => {
                      const tone = repo.risk > 50 ? severityTone("CRITICAL") : repo.risk > 0 ? severityTone("MEDIUM") : severityTone("LOW");
                      const total = Math.max(1, repo.issues);
                      return (
                        <tr
                          key={`${repo.owner}/${repo.name}`}
                          className="group border-b border-border/60 transition-colors last:border-b-0 hover:bg-muted/40"
                        >
                          <td className="px-5 py-3">
                            <div className="flex items-center gap-2.5">
                              <GitBranch className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                              <div className="min-w-0">
                                <p className="truncate text-[13px] font-medium text-foreground">{repo.name}</p>
                                <p className="truncate font-mono text-[10px] text-muted-foreground">{repo.owner}</p>
                              </div>
                            </div>
                          </td>
                          <td className="px-3 py-3">
                            <div className="flex h-1.5 w-40 overflow-hidden rounded-full bg-muted">
                              {SEVERITY_KEYS.map((key) => {
                                const value = repo.severities[key] ?? 0;
                                if (!value) return null;
                                return (
                                  <span
                                    key={key}
                                    className={severityTone(key).solid}
                                    style={{ width: `${(value / total) * 100}%` }}
                                    title={`${key}: ${value}`}
                                  />
                                );
                              })}
                            </div>
                          </td>
                          <td className="px-3 py-3 text-right font-mono tabular-nums text-foreground">
                            {repo.issues}
                          </td>
                          <td className="px-3 py-3 text-right">
                            <span
                              className={`inline-flex min-w-[2.5rem] justify-end rounded border px-1.5 py-0.5 font-mono text-[11px] tabular-nums ${tone.bg} ${tone.text} ${tone.border}`}
                            >
                              {Math.round(repo.risk)}
                            </span>
                          </td>
                          <td className="px-5 py-3 text-right font-mono text-[11px] text-muted-foreground">
                            {repo.scanned ? new Date(repo.scanned).toLocaleDateString() : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel
            title="Recent scans"
            subtitle="Live activity across your repositories"
            action={
              <span className="inline-flex items-center gap-1.5 font-mono text-[11px] text-muted-foreground">
                <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-success" />
                {secondsAgo}s ago
              </span>
            }
          >
            <div className="p-5">
              {data.recentActivity.length === 0 ? (
                <div className="flex flex-col items-center gap-2 py-12 text-center">
                  <Activity className="h-6 w-6 text-muted-foreground/60" />
                  <p className="text-sm text-muted-foreground">No scans recorded yet.</p>
                  <Link
                    to="/repositories"
                    className="text-xs text-primary underline underline-offset-4 hover:opacity-80"
                  >
                    Scan a repository
                  </Link>
                </div>
              ) : (
                <ol className="relative ml-1 space-y-5 border-l border-border pl-6">
                  {data.recentActivity.map((activity) => {
                    const failed = activity.status === "failed";
                    const scanning = activity.status === "scanning";
                    return (
                      <li key={activity.id ?? activity.repo} className="relative">
                        <span
                          className={`absolute -left-[31px] top-1 flex h-3 w-3 items-center justify-center rounded-full border-2 border-card ${
                            failed
                              ? "bg-destructive"
                              : scanning
                              ? "bg-info"
                              : "bg-success"
                          } ${scanning ? "animate-pulse" : ""}`}
                        />
                        <div className="flex items-start justify-between gap-4">
                          <div className="min-w-0">
                            <p className="truncate text-sm font-medium text-foreground">{activity.repo}</p>
                            <p className="mt-0.5 text-[11px] text-muted-foreground">{activity.time}</p>
                          </div>
                          <div className="shrink-0 text-right">
                            <span
                              className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                                failed
                                  ? "border-destructive/25 bg-destructive/10 text-destructive"
                                  : scanning
                                  ? "border-info/25 bg-info/10 text-info"
                                  : "border-success/25 bg-success/10 text-success"
                              }`}
                            >
                              {activity.status}
                            </span>
                            {activity.issues > 0 && (
                              <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                                {activity.issues} issue{activity.issues === 1 ? "" : "s"}
                              </p>
                            )}
                          </div>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </div>
          </Panel>
        </div>

        <div className="dashboard-section-label mt-12">File-level triage</div>
        {/* ── Files needing attention ────────────────────────────── */}
        <div className="mt-10">
          <Panel
            title="Files needing attention"
            subtitle="Highest severity findings from your latest scans"
            action={
              <div className="relative">
                <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
                <input
                  value={fileQuery}
                  onChange={(event) => setFileQuery(event.target.value)}
                  placeholder="Filter files…"
                  aria-label="Filter files"
                  className="h-9 w-56 rounded-full border border-white/10 bg-white/[0.035] pl-8 pr-3 text-xs text-white/80 placeholder:text-white/30 focus-visible:border-cyan-200/35 focus-visible:outline-none"
                />
              </div>
            }
          >
            {filteredFiles.length === 0 ? (
              <div className="flex flex-col items-center gap-2 px-5 py-14 text-center">
                <FileCode2 className="h-6 w-6 text-muted-foreground/60" />
                <p className="text-sm text-muted-foreground">
                  {data.vulnerableFiles.length === 0
                    ? "No vulnerable files yet."
                    : "No files match this filter."}
                </p>
                <p className="text-xs text-muted-foreground/70">
                  {data.vulnerableFiles.length === 0
                    ? "Run a scan to populate this view."
                    : "Try a different path or issue type."}
                </p>
              </div>
            ) : (
              <ul className="grid divide-y divide-border sm:grid-cols-2 sm:divide-y-0">
                {filteredFiles.map((file, index) => {
                  const tone = severityTone(file.severity);
                  return (
                    <li
                      key={`${file.file}-${index}`}
                      className={`group relative flex items-center gap-3 px-5 py-3 transition-colors hover:bg-muted/40 ${
                        index % 2 === 0 ? "sm:border-r sm:border-border" : ""
                      } ${index >= 2 ? "sm:border-t sm:border-border" : ""}`}
                    >
                      <span className={`absolute left-0 top-0 h-full w-[2px] ${tone.solid} opacity-70`} />
                      <FileCode2 className="ml-2 h-4 w-4 shrink-0 text-muted-foreground" />
                      <div className="min-w-0 flex-1 pl-1">
                        <p className="truncate font-mono text-xs text-foreground" title={file.file}>
                          {file.file}
                        </p>
                        <p className="truncate text-[11px] text-muted-foreground">{file.type}</p>
                      </div>
                      <span
                        className={`shrink-0 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${tone.bg} ${tone.text} ${tone.border}`}
                      >
                        {tone.label}
                      </span>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="flex items-center justify-between gap-4 border-t border-border px-5 py-3">
              <span className="font-mono text-[11px] text-muted-foreground">
                {filteredFiles.length} file{filteredFiles.length === 1 ? "" : "s"}
              </span>
              <Link
                to="/vulnerabilities"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
              >
                View all findings
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </Panel>
        </div>

        <p className="mt-6 flex items-center gap-2 text-[11px] text-muted-foreground">
          <Sparkles className="h-3.5 w-3.5" />
          Auto-refresh every {AUTO_REFRESH_MS / 1000}s · risk score = critical×10 + high×5 + medium×2 + low×0.5
        </p>
      </div>
    </div>
  );
}
