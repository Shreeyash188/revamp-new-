"""Rule -> CWE -> secure-fix guidance.

Gives the model a short, canonical, language-agnostic description of the
secure pattern for the finding's CWE, which improves patch quality and steers
it away from "fixes" that weaken security. Pure data + lookup; no model calls.
"""
from __future__ import annotations

import os
import re
from typing import List, Optional, Tuple

from .knowledge import project, registry

# CWE -> short secure-fix template
CWE_FIX_TEMPLATES = {
    "CWE-20": "Validate input type, length, range and allowed values before use.",
    "CWE-116": "Encode data for its final output context using the existing encoder.",
    "CWE-89": (
        "SQL injection: never build queries by string concatenation/formatting. "
        "Use parameterized queries (placeholders) and pass values separately, "
        "or use the ORM's parameter binding."
    ),
    "CWE-78": (
        "OS command injection: avoid the shell. Pass an argument list to "
        "subprocess without shell=True; validate/allow-list any user input; "
        "prefer dedicated APIs over shelling out."
    ),
    "CWE-95": (
        "Code injection: never pass untrusted data to eval()/exec(). Replace "
        "with explicit parsing, a safe interpreter, or a lookup table."
    ),
    "CWE-94": (
        "Code injection: replace dynamic code construction with validated, "
        "explicit logic and allow-listed inputs."
    ),
    "CWE-79": (
        "XSS: never assign untrusted data to innerHTML/dangerouslySetInnerHTML "
        "or document.write. Use textContent / framework escaping, or sanitize "
        "with a vetted library."
    ),
    "CWE-22": (
        "Path traversal: resolve the path, canonicalize it, and verify it stays "
        "inside the intended base directory; reject '..' and absolute paths; "
        "prefer an allow-list of filenames."
    ),
    "CWE-798": (
        "Hardcoded credentials: remove the secret from source and read it from "
        "the environment or a secret manager. Do not commit a placeholder that "
        "looks like a real secret."
    ),
    "CWE-259": (
        "Hardcoded password: load from environment/secret store; keep it out of "
        "source and logs."
    ),
    "CWE-321": (
        "Hardcoded key: load the key from a secret manager / environment; never "
        "embed it in source."
    ),
    "CWE-328": (
        "Weak hash: use a strong algorithm (SHA-256+ for integrity; bcrypt/"
        "argon2/scrypt for passwords). Do not use MD5/SHA-1 for security."
    ),
    "CWE-327": (
        "Weak crypto: use a modern, vetted algorithm and library default; do "
        "not roll your own."
    ),
    "CWE-338": (
        "Weak randomness: use a cryptographically secure RNG (secrets/os.urandom "
        "in Python, crypto.getRandomValues in JS) for tokens and secrets."
    ),
    "CWE-330": (
        "Insufficient randomness: use a CSPRNG for anything security-sensitive."
    ),
    "CWE-502": (
        "Insecure deserialization: do not deserialize untrusted data with "
        "pickle/yaml.load/etc. Use a safe format (JSON) and/or a restricted "
        "loader/allow-list."
    ),
    "CWE-611": (
        "XXE: disable external entity resolution in the XML parser."
    ),
    "CWE-918": (
        "SSRF: validate/allow-list destinations; block internal/link-local "
        "addresses; do not fetch arbitrary user-supplied URLs."
    ),
    "CWE-352": (
        "CSRF: require an anti-CSRF token and/or SameSite cookies; verify Origin."
    ),
    "CWE-942": (
        "Permissive CORS: restrict allowed origins to a known allow-list; never "
        "reflect arbitrary origins with credentials."
    ),
    "CWE-489": (
        "Active debug code: take the debug statement out and put a safe "
        "replacement in its place (a logging call that does not leak internals, "
        "or a non-production flag). Never leave a deletion-only change."
    ),
    "CWE-532": (
        "Information exposure via logs: do not log secrets/PII - log a redacted "
        "value instead of only deleting the statement."
    ),
    "CWE-200": (
        "Information exposure: avoid returning/forwarding sensitive data or "
        "verbose errors to untrusted callers."
    ),
    "CWE-863": (
        "Broken authorization: enforce an explicit ownership/permission check on "
        "the acting user before accessing the resource."
    ),
    "CWE-862": (
        "Missing authorization: require and verify authentication/authorization "
        "for the operation."
    ),
}

for alias, primary in {"CWE-23": "CWE-22", "CWE-36": "CWE-22", "CWE-73": "CWE-22",
                       "CWE-1284": "CWE-20", "CWE-1285": "CWE-20"}.items():
    CWE_FIX_TEMPLATES[alias] = CWE_FIX_TEMPLATES[primary]

