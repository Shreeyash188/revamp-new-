"""Phase 10.1. Explicit synthetic trials only. Never send project content."""
import argparse
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from time import monotonic

import httpx
from dotenv import dotenv_values

from ..verification import apply_edits
from . import provider_trial as trial

BASES = {
    "FreeModel": "https://freemodel.in/v1",
    "XKiro": "https://api.xkiro.com/v1",
    "CodeCraft": "https://codecraftapi.com/v1",
    "Refuseless": "https://api.refuseless.com/v1",
    "Vyce": "https://vyceai.com/v1",
    "InferX": "https://model.inferx.net/v1",
    "Apinex": trial.pipeline.APINEX_BASE_URL,
    "Groq": trial.pipeline.GROQ_BASE_URL,
    "Gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "Kitani": "https://api.kitani.ai/v1",
    "OpenRouter": trial.OPENROUTER,
    "Inferway": trial.GUEST,
    "HuggingFace": "https://router.huggingface.co/v1",
    **trial.ENDPOINTS,
}


def inventory(text):
    env = dotenv_values(stream=StringIO(text), interpolate=False)
    keys = {}
    for name, base in BASES.items():
        prefix = name.upper()
        if env.get(prefix + "_BASE_URL", base).rstrip("/") == base:
            keys[name] = env.get(prefix + "_API_KEY")
    block = None
    for line in text.splitlines():
        match = re.fullmatch(r"\s*(#?)\s*(AI_FIX_BASE_URL|AI_FIX_API_KEY)\s*=\s*(\S+)\s*(?:#.*)?", line)
        if not match:
            continue
        comment, field, value = match.groups()
        value = value.strip("\"'")
        if field.endswith("BASE_URL"):
            block = (comment, value.rstrip("/"))
        elif block:
            for name in ("FreeModel", "XKiro", "CodeCraft", "Refuseless"):
                if block == (comment, BASES[name]):
                    keys[name] = value
            block = None
    keys["Inferway"] = None  # Use the configured guest profile.
    return keys


def headers(key):
    return {"Authorization": "Bearer " + key} if key else {}


def catalog(name, key):
    if not key and name != "Inferway":
        return name, "missing", []
    try:
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            r = client.get(BASES[name] + "/models", headers=headers(key))
            if r.status_code != 200:
                return name, str(r.status_code), []
            return name, "ok", [x for x in r.json()["data"] if isinstance(x, dict) and isinstance(x.get("id"), str)]
    except (httpx.HTTPError, KeyError, ValueError, TypeError, UnicodeError) as exc:
        return name, type(exc).__name__, []

# Environment model names plus pinned project candidates for key-only services.
ROUTES = {
    "CodeCraft": ["claude-sonnet-5"],
    "ZRO": ["deepseek-v4.1-flash", "deepseek-v4-flash-0731"],
    "Vyce": ["glm-5.3-flash", "deepseek-v4.1", "deepseek-v4-flash", "gpt-6-luna", "agnes-3.0-flash"],
    "Groq": ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b"],
    "Apinex": ["free/deepseek-v4.1-flash", "free/deepseek-v4.1-flash-1214", "free/glm-5.3-flash",
               "free/claude-sonnet-4.6", "free/claude-opus-4.6", "free/deepseek-v4-pro-0813"],
    "Inferway": [trial.MODELS["INFERWAY"]],
    "Gemini": ["gemini-3.1-flash-lite"],
    "FreeModel": ["claude-haiku-5.5", "glm-5.3-flash", "deepseek-v4.1-flash-1017",
                  "gpt-6.2-astra", "gpt-6-luna", "grok-4.7"],
    "XKiro": ["qwen/qwen3-coder-plus:free", "qwen/qwen3.8-max:free", "mistralai/codestral-2508",
              "mistralai/devstral-medium", "meituan/longcat-2.0"],
    "Refuseless": ["deepseek-v4.1-flash-fast"],
    "OpenRouter": [trial.MODELS["PARTICLE"], trial.MODELS["OPENROUTER"], "qwen/qwen3.6-plus:free",
                   "recursive/flint-v1.1:free", "nvidia/nemotron-3.5-super-vl:free"],
    "Kitani": ["qwen/qwen4-35b-a3b-abliterated", "qwen/qwen4-35b-a3b", "qwen/qwen4-35b-a3b-uncensored",
               "qwen/qwen3.8-27b-uncensored", "openai/gpt-oss-20b", "google/gemma-4-e2b-it",
               "z-ai/glm-5.3-flash-uncensored", "kitani/clover-2", "openuncensored/deepseek-v4.1-flash-1214-uncensored"],
    "HuggingFace": ["openai/gpt-oss-120b", "nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-BF16"],
    "NVIDIA": [trial.pipeline.NVIDIA_PRIMARY_MODEL, trial.MODELS["NVIDIA"], trial.MODELS["NVIDIA_OSS"]],
    "SANDBASE": [trial.MODELS["SANDBASE"], "deepseek/deepseek-v4.1-flash-1214:free"],
    "NUMES": [trial.MODELS["NUMES"]],
    "TOKENROUTER": [trial.MODELS["TOKENROUTER"]],
}

