import hashlib
import json
import os

from .. import telemetry, verification_policy


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def identity(payload, prepared, external, image):
    user, finding, settings, source = prepared
    flags = {key: value for key, value in os.environ.items()
             if key.startswith("AI_FIX_CONTEXT_") or key in {
                 "AI_FIX_SEMGREP_MODE", "AI_FIX_BASELINE_CACHE",
                 "AI_FIX_FRAMEWORK_GUIDANCE", "AI_FIX_PROMPT_V2", "AI_FIX_ADAPTIVE_OUTPUT",
                 "AI_FIX_PLANNER", "AI_FIX_REVIEWER",
                 "AI_FIX_GENERATION_MODE", "AI_FIX_RETRY_POLICY", "AI_FIX_POLICY_VERSION", "AI_FIX_MAX_TOKENS",
                 "AI_FIX_SMART_ROUTING", "AI_FIX_TIMEOUT_RECOVERY",
                 "AI_FIX_LOCAL_REPAIRS", "AI_FIX_BUILD", "AI_FIX_WORKER_RUNTIME", "AI_FIX_TEMPERATURE", "AI_FIX_MAX_REPAIRS", "AI_FIX_ROUTING",
                 "AI_FIX_PROVIDER", "AI_FIX_ALLOWED_BASE_URLS", "AI_FIX_FALLBACK_PROVIDER", "AI_FIX_FALLBACK_REVIEWED", "AI_FIX_COORDINATED", "AI_FIX_PARALLEL_GENERATION", "GROQ_MODEL"}}
    return digest([verification_policy.POLICY_VERSION, user, payload.repo_owner, payload.repo_name, payload.scan_id, payload.finding_id,
                   finding, digest(source), settings.get("base_url"), settings.get("models"),
                   external, image, flags, telemetry.versions(external)])
