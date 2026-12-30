import { useCallback, useState } from "react";
import { call, read, requestFix, type Progress } from "@/lib/aiFixApi";

export function useAIFixJob() {
  const [progress, setProgress] = useState<Progress>({ stage: "connecting" });
  const [cancelError, setCancelError] = useState("");
  const run = useCallback(async (body: string, key: string, retry: boolean, signal: AbortSignal) => {
    setCancelError("");
    return requestFix(body, key, retry, signal, import.meta.env.VITE_AI_FIX_JOBS !== "0", setProgress);
  }, []);

  const cancel = async () => {
    if (!progress.job_id) return;
    try {
      await read(await call("fix-jobs/" + encodeURIComponent(progress.job_id), undefined, undefined, true));
    } catch {
      setCancelError("Could not cancel. Please try again.");
    }
  };
  return { run, progress, cancel, cancelError };
}
