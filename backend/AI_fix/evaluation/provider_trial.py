"""Phase 2. Fixed synthetic inputs only. No application routing or repository input."""
import argparse
import json
import logging
import math
from time import monotonic

import httpx
from dotenv import dotenv_values

from ..providers.readiness import ENDPOINTS
from . import planning
from .. import pipeline
from ..prompts import schemas
from ..verification import apply_edits


# Explicit free destinations for this isolated trial. Never infer URLs from input.
MODELS = {
    "GROQ": "openai/gpt-oss-120b",
    "PARTICLE": pipeline.PARTICLE_FREE_MODEL,
    "APINEX": pipeline.APINEX_FREE_MODEL,
    "NVIDIA": "z-ai/glm-5.3-flash",
    "NVIDIA_OSS": "openai/gpt-oss-120b",
    "OPENROUTER": "z-ai/glm-5.3:free",
    "NUMES": "deepseek/deepseek-v4.1-flash:free",
    "SANDBASE": "deepseek/deepseek-v4.1-flash:free",
    "TOKENROUTER": "deepseek/deepseek-v4.1-flash-1214-free",
    "INFERWAY": "qwen/qwen4-35b-a3b-uncensored",
}
GUEST = "https://api.inferway.ai/v1"
OPENROUTER = "https://openrouter.ai/api/v1"
EDIT = ('Return only JSON {"edits":[{"search":"original text","replace":"new text"}]}. '
        'Replace just the return statement. Keep the signature and existing imports.')
SIMPLE = ("Synthetic JavaScript fixture. This feature is now always enabled. Return boolean true.\n"
          "function enabled() {\n    return false;\n}\n")
COMPLEX = ("Synthetic Python fixture. enabled0 must return a boolean that is true exactly when "
           "the current integer from value() is positive. Call the helper once.\n"
           "from .util import value\ndef enabled0():\n    return False and value()\n")


def paired_controls(ask):
    """Fixed application controls. Never execute generated text or send the oracle."""
    cases = [
        ("timeout", "held.java", "Set the session idle timeout to fifteen minutes.",
         "session.setMaxInactiveInterval(-1);", "session.setMaxInactiveInterval(900);"),
        ("cache", "held.js", "Set Cache-Control to no-store using setHeader, keeping double quotes.",
         'res.removeHeader("Cache-Control");', 'res.setHeader("Cache-Control", "no-store");'),
        ("attempts", "held.ts", "Limit attempts to five and keep the type annotation.",
         "const maxAttempts: number = Infinity;", "const maxAttempts: number = 5;"),
        ("boundary", "held.py", "Return true exactly when the integer returned by value() is positive. Call it once.",
         "from .util import value\ndef enabled0():\n    return False and value()\n", None),
    ]
    rows = {}
    for label, path, requirement, source, expected in cases:
        reply = ask(label, [
            {"role":"system","content":'Return JSON only {"edits":[{"search":"exact original","replace":"new text"}]}. Preserve formatting.'},
            {"role":"user","content":f"Synthetic {path}. {requirement}\n{source}"}])
        if reply is None:
            rows[label] = "unavailable"
            break
        try:
            edits, error = schemas.validate(pipeline._extract_json_object(reply), "fixture")
        except schemas.Review:
            rows[label] = "deferred"
            continue
        if error:
            rows[label] = "invalid"
            continue
        candidate, error = apply_edits(source, edits, path)
        if error:
            rows[label] = "unmatched"
            continue
        correct = planning.probe(candidate) == "pass" if expected is None else candidate == expected
        rows[label] = "correct" if correct else "different"
    return rows


