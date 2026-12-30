"""Per-request redaction and exact destination policy for AI Fix."""
import os
import re
import secrets
from contextlib import contextmanager
from urllib.parse import urlsplit


class ProtectionError(RuntimeError):
    def __init__(self, category="masking"):
        self.category = category
        super().__init__("AI generation blocked by source protection")


@contextmanager
def protect():
    """Convert failures at a privacy boundary to a terminal, non-sensitive error."""
    try:
        yield
    except ProtectionError:
        raise
    except Exception:
        raise ProtectionError() from None


_DEFAULT_BASES = "https://freemodel.in/v1,https://api.groq.com/openai/v1"


def approved_base(base):
    """An explicit list replaces the defaults. Never infer approval from the requested URL."""
    allowed = {item.strip().rstrip("/") for item in
               os.getenv("AI_FIX_ALLOWED_BASE_URLS", _DEFAULT_BASES).split(",")}
    try:
        parsed = urlsplit(base)
        local = parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if (base in allowed and parsed.hostname and parsed.username is None
                and (parsed.scheme == "https" or (local and parsed.scheme == "http"))
                and re.fullmatch(r"[a-zA-Z0-9._:/\[\]-]+", base)
                and not {"..", "."}.intersection(parsed.path.split("/"))
                and parsed.port != 0):
            return base
    except (ValueError, TypeError):
        pass
    raise ProtectionError("destination")


def public_origin(base):
    try:
        parsed = urlsplit(approved_base(base))
        return f"{parsed.scheme}://{parsed.netloc}"
    except ProtectionError:
        return "blocked"


_MARKER = re.compile(r"__REVAMP_SECRET_|\*\*\*REDACTED\*\*\*", re.I)
_PLACEHOLDER = re.compile(r"__REVAMP_SECRET_[a-f0-9]{24}__")
_PEM = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----", re.S)
_PEM_EDGE = re.compile(r"-----(?:BEGIN|END) [A-Z0-9 ]*PRIVATE KEY-----")
_ASSIGN = re.compile(
    r"""(?ix)\b(?:[\w.-]{1,80}[_-])?(?:api[_-]?key|secret(?:[_-]?key)?|token|password|passwd|pwd|
        access[_-]?key|private[_-]?key|client[_-]?secret|auth[_-]?token|access[_-]?token|
        refresh[_-]?token|database[_-]?url|connection[_-]?string)\b["']?[ \t]*(?::=|:(?!:)|=(?![=>]))\s*
        (?:(?P<triple>["']{3})(?P<multiline>[\s\S]*?)(?P=triple)|"(?P<double>(?:\\.|[^"\\\n])*)"|'(?P<single>(?:\\.|[^'\\\n])*)'|
        `(?P<tick>[^`\n]*)`|(?P<bare>(?![({\[])[^\s,;"'`)}\]]+)|(?P<incomplete>["'`]))"""
)
_VALUE = re.compile(
    r"(?i)\b(?:bearer|basic)\s+(?P<auth>[A-Za-z0-9._~+/=-]+)"
    r"|\b[a-z][a-z0-9+.-]{0,24}://[^\s/:@]+:(?P<password>[^\s/@]+)@"
    r"|(?P<token>\b(?:(?:gh[pousr]|github_pat)_[\w-]{10,}|sk-[\w-]{12,}|"
    r"(?:AKIA|ASIA)[A-Z0-9]{16}|xox[baprs]-[\w-]{10,}|AIza[\w-]{32,}|"
    r"eyJ[\w-]+\.[\w-]+\.[\w-]+))"
)


def contains_marker(text):
    return bool(_MARKER.search(text))


# Quoted field split around a single variable. Account for the numbered
# source lines added by the prompt builder on subsequent masking passes.
_GAP = r"[ \t]*(?:\n(?:[ >]*\d+ \| )?[ \t]*)?"
_DYNAMIC = re.compile(r"\x27\x22" + _GAP + r"\+" + _GAP + r"[A-Za-z_$][\w$]*"
                      + _GAP + r"\+" + _GAP + r"\x22\x27")


def _dynamic_field(text, match):
    start = match.start("incomplete") if match.lastgroup == "incomplete" else match.start("single") - 1
    if not _DYNAMIC.match(text, start):
        return False
    prefix = text[text.rfind("\n", 0, match.start())+1:match.start()]
    return bool(re.search(r'"[^"\\]*$', prefix))


class Sanitizer:
    """Lives only in a single cascade. No reverse substitution into model output."""

    def __init__(self):
        self._markers = {}

    def _remember(self, value):
        if value and not _PLACEHOLDER.fullmatch(value) and value not in self._markers:
            if len(self._markers) >= 512:
                raise ProtectionError()
            self._markers[value] = f"__REVAMP_SECRET_{secrets.token_hex(12)}__"

    def clean(self, text):
        with protect():
            def mask_block(match):
                value = match.group()
                self._remember(value)
                for line in value.splitlines()[1:-1]:
                    self._remember(line.strip())
                return self._markers[value] + "\n" * value.count("\n")

            text = _PEM.sub(mask_block, text)
            if _PEM_EDGE.search(text):
                raise ProtectionError("unfinished_key")
            for pattern in (_ASSIGN, _VALUE):
                for match in pattern.finditer(text):
                    if match.lastgroup in {"incomplete", "single"} and _dynamic_field(text, match):
                        continue
                    if match.lastgroup == "incomplete":
                        raise ProtectionError("unfinished_value")
                    self._remember(match.group(match.lastgroup))
            if not self._markers:
                return text
            # Dynamic regexes would retain credentials in Python's global regex cache.
            # Select original spans only, never scan an inserted placeholder.
            spans = {m.start(): (m.end(), m.group()) for m in _PLACEHOLDER.finditer(text)}
            for value, marker in self._markers.items():
                offset = 0
                while (start := text.find(value, offset)) >= 0:
                    offset = start + len(value)
                    if len(value) < 4 and value.isalnum():
                        if ((start and text[start - 1].isalnum()) or
                                (offset < len(text) and text[offset].isalnum())):
                            continue
                    if start not in spans or spans[start][0] < offset:
                        spans[start] = (offset, marker + "\n" * value.count("\n"))
                    if len(spans) > 4096:
                        raise ProtectionError()
            output = []
            cursor = 0
            for start, (end, marker) in sorted(spans.items()):
                if start < cursor:
                    if end > cursor:
                        # Mask the union including the suffix unique to the second value.
                        output.append("\n" * text[cursor:end].count("\n"))
                        cursor = end
                    continue
                output.extend((text[cursor:start], marker))
                cursor = end
            output.append(text[cursor:])
            return "".join(output)

    def messages(self, messages):
        with protect():
            clean = []
            for item in messages:
                if set(item) != {"role", "content"} or item["role"] not in {"user", "system", "assistant"}:
                    raise ProtectionError()
                clean.append({"role": item["role"], "content": self.clean(item["content"])})
            # A later field can identify a value also present in an earlier field.
            for item in clean:
                item["content"] = self.clean(item["content"])
            return clean