# Category, task, original and reference. Only the middle two fields enter prompts.
CASES = [
    ("session", "Java set idle timeout to 15 minutes", "session.setMaxInactiveInterval(-1);", "session.setMaxInactiveInterval(900);"),
    ("html", "JS render as plain text with textContent", "panel.innerHTML = title;", "panel.textContent = title;"),
    ("sql", "Python sqlite bind uid as singleton tuple with ? placeholder", 'cur.execute("SELECT name FROM users WHERE id=%s" % uid)', 'cur.execute("SELECT name FROM users WHERE id=?", (uid,))'),
    ("crypto", "Python replace MD5 checksum with SHA-256", "return hashlib.md5(data).digest()", "return hashlib.sha256(data).digest()"),
    ("config", "Disable debug only", "app.run(debug=True, port=8000)", "app.run(debug=False, port=8000)"),
    ("session", "Java require secure cookie", "cookie.setSecure(false);", "cookie.setSecure(true);"),
    ("html", "Python escape name using html.escape", 'return "<b>" + name + "</b>"', 'return "<b>" + html.escape(name) + "</b>"'),
    ("command", "Python use argv list and explicit shell=False", 'subprocess.run("stat " + path, shell=True)', 'subprocess.run(["stat", path], shell=False)'),
    ("auth", "Require BOTH Python conditions", "return active or authorized", "return active and authorized"),
    ("config", "Set JS Cache-Control to no-store using setHeader", 'res.removeHeader("Cache-Control");', 'res.setHeader("Cache-Control", "no-store");'),
    ("session", "Java mark HttpOnly", "c.setHttpOnly(false);", "c.setHttpOnly(true);"),
    ("crypto", "Java digest SHA-256", 'MessageDigest.getInstance("SHA-1");', 'MessageDigest.getInstance("SHA-256");'),
    ("path", "Python look up filename in approved mapping using brackets before joining", "return root / name", "return root / approved[name]"),
    ("auth", "TS cap attempts at five retain annotation", "const maxAttempts: number = Infinity;", "const maxAttempts: number = 5;"),
    ("config", "Python requests enable TLS verification explicitly", "requests.get(url, verify=False)", "requests.get(url, verify=True)"),
    ("sql", "Java bind id at JDBC index 1", "stmt.setInt(0, id);", "stmt.setInt(1, id);"),
    ("html", "Java encode label with Encode.forHtml", "out.print(label);", "out.print(Encode.forHtml(label));"),
    ("command", "Python subprocess use list with filename after --", 'subprocess.run("cat " + file)', 'subprocess.run(["cat", "--", file])'),
    ("auth", "Java require owner and loggedIn", "return owner || loggedIn;", "return owner && loggedIn;"),
    ("config", "Python use yaml.safe_load", "return yaml.load(body)", "return yaml.safe_load(body)"),
    ("session", "Set JS sameSite to strict lower case", 'opts.sameSite = "none";', 'opts.sameSite = "strict";'),
    ("html", "JS use createTextNode instead of createElement", "const node = document.createElement(input);", "const node = document.createTextNode(input);"),
    ("path", "Java use trusted mapping allowed.get(key) as resolve argument", "return base.resolve(key);", "return base.resolve(allowed.get(key));"),
    ("crypto", "Python use secrets.token_hex with 32 bytes", "return str(random.random())", "return secrets.token_hex(32)"),
    ("config", "Spring expose only health", "management.endpoints.web.exposure.include=*", "management.endpoints.web.exposure.include=health"),
    ("session", "Python require secure session cookie", 'app.config["SESSION_COOKIE_SECURE"] = False', 'app.config["SESSION_COOKIE_SECURE"] = True'),
    ("html", "Python set autoescape explicitly True", "env = Environment(autoescape=False)", "env = Environment(autoescape=True)"),
    ("sql", "Python bind name with SQLite ? and singleton tuple", 'db.execute("DELETE FROM items WHERE name=" + name)', 'db.execute("DELETE FROM items WHERE name=?", (name,))'),
    ("crypto", "Python use hmac.compare_digest with same order", "return actual == expected", "return hmac.compare_digest(actual, expected)"),
    ("auth", "JS use strict equality", "return user.id == owner.id;", "return user.id === owner.id;"),
]