# Rule-id / type keyword -> CWE (used when the finding has no CWE list)
_KEYWORD_CWE = [
    ("input-validation", "CWE-20"),
    ("sql", "CWE-89"),
    ("sqli", "CWE-89"),
    ("command", "CWE-78"),
    ("os-command", "CWE-78"),
    ("code-injection", "CWE-95"),
    ("eval", "CWE-95"),
    ("deserial", "CWE-502"),
    ("pickle", "CWE-502"),
    ("yaml", "CWE-502"),
    ("path-traversal", "CWE-22"),
    ("traversal", "CWE-22"),
    ("xss", "CWE-79"),
    ("cross-site-scripting", "CWE-79"),
    ("innerhtml", "CWE-79"),
    ("hardcoded-password", "CWE-259"),
    ("hardcoded-secret", "CWE-798"),
    ("hardcoded", "CWE-798"),
    ("secret", "CWE-798"),
    ("weak-crypto", "CWE-328"),
    ("weak-hash", "CWE-328"),
    ("insecure-random", "CWE-338"),
    ("ssrf", "CWE-918"),
    ("xxe", "CWE-611"),
    ("csrf", "CWE-352"),
    ("debug", "CWE-489"),
    ("console", "CWE-532"),
]


def _normalize_cwe(value: str) -> str:
    # Semgrep often stores a description after the numeric ID.
    match = re.match(r"^(?:CWE[\s_-]*)?(\d{1,6})(?=$|[\s:;-])", str(value).strip(), re.I)
    return f"CWE-{int(match[1])}" if match else ""


def lookup(rule_id: str = "", cwe_list: Optional[List[str]] = None,
           vulnerability_type: str = "", *, language="", framework="", version=None,
           java_version=None) -> Tuple[str, str]:
    """Preserve the original tuple API and prefer explicit classifications."""
    values = [cwe_list] if isinstance(cwe_list, (str, int)) else (cwe_list or [])
    explicit = [code for value in values if (code := _normalize_cwe(value))]
    cwe = next((code for code in explicit if code in CWE_FIX_TEMPLATES), "")
    if not cwe and explicit:
        return explicit[0], ""
    if not cwe:
        haystack = f"{rule_id} {vulnerability_type}".lower()
        cwe = next((code for word, code in _KEYWORD_CWE if word in haystack), "")
    record = registry.select(cwe, language, framework, version, java_version)
    return cwe, record.render() if record else CWE_FIX_TEMPLATES.get(cwe, "")


_PATH_APIS = {
    "java": "Use existing java.nio.file.Path APIs with real-path containment.",
    "python": "Use existing pathlib APIs with resolved Path containment.",
    "javascript": "Use installed runtime filesystem APIs. Check path.relative and account for links.",
    "typescript": "Use installed runtime filesystem APIs. Check path.relative and account for links.",
}


def language_template(cwe, language, fallback):
    """Give the generator an invariant without assuming framework or dependency availability."""
    if cwe in {"CWE-22", "CWE-23", "CWE-36", "CWE-73"} and language in _PATH_APIS:
        return ("Keep the existing trusted root and filename contract. Enforce component-aware containment at the "
                "actual file operation. For reads validate the real target. For new writes validate the real parent "
                "and avoid following attacker-controlled links. A string prefix check alone is insufficient. "
                + _PATH_APIS[language])
    if language == "java" and cwe == "CWE-502":
        return ("Keep untrusted input away from ObjectInputStream. Bind to a fixed data type using an existing "
                "typed parser with input limits. Request developer review if clients need a format migration.")
    if language == "java" and cwe == "CWE-89":
        return ("Keep SQL syntax constant. Use existing parameter binding, such as JDBC PreparedStatement "
                "with typed setters, and preserve parameter order, transactions and result handling.")
    return fallback


def guidance_for(cwe, language, metadata, source, path, read):
    """Never use framework keywords in rule IDs or scanner messages as version evidence."""
    if (os.getenv("AI_FIX_FRAMEWORK_GUIDANCE", "1").lower() in {"0", "false", "off", "no"}
            or language != "java" or cwe not in registry.SUPPORTED_CWES):
        return None
    profile = project.profile(metadata, source, path, read)
    return registry.select(cwe, language, **profile) if profile else None


def confidence_from(checks: dict) -> str:
    """Derive a coarse confidence label from check results."""
    from .verification_policy import complete
    return "high" if complete(checks) else "low"
