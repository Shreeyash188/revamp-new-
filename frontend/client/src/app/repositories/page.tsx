import { useEffect, useState, useMemo, useCallback, useRef } from "react";
import { scanRead, scanRetryDelay, submitScan, validScanReply } from "@/lib/scanNetwork";
import { ScanResultsModal, type ScanResult } from "@/components/ScanFindings";

const API_BASE_URL = "http://localhost:8000";

// --- ICONS ---
const Icons = {
  Github: () => (
    <svg className="w-5 h-5" viewBox="0 0 24 24" fill="currentColor"><path d="M12 0c-6.626 0-12 5.373-12 12 0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23.957-.266 1.983-.399 3.003-.404 1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576 4.765-1.589 8.199-6.086 8.199-11.386 0-6.627-5.373-12-12-12z"/></svg>
  ),
  Star: () => (
    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M11.049 2.927c.3-.921 1.603-.921 1.902 0l1.519 4.674a1 1 0 00.95.69h4.915c.969 0 1.371 1.24.588 1.81l-3.976 2.888a1 1 0 00-.363 1.118l1.518 4.674c.3.922-.755 1.688-1.538 1.118l-3.976-2.888a1 1 0 00-1.176 0l-3.976 2.888c-.783.57-1.838-.197-1.538-1.118l1.518-4.674a1 1 0 00-.363-1.118l-3.976-2.888c-.784-.57-.38-1.81.588-1.81h4.914a1 1 0 00.951-.69l1.519-4.674z" /></svg>
  ),
  Fork: () => (
    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 6a3 3 0 11-6 0 3 3 0 016 0zM17 6a3 3 0 11-6 0 3 3 0 016 0zM12.93 17c.046-.327.07-.66.07-1a6.97 6.97 0 00-1.5-4.33A5 5 0 0119 16v1h-6.07zM6 11a5 5 0 015 5v1H1v-1a5 5 0 015-5z" /></svg>
  ),
  Shield: () => (
    <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z" /></svg>
  ),
  Search: () => (
    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" /></svg>
  ),
};

// --- TYPES ---
interface Toast { id: number; message: string; type?: "success" | "error" | "info"; }
interface Profile { login: string; name?: string; avatar_url?: string; bio?: string; }
interface Owner { login?: string; avatar_url?: string; html_url?: string; }
interface Repo {
  id: number; name: string; full_name?: string; html_url?: string;
  private: boolean; visibility?: string; description?: string;
  updated_at?: string; stargazers_count?: number; forks_count?: number;
  language?: string; owner?: Owner; size?: number;
}
interface ScanStatus {
  scan_id: string; status: string; message: string; progress: string; repo_name?: string;
}

