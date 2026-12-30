const scanStates = new Set(["queued", "cloning", "analyzing", "scanning", "scanning_semgrep",
  "scanning_codeql", "completed", "failed", "cancelled"]);

export function validScanReply(data: Record<string, unknown> | null, id: string, downloading: boolean) {
  if (!data || data.scan_id !== id || typeof data.status !== "string" || !scanStates.has(data.status))
    return false;
  return !downloading || (data.status === "completed" && Array.isArray(data.vulnerabilities) &&
    !!data.severity_summary && typeof data.severity_summary === "object" && !Array.isArray(data.severity_summary));
}

// Only retry reads. A lost POST response can mean a job is already running.
export async function scanRead(url: string) {
  for (let attempt = 0; ; attempt++) {
    try {
      const response = await fetch(url, { credentials: "include", signal: AbortSignal.timeout(15000) });
      if (attempt || ![408, 502, 503, 504].includes(response.status)) return response;
    } catch (error) {
      if (attempt || !(error instanceof TypeError ||
          error instanceof DOMException && error.name === "TimeoutError")) throw error;
    }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
}

export function scanRetryDelay(failures: number) {
  return failures >= 6 ? null : Math.min(1500 * 2 ** (failures - 1), 15000);
}

export async function submitScan(url: string): Promise<string> {
  const uncertain = "Scan confirmation lost. Check Scan History before starting another scan.";
  const response = await fetch(url, {
    method: "POST", credentials: "include", signal: AbortSignal.timeout(30000),
    headers: { "Content-Type": "application/json" },
  }).catch(() => { throw new Error(uncertain); });
  const data = await response.json().catch(() => null);
  if (!response.ok) throw new Error(data?.detail || uncertain);
  if (typeof data?.scan_id !== "string" || !data.scan_id.trim()) throw new Error(uncertain);
  return data.scan_id;
}