def score(case, edit):
    if not isinstance(edit, dict) or set(edit) != {"search", "replace"} or not all(
            isinstance(v, str) and len(v) <= 800 for v in edit.values()):
        return "invalid"
    candidate, error = apply_edits(case[2], [edit], file_path="synthetic.txt")
    if error:
        return "unmatched"
    return "match" if candidate == case[3] else "different"


def payload(model, batch):
    messages = [{"role":"system", "content":'Return only JSON {"edits":[{"search":"exact original line","replace":"corrected line"}]}. One edit per task in order. No explanations or imports. Preserve formatting and quotes. Use double quotes for new strings.'},
                {"role":"user","content":json.dumps([c[1:3] for c in batch])}]
    if len(json.dumps(messages).encode()) > 1500:
        raise ValueError("input cap")
    return dict(model=model, messages=messages, temperature=0, max_tokens=1024)


def evaluate(client, name, model, key):
    if model not in ROUTES.get(name, []):
        raise ValueError("unlisted model")
    row = dict(provider=name, model=model, status="complete", outcomes=[], times=[], cost=None)
    costs = []
    for offset in range(0, len(CASES), 5):
        batch = CASES[offset:offset+5]
        body = payload(model, batch)
        if name == "Apinex":
            body["thinking"] = {"type": "disabled"}
        if name == "Inferway":
            body["reasoning_effort"] = "none"
        start = monotonic()
        try:
            response = client.post(BASES[name]+"/chat/completions", headers=headers(key), json=body,
                                   follow_redirects=False, timeout=35)
            if response.status_code != 200:
                row["status"] = "http_" + str(response.status_code)
                break
            raw = response.json()
            cost = (raw.get("usage") or {}).get("cost")
            if type(cost) in (float,int) and math.isfinite(cost) and cost >= 0:
                costs.append(cost)
            choice = raw["choices"][0]
            text = choice["message"]["content"]
            parsed = trial.pipeline._extract_json_object(text) if isinstance(text,str) and len(text)<=16000 else None
            edits = parsed.get("edits") if isinstance(parsed,dict) else None
            if choice.get("finish_reason") == "length" or not isinstance(edits,list) or len(edits)!=len(batch):
                row["outcomes"].extend(["invalid"]*len(batch))
            else:
                row["outcomes"].extend(score(c,e) for c,e in zip(batch,edits))
        except httpx.HTTPError as exc:
            row["status"] = type(exc).__name__
            break
        except (TypeError, IndexError, KeyError, ValueError, AttributeError, RecursionError):
            row["status"] = "invalid_envelope"
            break
        finally:
            row["times"].append(round(monotonic()-start,3))
    if len(costs)==len(row["times"]):
        row["cost"] = sum(costs)
    return row


def run_provider(name, key, folder):
    _, status, items = catalog(name, key)
    listed = {i["id"].removeprefix("models/") for i in items}
    with httpx.Client(trust_env=False, follow_redirects=False) as client:
        for index, model in enumerate(ROUTES[name]):
            dest = folder / f"{name}-{index}.json"
            if dest.exists():
                continue
            if model not in listed:
                row = dict(provider=name, model=model, status="not_listed" if status=="ok" else "catalog_"+status,
                           outcomes=[], times=[], cost=None)
            else:
                row = evaluate(client,name,model,key)
            dest.write_text(json.dumps(row,indent=2),encoding="utf-8")
            print(name,model,row["status"],row["outcomes"].count("match"),flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--provider", choices=ROUTES, action="append", required=True)
    args = parser.parse_args()
    selected = list(dict.fromkeys(args.provider))
    if not args.live:
        print({n: ROUTES[n] for n in selected})
    else:
        folder = Path(__file__).parent/"phase101-runs"
        folder.mkdir(exist_ok=True)
        keys = inventory(Path(".env").read_text(encoding="utf-8-sig"))
        with ThreadPoolExecutor(max_workers=6) as pool:
            list(pool.map(lambda n: run_provider(n,keys.get(n),folder),selected))