// --- UTILS ---
function timeAgo(iso?: string) {
  if (!iso) return "";
  const dt = new Date(iso);
  const diff = (Date.now() - dt.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}


// ─── TOASTS ───────────────────────────────────────────────────────────────────
function Toasts({ toasts, removeToast }: { toasts: Toast[]; removeToast: (id: number) => void }) {
  return (
    <div className="fixed bottom-5 right-5 flex flex-col gap-2 z-[100] max-w-sm w-full pointer-events-none">
      {toasts.map((t) => (
        <div
          key={t.id}
          className={`px-4 py-3 rounded-lg shadow-xl border backdrop-blur-md flex items-center gap-3 pointer-events-auto cursor-pointer transition-all ${
            t.type === "error"   ? "bg-red-950/90 border-red-800/60 text-red-200"
            : t.type === "info" ? "bg-zinc-900/90 border-zinc-700/60 text-zinc-200"
            : "bg-emerald-950/90 border-emerald-800/60 text-emerald-200"
          }`}
          onClick={() => removeToast(t.id)}
        >
          <span className={`w-1.5 h-1.5 rounded-full flex-shrink-0 ${
            t.type === "error" ? "bg-red-400" : t.type === "info" ? "bg-zinc-400" : "bg-emerald-400"
          }`} />
          <span className="text-sm font-medium">{t.message}</span>
        </div>
      ))}
    </div>
  );
}




// ─── SCAN PROGRESS ────────────────────────────────────────────────────────────
function ScanProgress({ scanId, repoName, onComplete }: {
  scanId: string; repoName: string; onComplete: (result: ScanResult) => void;
}) {
  const [status, setStatus] = useState<ScanStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [notice, setNotice] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [resume, setResume] = useState(0);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let request: AbortController;
    let errors = 0;
    let completed = status?.status === "completed";
    const url = `${API_BASE_URL}/api/scanning/scans/${scanId}`;

    async function poll() {
      request = new AbortController();
      const timeout = setTimeout(() => request.abort(), completed ? 60000 : 15000);
      try {
        const res = await fetch(completed ? url : url + "/status", {
          credentials: "include", signal: request.signal,
        });
        if (stopped) return;
        if (res.status === 401 || res.status === 403 || (res.status === 404 && errors >= 5)) {
          setUnavailable(true);
          setError(res.status === 401 ? "Sign in again to view this scan." : "Check Scan History for this repository.");
          return;
        }
        if (!res.ok) throw new Error(String(res.status));
        const data = await res.json();
        if (stopped) return;
        if (!validScanReply(data, scanId, completed)) throw new Error("Incomplete scan response");
        if (completed) {
          onComplete(data);
          return;
        }
        errors = 0;
        setNotice("");
        setStatus(data);
        if (["failed", "cancelled"].includes(data.status)) {
          setError(data.message || (data.status === "failed" ? "Scan failed." : "Scan cancelled."));
          return;
        }
        completed = data.status === "completed";
        timer = setTimeout(poll, completed ? 0 : 1500);
      } catch {
        if (stopped) return;
        const delay = scanRetryDelay(++errors);
        if (delay === null) {
          setUnavailable(true);
          setError(completed ? "Scan completed. Reconnect to download results." :
            "Connection interrupted. The scan may still be running.");
          return;
        }
        setNotice(completed ? "Scan complete. Retrying results download…" : "Connection interrupted. Retrying status check…");
        timer = setTimeout(poll, delay);
      } finally {
        clearTimeout(timeout);
      }
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
      request.abort();
    };
  }, [scanId, resume]);

  if (error) {
    return (
      <div className="min-h-screen bg-zinc-950 flex items-center justify-center p-4">
        <div className="bg-red-950/20 border border-red-900/40 p-6 rounded-2xl max-w-md w-full text-center">
          <p className="text-red-400 font-semibold mb-2">{unavailable ? "Scan unavailable" : status?.status === "cancelled" ? "Scan cancelled" : "Scan failed"}</p>
          <p className="text-zinc-500 text-sm">{error}</p>
          {unavailable && <button className="block mx-auto mt-4 text-sm text-white underline" onClick={() => {
            setNotice(""); setError(null); setUnavailable(false); setResume(value => value + 1);
          }}>Resume {status?.status === "completed" ? "download" : "status check"}</button>}
          <a className="inline-block mt-4 text-sm underline" href="/history">Open Scan History</a>
        </div>
      </div>
    );
  }

  const progress = parseInt(status?.progress || "0");
  const steps = ["Queued", "Cloning", "Analyzing", "Finalizing"];
  const stepIdx = status?.status === "queued" ? 0 : status?.status === "cloning" ? 1 : status?.status === "analyzing" ? 2 : 3;

  return (
    <div className="min-h-screen bg-zinc-950 flex items-center justify-center p-4">
      <div className="w-full max-w-md">
        <div className="text-center mb-10">
          <div className="w-16 h-16 bg-indigo-500/10 rounded-2xl flex items-center justify-center mx-auto mb-5 text-indigo-400 border border-indigo-500/20">
            <Icons.Shield />
          </div>
          <h2 className="text-xl font-bold text-zinc-100 mb-1.5">Scanning {repoName}</h2>
          <p role="status" className="text-zinc-400 text-sm">{notice || status?.message || "Analysing your codebase for vulnerabilities…"}</p>
        </div>
        <div className="space-y-6">
          <div className="h-0.5 w-full bg-zinc-900 rounded-full overflow-hidden">
            <div className="h-full bg-indigo-500 transition-all duration-700 ease-out" style={{ width: `${progress}%` }} />
          </div>
          <div className="grid grid-cols-4 gap-2">
            {steps.map((step, idx) => (
              <div key={step} className={`flex flex-col items-center gap-2 ${idx <= stepIdx ? "text-indigo-400" : "text-zinc-700"}`}>
                <div className={`w-2.5 h-2.5 rounded-full ${
                  idx === stepIdx ? "bg-indigo-500 animate-pulse" : idx < stepIdx ? "bg-indigo-500" : "bg-zinc-800"
                }`} />
                <span className="text-[10px] font-medium uppercase tracking-wider text-center">{step}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

// ─── REPO CARD ────────────────────────────────────────────────────────────────
function RepoCard({ repo, onScanStart, scanning }: { repo: Repo; onScanStart: () => void; scanning: boolean }) {
  return (
    <div className="group rounded-2xl border border-white/10 bg-white/[0.025] p-6 transition-all duration-300 hover:-translate-y-0.5 hover:border-cyan-200/25 hover:bg-white/[0.045]">
      <div className="flex justify-between items-start gap-4">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2.5 mb-2">
            <div className="rounded-xl border border-cyan-200/15 bg-cyan-200/[0.08] p-1.5 text-cyan-100"><Icons.Github /></div>
            <a href={repo.html_url} target="_blank" rel="noreferrer"
              className="truncate text-sm font-semibold text-white/85 transition-colors hover:text-cyan-100">
              {repo.name}
            </a>
              <span className={`flex-shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
                repo.private ? "border-amber-200/20 bg-amber-200/[0.08] text-amber-200" : "border-emerald-200/20 bg-emerald-200/[0.08] text-emerald-200"
            }`}>
              {repo.private ? "Private" : "Public"}
            </span>
          </div>
          <p className="mb-4 h-8 line-clamp-2 text-xs leading-relaxed text-white/42">
            {repo.description || "No description provided."}
          </p>
          <div className="flex items-center gap-4 text-xs text-white/35">
            {repo.language && (
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-cyan-200/70" />
                {repo.language}
              </span>
            )}
            <span className="flex items-center gap-1"><Icons.Star /> {repo.stargazers_count}</span>
            <span className="flex items-center gap-1"><Icons.Fork /> {repo.forks_count}</span>
            <span className="hidden sm:inline">{timeAgo(repo.updated_at)}</span>
          </div>
        </div>
        <button
          onClick={onScanStart}
          disabled={scanning}
          className={`flex-shrink-0 px-4 py-2 rounded-lg text-xs font-semibold transition-all duration-200 ${
              scanning
                ? "cursor-not-allowed bg-white/[0.06] text-white/25"
                : "bg-white text-black shadow-none hover:bg-cyan-100 active:scale-95"
          }`}
        >
          {scanning ? "Scanning…" : "Scan Now"}
        </button>
      </div>
    </div>
  );
}

// ─── MAIN PAGE ────────────────────────────────────────────────────────────────
export default function RepositoriesPage() {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [repos, setRepos] = useState<Repo[]>(() => {
    try {
      const cached = sessionStorage.getItem("revamp_repos");
      return cached ? JSON.parse(cached) : [];
    } catch { return []; }
  });
  const [loading, setLoading] = useState(true);
  const [reposLoading, setReposLoading] = useState(false);
  const [reposLoaded, setReposLoaded] = useState(() => {
    try { return !!sessionStorage.getItem("revamp_repos"); } catch { return false; }
  });
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [activeScanId, setActiveScanId] = useState<string | null>(null);
  const startingScan = useRef(false);
  const [activeScanRepo, setActiveScanRepo] = useState<string | null>(null);
  const [scanResult, setScanResult] = useState<ScanResult | null>(null);

  const filteredRepos = useMemo(() =>
    repos.filter(r =>
      r.name.toLowerCase().includes(query.toLowerCase()) ||
      (r.description && r.description.toLowerCase().includes(query.toLowerCase()))
    ), [repos, query]);

  const addToast = useCallback((message: string, type: Toast["type"] = "info") => {
    const id = Date.now();
    setToasts(prev => [...prev, { id, message, type }]);
    setTimeout(() => setToasts(prev => prev.filter(t => t.id !== id)), 5000);
  }, []);

  const removeToast = useCallback((id: number) => setToasts(prev => prev.filter(t => t.id !== id)), []);

  useEffect(() => {
    const initProfile = async () => {
      setLoading(true);
      try {
        const pRes = await scanRead(`${API_BASE_URL}/api/github/profile`);
        if (pRes.status === 401) { setError("auth"); return; }
        if (!pRes.ok) throw new Error("Profile unavailable");
        setProfile(await pRes.json());
      } catch {
        setError("Failed to load profile");
      } finally {
        setLoading(false);
      }
    };
    initProfile();
  }, []);

  const loadRepos = useCallback(async () => {
    if (reposLoading) return;
    setReposLoading(true);
    try {
      const rRes = await scanRead(`${API_BASE_URL}/api/github/repos?sort=updated&per_page=50`);
      if (!rRes.ok) throw new Error("Failed to load repositories");
      const rData = await rRes.json();
      const repoList = Array.isArray(rData) ? rData : (rData.repositories || []);
      setRepos(repoList);
      try { sessionStorage.setItem("revamp_repos", JSON.stringify(repoList)); } catch {}
      setReposLoaded(true);
    } catch {
      addToast("Failed to load repositories", "error");
    } finally {
      setReposLoading(false);
    }
  }, [reposLoading, addToast]);

  const handleScanStart = async (repo: Repo) => {
    const owner = repo.owner?.login || repo.full_name?.split("/")[0] || "";
    const repoKey = `${owner}/${repo.name}`;
    if (startingScan.current || activeScanRepo) return;
    startingScan.current = true;

    try {
      const eligibilityRes = await fetch(
        `${API_BASE_URL}/api/scanning/repos/${owner}/${repo.name}/check-eligibility?branch=main`,
        { method: "POST", credentials: "include", signal: AbortSignal.timeout(20000) }
      );

      if (!eligibilityRes.ok) {
        const err = await eligibilityRes.json().catch(() => ({ detail: eligibilityRes.statusText }));
        addToast(`Eligibility check failed: ${err.detail}`, "error");
        return;
      }

      const eligibility = await eligibilityRes.json();

      let force = false;
      if (typeof eligibility?.eligible !== "boolean") {
        throw new Error("Incomplete eligibility check. Please retry.");
      } else if (!eligibility.eligible) {
        const confirmed = window.confirm(
          `⚠️ ${eligibility.reason}\n\n` +
          `Last scanned: ${eligibility.last_scanned_commit || "Never"}\n` +
          `Latest commit: ${eligibility.latest_commit}\n\n` +
          `Force scan anyway?`
        );
        if (!confirmed) { addToast("Scan cancelled.", "info"); return; }

        force = true;
      } else if (eligibility.has_new_commits) {
        addToast(`${eligibility.new_commits_count} new commit(s) — scanning…`, "success");
      }

      setActiveScanRepo(repoKey);
      setActiveScanId(await submitScan(
        `${API_BASE_URL}/api/scanning/repos/${owner}/${repo.name}/scan?branch=main${force ? "&force=true" : ""}`
      ));

    } catch (err: any) {
      addToast(err.message || "Failed to initiate scan", "error");
      setActiveScanRepo(null);
    } finally {
      startingScan.current = false;
    }
  };

  if (activeScanId && activeScanRepo && !scanResult) {
    return (
      <>
        <Toasts toasts={toasts} removeToast={removeToast} />
        <ScanProgress
          scanId={activeScanId}
          repoName={activeScanRepo.split("/")[1] || activeScanRepo}
          onComplete={(r) => { setScanResult(r); setActiveScanId(null); setActiveScanRepo(null); }}
        />
      </>
    );
  }

  if (scanResult) {
    return (
      <>
        <Toasts toasts={toasts} removeToast={removeToast} />
        <ScanResultsModal result={scanResult} onClose={() => setScanResult(null)} />
      </>
    );
  }

  return (
    <div className="min-h-screen bg-[#050606] font-sans text-white selection:bg-cyan-200/20">
      <Toasts toasts={toasts} removeToast={removeToast} />

      <header className="sticky top-0 z-20 border-b border-white/10 bg-[#050606]/90 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between px-6 sm:px-8 lg:px-10">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-xl border border-cyan-200/20 bg-cyan-200/[0.08] text-cyan-100">
              <Icons.Shield />
            </div>
            <span className="font-display text-sm font-semibold tracking-[-0.03em]">ReVAMP</span>
          </div>
          {profile && (
            <div className="flex items-center gap-2.5 pl-5 border-l border-zinc-800">
              <p className="hidden text-xs font-medium text-white/50 sm:block">{profile.name || profile.login}</p>
              <img src={profile.avatar_url} alt="" className="h-8 w-8 rounded-full ring-1 ring-white/15" />
            </div>
          )}
        </div>
      </header>

      <main className="mx-auto max-w-[1440px] px-6 py-10 sm:px-8 lg:px-10 lg:py-12">
        {error === "auth" ? (
          <div className="flex flex-col items-center justify-center py-20 text-center">
            <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-white/45">
              <Icons.Github />
            </div>
            <h2 className="mb-2 font-display text-2xl font-medium tracking-[-0.04em]">Connect to GitHub</h2>
            <p className="mb-7 max-w-sm text-sm leading-6 text-white/45">Authorize GitHub to access your repositories and start scanning.</p>
            <button
              onClick={() => window.location.href = `${API_BASE_URL}/auth/github/login?redirect_to=/repositories`}
              className="rounded-full bg-white px-6 py-2.5 text-sm font-semibold text-black transition-colors hover:bg-cyan-100"
            >
              Authorize GitHub
            </button>
          </div>
        ) : (
          <>
            {/* ── Page header ── */}
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4 mb-7">
              <div>
                <h1 className="font-display text-3xl font-medium tracking-[-0.055em] text-white sm:text-4xl">Repositories</h1>
                <p className="mt-3 text-sm leading-6 text-white/45">Scan your codebases for vulnerabilities.</p>
              </div>
              <div className="flex items-center gap-3">
                {/* Search — only when repos are loaded */}
                {reposLoaded && (
                  <div className="relative group w-full md:w-72">
                    <div className="absolute left-3 top-1/2 -translate-y-1/2 text-zinc-600 group-focus-within:text-indigo-400 transition-colors">
                      <Icons.Search />
                    </div>
                    <input
                      type="text"
                      placeholder="Search repositories…"
                      value={query}
                      onChange={e => setQuery(e.target.value)}
                      className="w-full rounded-full border border-white/10 bg-white/[0.035] py-2 pl-10 pr-4 text-sm text-white/80 transition-all placeholder:text-white/25 focus:border-cyan-200/35 focus:outline-none focus:ring-2 focus:ring-cyan-200/10"
                    />
                  </div>
                )}

                {/* Import button */}
                <button
                  onClick={loadRepos}
                  disabled={reposLoading}
                  className={`flex-shrink-0 flex items-center gap-2.5 px-4 py-2 rounded-xl text-sm font-semibold transition-all duration-200 border shadow-lg active:scale-[0.97] ${
                    reposLoading
                      ? "cursor-not-allowed border-white/10 bg-white/[0.05] text-white/30"
                      : reposLoaded
                      ? "border-white/10 bg-white/[0.035] text-white/65 hover:border-white/20 hover:bg-white/[0.08] hover:text-white"
                      : "border-transparent bg-white text-black hover:bg-cyan-100"
                  }`}
                >
                  {reposLoading ? (
                    <>
                      {/* Spinner */}
                      <svg className="w-4 h-4 animate-spin text-zinc-500" viewBox="0 0 24 24" fill="none">
                        <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3"/>
                        <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"/>
                      </svg>
                      <span>Importing…</span>
                    </>
                  ) : (
                    <>
                      {/* GitHub logo */}
                      <svg className="w-4 h-4" viewBox="0 0 24 24" fill="currentColor">
                        <path d="M12 0c-6.626 0-12 5.373-12 12 0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23.957-.266 1.983-.399 3.003-.404 1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576 4.765-1.589 8.199-6.086 8.199-11.386 0-6.627-5.373-12-12-12z"/>
                      </svg>
                      <span>{reposLoaded ? "Refresh Repositories" : "Import from GitHub"}</span>
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* ── Empty state — before any import ── */}
            {!reposLoaded && !reposLoading && (
              <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-white/15 py-28">
                <div className="mb-5 flex h-14 w-14 items-center justify-center rounded-2xl border border-white/10 bg-white/[0.04] text-white/35">
                  <svg viewBox="0 0 24 24" fill="currentColor" className="w-7 h-7">
                    <path d="M12 0c-6.626 0-12 5.373-12 12 0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23.957-.266 1.983-.399 3.003-.404 1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576 4.765-1.589 8.199-6.086 8.199-11.386 0-6.627-5.373-12-12-12z"/>
                  </svg>
                </div>
                <h3 className="mb-1.5 text-sm font-medium text-white/75">No repositories loaded</h3>
                <p className="max-w-xs text-center text-xs leading-relaxed text-white/35">
                  Click <span className="font-medium text-white/60">Import from GitHub</span> to load your repositories and start scanning for vulnerabilities.
                </p>
              </div>
            )}

            {/* ── Loading skeletons ── */}
            {reposLoading && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                {[1,2,3,4,5,6].map(i => (
                  <div key={i} className="h-36 animate-pulse rounded-2xl border border-white/10 bg-white/[0.04]" />
                ))}
              </div>
            )}

            {/* ── Repos grid ── */}
            {reposLoaded && !reposLoading && (
              filteredRepos.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-white/15 py-20 text-center">
                  <p className="text-sm text-white/35">No repositories found{query ? ` for "${query}"` : "."}</p>
                </div>
              ) : (
                <>
                  <p className="mb-5 font-mono text-[10px] font-medium uppercase tracking-[0.18em] text-white/30">{filteredRepos.length} repositories</p>
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {filteredRepos.map(repo => {
                      const owner = repo.owner?.login || repo.full_name?.split("/")[0] || "";
                      const repoKey = `${owner}/${repo.name}`;
                      return (
                        <RepoCard
                          key={repo.id}
                          repo={repo}
                          scanning={activeScanRepo === repoKey}
                          onScanStart={() => handleScanStart(repo)}
                        />
                      );
                    })}
                  </div>
                </>
              )
            )}
          </>
        )}
      </main>
    </div>
  );
}