def run(name, env, client, *, live=False, compare=False):
    if name not in MODELS:
        return {"status": "excluded"}
    model = MODELS[name]
    report = {"model": model, "status": "offline", "timings": {}}
    if not live:
        return report
    provider = "NVIDIA" if name == "NVIDIA_OSS" else name
    guest = provider == "INFERWAY"
    configured = (env.get(provider + "_BASE_URL") or "").rstrip("/")
    active = name in ("PARTICLE", "APINEX")
    allowed = {s.strip().rstrip("/") for s in (env.get("AI_FIX_ALLOWED_BASE_URLS") or "").split(",")}
    if provider == "GROQ":
        base = pipeline.GROQ_BASE_URL
        approved = compare and base in allowed and env.get("GROQ_MODEL") == model
    elif active:
        provider = "OPENROUTER" if name == "PARTICLE" else "APINEX"
        base = OPENROUTER if name == "PARTICLE" else pipeline.APINEX_BASE_URL
        approved = (base in [s.strip() for s in env.get("AI_FIX_ALLOWED_BASE_URLS","").split(",")]
                    and env.get("AI_FIX_PROVIDER") == "openrouter-particle"
                    and (name == "PARTICLE" or (env.get("AI_FIX_FALLBACK_REVIEWED") == "1"
                         and "apinex" in env.get("AI_FIX_FALLBACK_PROVIDER","").split(","))))
    elif provider == "OPENROUTER":
        base = OPENROUTER
        approved = base in (env.get("AI_FIX_ALLOWED_BASE_URLS") or "").split(",")
    else:
        base = GUEST if guest else ENDPOINTS[provider]
        approved = configured == base
    if compare and base not in allowed:
        approved = False
    key = None if guest else env.get(provider + "_API_KEY")
    if (not approved or
            (not guest and (not key or not key.isascii() or not key.isprintable() or " " in key))):
        report["status"] = "configuration"
        return report
    headers = {} if guest else {"Authorization": "Bearer " + key}
    costs = []

    def ask(stage, messages):
        payload = dict(model=model, messages=messages, max_tokens=1024, temperature=0)
        if active:
            payload["response_format"] = {"type":"json_object"}
            if name == "APINEX":
                payload["thinking"] = {"type":"disabled"}
        if guest:
            payload["reasoning_effort"] = "none"
        start = monotonic()
        try:
            response = client.post(base + "/chat/completions", headers=headers, json=payload,
                                   timeout=35, follow_redirects=False, auth=None)
            if response.status_code != 200:
                report["status"] = f"http_{response.status_code}"
                return None
            data = response.json()
            choice = data["choices"][0]
            cost = (data.get("usage") or {}).get("cost")
            if type(cost) in (float, int) and math.isfinite(cost) and cost >= 0:
                costs.append(cost)
            if (active or compare) and choice.get("finish_reason") not in ("stop","completed","end_turn","eos"):
                report["status"] = "incomplete"
                return None
            if choice.get("finish_reason") == "length":
                report["status"] = "truncated"
                return None
            content = choice["message"]["content"]
            if isinstance(content, str) and content.strip() and len(content) <= 16000:
                return content
            report["status"] = "empty_or_oversize"
        except httpx.TimeoutException:
            report["status"] = "timeout"
        except httpx.HTTPError:
            report["status"] = "transport"
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
            report["status"] = "invalid_response"
        finally:
            report["timings"][stage] = round(monotonic() - start, 2)
        return None

    if active or compare:
        rows = paired_controls(ask)
        if report["status"] == "offline":
            report["status"] = "complete"
        correct = list(rows.values()).count("correct")
        total = sum(costs) if len(costs) == len(rows) else None
        report["cases"] = rows
        report["approved"] = False
        report["metrics"] = dict(attempted=len(rows), responses=sum(v != "unavailable" for v in rows.values()),
            applicable=sum(v in ("correct","different") for v in rows.values()), correct=correct,
            seconds_per_correct=sum(report["timings"].values()) / correct if correct else None,
            reported_cost=total, cost_per_correct=total / correct if total is not None and correct else None)
        return report

    def score(stage, case, messages):
        reply = ask(stage, messages)
        if reply is None:
            return False
        result = planning.trial(case, patcher=lambda *_: reply)
        report[stage] = {k: result[k] for k in ("matches_fixture", "behavior", "source_status", "published")}
        return True

    def prompt(text):
        return [{"role": "system", "content": EDIT}, {"role": "user", "content": text}]

    if not score("simple", "js", prompt(SIMPLE)) or not score("direct", "exact", prompt(COMPLEX)):
        return report
    proposed = planning.planned_messages(prompt(COMPLEX), "cross_file", lambda msgs: ask("plan", msgs))
    if not proposed:
        if report["status"] == "offline":
            report["status"] = "invalid_plan"
        return report
    if score("planned", "exact", proposed):
        report["status"] = "complete"
    return report


if __name__ == "__main__":
    logging.disable(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Make up to four calls per selected provider")
    parser.add_argument("--provider", choices=MODELS, action="append")
    parser.add_argument("--compare", action="store_true", help="Use identical synthetic controls on explicitly selected routes")
    args = parser.parse_args()
    if args.compare and not args.provider:
        parser.error("--compare requires explicit --provider selections")
    env = dotenv_values(".env", interpolate=False) if args.live else {}
    with httpx.Client() as client:
        for provider in dict.fromkeys(args.provider or [n for n in MODELS if n not in ("PARTICLE","APINEX","GROQ")]):
            print(json.dumps({provider: run(provider, env, client, live=args.live, compare=args.compare)}), flush=True)
