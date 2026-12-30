"""Translate alternative patch formats to edits against the pinned source."""
import json
from pathlib import PurePosixPath
import re
import tomllib

from .. import privacy
from ..context.builder import _units
from ..context.project import safe_path
from ..guardrails import make_diff, validate_patch
from ..prompts import schemas
from ..verification import FindingRef, apply_edits, check_no_new_findings, check_syntax, detect_language


def require(condition):
    if not condition:
        raise ValueError("Invalid patch")


def raw_diff(raw):
    if not isinstance(raw, str):
        return None
    text = raw.replace("\r\n", "\n")
    wrapper = re.fullmatch(r"```(?:diff|patch)\n(.*\n)```\s*", text, re.S)
    if wrapper:
        text = wrapper[1]
    return {"diff": text} if text.startswith("--- a/") else None


def unified(text, source, path):
    """No shell, fuzz, file operations or model-selected destination."""
    require(isinstance(text, str) and len(text) <= 100_000)
    lines = text.replace("\r\n", "\n").split("\n")
    require(lines[:2] == ["--- a/" + path, "+++ b/" + path])
    if lines[-1] == "":
        lines.pop()
    original = source.splitlines(keepends=True)
    edits = []
    pos, previous_end, delta = 2, 0, 0
    while pos < len(lines):
        header = re.fullmatch(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@(?: .*)?", lines[pos])
        require(header)
        start, count, new_start, new_count = (int(n) for n in header.groups("1"))
        require(count and start > previous_end and start + count - 1 <= len(original))
        require(new_start == start + delta - int(new_count == 0))
        pos += 1
        before, after = [], []
        while pos < len(lines) and not lines[pos].startswith("@@"):
            row = lines[pos]
            require(row and row[0] in " +-")
            pos += 1
            missing = pos < len(lines) and lines[pos] == "\\ No newline at end of file"
            pos += int(missing)
            content = row[1:] + ("" if missing else "\n")
            if row[0] != "+":
                before.append(content)
            if row[0] != "-":
                after.append(content)
        require(len(before) == count and len(after) == new_count and before != after)
        require(before == original[start-1:start-1+count])
        require(all(line.endswith("\n") for line in after[:-1]))
        require(not after or after[-1].endswith("\n") or start-1+count == len(original))
        edits.append(dict(search="".join(before), replace="".join(after), anchor=start))
        previous_end = start + count - 1
        delta += new_count - count
    require(edits)
    return edits


def method_edit(spec, source, path, ref):
    require(isinstance(spec, dict) and set(spec) == {"name", "replace"})
    name, replacement = spec["name"], spec["replace"]
    require(isinstance(name, str) and isinstance(replacement, str))
    matches = [u for u in _units(source, path) if u.kind == "method" and name in u.names
               and u.start <= ref.start_line <= u.end and (ref.end_line or ref.start_line) <= u.end]
    require(len(matches) == 1)
    unit = matches[0]
    lines = source.split("\n")
    block = replacement.replace("\r\n", "\n").removesuffix("\n")
    updated = "\n".join(lines[:unit.start-1] + [block] + lines[unit.end:])
    require(any(u.kind == "method" and u.names == unit.names and u.owner == unit.owner
                and u.start == unit.start and u.end == unit.start + block.count("\n")
                for u in _units(updated, path)))
    return dict(search="\n".join(lines[unit.start-1:unit.end]), replace=block,
                anchor=unit.start, method=name)


def data_kind(path):
    if PurePosixPath(path).name in {"requirements.txt", "package.json"}:
        return "dependency"
    if path.endswith((".json", ".properties", ".toml")):
        return "setting"
    return None


def unique_object(pairs):
    require(len(dict(pairs)) == len(pairs))
    return dict(pairs)


def data_edit(spec, source, path, ref):
    """Accept only a single literal value change on the reported line."""
    require(isinstance(spec, dict))
    lines = source.split("\n")
    require(1 <= ref.start_line <= len(lines))
    line = lines[ref.start_line - 1]
    dependency = data_kind(path) == "dependency"
    require(set(spec) == ({"name", "version"} if dependency else {"key", "value"}))
    key = spec["name" if dependency else "key"]
    value = spec["version" if dependency else "value"]
    require(isinstance(key, str) and re.fullmatch(r"[@\w./-]+", key))
    require(not re.search(r"password|secret|token|credential|api[_-]?key", key, re.I))
    require(type(value) in (str, bool, int))
    if isinstance(value, str):
        require(re.fullmatch(r"[\w./-]{1,128}", value))
    name = re.escape(key)
    actuator = path.endswith(".properties") and key == "management.endpoints.web.exposure.include"
    if actuator:
        pattern = rf'(\s*{name}\s*[:=]\s*)(\*|[\w-]+(?:[ \t]*,[ \t]*[\w-]+)*)(\s*)'
    elif path.endswith(".json"):
        pattern = rf'(\s*"{name}"\s*:\s*)("[\w./-]+"|true|false|-?\d+)(\s*,?\s*)'
    elif path.endswith(".properties"):
        pattern = rf'(\s*{name}\s*[:=]\s*)("[\w./-]+"|[\w./-]+)(\s*)'
    elif dependency:
        pattern = rf"(\s*{name}==)([0-9.]+)(\s*)"
    else:
        pattern = rf'(\s*{name}\s*=\s*)("[\w./-]+"|[\w./-]+)(\s*)'
    match = re.fullmatch(pattern, line)
    require(match)
    old = match[2].strip('"')
    if actuator:
        endpoints = {part.strip() for part in old.split(",")}
        require(value == "health" and (old == "*" or ("health" in endpoints and len(endpoints) > 1)))
    if dependency:
        require(isinstance(value, str) and all(re.fullmatch(r"\d{1,8}\.\d{1,8}\.\d{1,8}", v)
                                               for v in (old, value)))
        require(tuple(map(int, value.split("."))) > tuple(map(int, old.split("."))))
        if path.endswith("requirements.txt"):
            canonical = lambda s: re.sub(r"[-_.]+", "-", s).lower()
            names = (re.match(r"\s*([a-zA-Z0-9_.-]+)", item) for item in lines)
            require(sum(1 for item in names if item and canonical(item[1]) == canonical(key)) == 1)
    if path.endswith(".properties") or path.endswith("requirements.txt"):
        require(sum(bool(re.match(rf"\s*{name}\s*[:=]", s)) for s in lines) == 1)
        require(ref.start_line == 1 or not lines[ref.start_line-2].endswith("\\"))
        literal = value if isinstance(value, str) else json.dumps(value)
    else:
        literal = json.dumps(value)
    changed = match[1] + literal + match[3]
    lines[ref.start_line-1] = changed
    updated = "\n".join(lines)
    if path.endswith(".json"):
        before, after = (json.loads(s, object_pairs_hook=unique_object) for s in (source, updated))
        if dependency:
            require(sum(isinstance(before.get(group), dict) and key in before[group]
                        for group in ("dependencies", "devDependencies", "peerDependencies",
                                      "optionalDependencies")) == 1)
            require(any(isinstance(before.get(group), dict) and before[group].get(key) == old
                        and after[group].get(key) == value for group in ("dependencies", "devDependencies")))
        else:
            require(type(json.loads(match[2])) is type(value))
    elif path.endswith(".toml"):
        require(tomllib.loads(source) != tomllib.loads(updated))
        require(type(json.loads(match[2])) is type(value))
    return dict(search=line, replace=changed, anchor=ref.start_line)


def lock_path(path):
    p = PurePosixPath(path)
    if p.name == "package.json" and safe_path(path):
        return str(p.with_name("package-lock.json"))


def dependency_detail(edit, spec, lock):
    old_major = int(re.findall(r"(\d+)\.\d+\.\d+", edit["search"])[-1])
    new_major = int(spec["version"].split(".")[0])
    risk = "Major version change. " if old_major != new_major else "Same major version. "
    if isinstance(lock, str) and len(lock) <= 500000:
        try:
            data = json.loads(lock, object_pairs_hook=unique_object)
            name = spec["name"]
            package = data.get("packages", {}).get("node_modules/" + name) or data.get("dependencies", {}).get(name)
            if package and isinstance(package.get("version"), str):
                risk += ("Lockfile mismatch. " if package["version"] != spec["version"]
                         else "Locked version matches. ")
        except (ValueError, RecursionError, AttributeError, TypeError):
            pass
    return risk + "Review compatibility and regenerate any lockfile."


def java_flow_guidance(path, ref, cwe, source):
    """Select a multi-line edit when the reported sink depends on earlier statements."""
    if not path.endswith(".java"):
        return ""
    rule = (ref.rule_id or "").lower()
    if "cookie-missing-samesite" in rule:
        return ("Set SameSite on the actual outgoing cookie. For Spring Web prefer org.springframework.http.ResponseCookie.from with sameSite, "
                "serializing exactly once using response.addHeader. Copy the original cookie getters "
                "including Max-Age, path, domain, HttpOnly and Secure. Preserve other cookies. "
                "Never concatenate untrusted headers, duplicate cookies or assume unsupported APIs. Do not repeat a rejected attribute-only change.")
    marked = "\n".join(source.splitlines()[max(0, ref.start_line - 1):ref.end_line or ref.start_line])
    if "tainted-session-from-http-request" in rule or "getSession().setAttribute(" in marked:
        return ("Never store a request-controlled identity or privilege in the session. Use the existing "
                "authenticated principal or server-side mapping. Do not cache passwords or credential headers. "
                "If a cached credential is derived from the request, preserve authentication behavior and use "
                "the project's trusted server-side state. Never invent sanitizeInput or wrap the same input. "
                "Keep masked lines untouched. Use separate exact edits for unmasked statements on either side. "
                "For preferences map allowed choices to "
                "fixed server values. Defer when the required source of authority is missing.")
    if "objectinputstream-deserialization" in rule:
        return ("Keep the original method signature, annotations, checked exceptions and return type. "
                "Use the existing safe decoder or an explicit project allowlist and resource limits "
                "before reading any object. Defer if the serialized types cannot be established.")
    if "use-of-md5" in rule:
        return ("Determine the digest purpose. For standalone integrity checks update generation and "
                "comparison together. Passwords require the existing password encoder and migration "
                "policy. Defer if compatibility with stored values cannot be established.")
    if "tainted-url-host" in rule or (cwe in {"CWE-352", "CWE-918", "CWE-347", ""}
            and re.search(r"\bjku\b|JwkProviderBuilder", marked, re.I)):
        return ("Use a trusted issuer configuration or an existing fixed JWKS endpoint. Never fetch a URL "
                "from a token header. Compare to configured values and use the trusted value itself. "
                "Keep signature verification. Defer if no trust anchor is available.")
    if cwe == "CWE-79" or "tainted-html" in rule or "xss" in rule:
        return ("Identify the output context first. For HTML text encode each untrusted value before "
                "concatenation or append, preserving trusted tags. Prefer org.owasp.encoder.Encode.forHtml "
                "when available. Never remove formatting or substitute get() for encoding. Use a project HTML sanitizer for rich markup. Do not double encode, invent "
                "helper classes or change feedback and success conditions. Cover every affected return branch.")
    if cwe == "CWE-89" or "tainted-sql" in rule or "sql-injection" in rule:
        return ("Edit the SQL declaration and execution together. Bind each data value with the right JDBC "
                "type, placeholder order and statement scope. For ORDER BY map accepted inputs to fixed "
                "column literals and reject unknown values. Never assign the original input back to a "
                "safe variable after a switch. Each branch must supply a distinct hardcoded identifier or "
                "complete constant query. Derive allowed names only from the existing schema or contract. "
                "Do not use ? for identifiers. Keep resource lifetime and result handling.")
    if cwe in {"CWE-22", "CWE-73", "CWE-23"} or "path-traversal" in rule or "tainted-file-path" in rule:
        library = ("The file already imports FilenameUtils. FilenameUtils.getName alone cannot prove containment. "
                   if re.search(r"(?m)^\s*import\s+org\.apache\.commons\.io\.FilenameUtils\s*;", source)
                   else "Use java.nio.file APIs with existing imports or fully qualified names. ")
        upload = ""
        if "getOriginalFilename(" in source or "MultipartFile" in source:
            upload = ("For uploads prefer a unique server-generated storage name in the trusted directory "
                      "when the contract permits it. Keep the submitted filename as metadata only. "
                      "Use one destination for transfer, streams and logging. Never construct a second File "
                      "from the submitted name, even for logging or validation. Do not delete or overwrite "
                      "an unrelated file. If the exact filename is required, preserve that contract or defer. ")
        return (upload + library + "For a single filename reject null, empty, dot segments, absolute paths and separators. Check "
                "real-path containment and symlinks before access. Use the validated path for EVERY operation "
                "including deletion, copying and logging. Preserve nested path contracts when required.")
    return ""


def pinned_target(source, path, ref, sanitizer):
    """Only allow a small, unmasked scanner span on the original snapshot."""
    first, last = ref.start_line, ref.end_line or ref.start_line
    if data_kind(path) or not 1 <= first <= last < first + 12:
        return None
    lines = source.split("\n")
    if last > len(lines):
        return None
    original = "\n".join(lines[first-1:last])
    if not original.strip() or len(original) > 2400:
        return None
    safe = sanitizer.clean(source).split("\n")
    if original != "\n".join(safe[first-1:last]) or privacy.contains_marker(original):
        return None
    before = lines[first-2].strip() if first > 1 else ""
    after = lines[last].strip() if last < len(lines) else ""
    return first, last, original, before, after


def span_edit(data, source, path, ref, sanitizer, visible):
    """Resolve a bounded repair against displayed lines of the original file."""
    if not isinstance(data, dict) or set(data) != {"span"}:
        return None
    span = data["span"]
    if not isinstance(span, dict) or set(span) != {"start", "end", "replace"}:
        return None
    first, last = span["start"], span["end"]
    if (type(first) is not int or type(last) is not int
            or not first <= ref.start_line <= (ref.end_line or ref.start_line) <= last):
        return None
    target = pinned_target(source, path, FindingRef(start_line=first, end_line=last), sanitizer)
    if target is None:
        return None
    return pinned_edit({"replacement":span["replace"]}, target, visible)


def pinned_edit(data, target, visible):
    """Turn a replacement-only reply into a normal anchored edit before validation."""
    if not target or not isinstance(data, dict) or set(data) != {"replacement"}:
        return data
    first, last, original, before, after = target
    block = data["replacement"]
    if not isinstance(block, str) or not block.strip() or not all(i in visible for i in range(first, last+1)):
        return None
    block = block.replace("\r\n", "\n").strip("\n")
    if "\r" in block or re.search(r"(?m)^\s*(?:>>\s*)?\d+\s*\|", block):
        return None
    if "\n" in block and ((len(before) > 3 and block.split("\n", 1)[0].strip() == before)
                          or (len(after) > 3 and block.rsplit("\n", 1)[-1].strip() == after)):
        return None
    indent = original[:len(original) - len(original.lstrip(" \t"))]
    if indent and not block.startswith((" ", "\t")):
        block = "\n".join(indent + line if line.strip() else "" for line in block.split("\n"))
    return {"edits": [{"anchor": first, "search": original, "replace": block}]}


def revise(data, previous):
    """Only a replacement can change. Searches and anchors stay server-owned."""
    if not previous or not isinstance(data, dict) or set(data) != {"revision"}:
        return None
    change = data["revision"]
    if not isinstance(change, dict) or set(change) != {"index", "replace"}:
        return None
    index = change["index"]
    if (type(index) is not int or not 1 <= index <= len(previous)
            or not isinstance(change["replace"], str)):
        return None
    edits = [dict(edit) for edit in previous]
    edits[index - 1]["replace"] = change["replace"]
    return {"edits": edits}


def scoped_edits(data, source, path, ref, sanitizer, visible):
    """Translate one explicit repeated Java call into independently checked anchors."""
    if (not isinstance(data, dict) or set(data) != {"edits"} or not path.endswith(".java")
            or not isinstance(data["edits"], list) or not 1 <= len(data["edits"]) <= 6):
        return data
    items = data["edits"]
    repeated = [item for item in items if isinstance(item, dict) and "replace_all" in item]
    if len(repeated) != 1:
        return data
    item = repeated[0]
    if set(item) != {"search", "replace", "replace_all"} or item["replace_all"] is not True:
        return data
    search, replacement = item["search"], item["replace"]
    if (not all(isinstance(s, str) and s.strip() and len(s) <= 512 and "\n" not in s and "\r" not in s
                and not privacy.contains_marker(s) for s in (search, replacement))
            or search == replacement or not 1 <= source.count(search) <= 8 or not visible):
        return data
    from ..context.tree_adapter import walk
    from ..verification import _new_ts_parser

    parser = _new_ts_parser(".java")
    if not parser:
        return data
    root = parser.parse(source.encode()).root_node
    if root.has_error:
        return data
    # Match the entire invocation. Text inside strings, comments, other
    # methods, hidden lines or longer identifiers must never be expanded.
    literal = search.encode()
    calls = [node for node in walk(root) if node.type == "method_invocation"
             and node.end_byte - node.start_byte == len(literal) and node.text == literal]
    if len(calls) != source.count(search):
        return data
    lines = source.split("\n")
    with privacy.protect():
        safe = sanitizer.clean(source).split("\n")
    anchors = []
    scope = None
    for call in calls:
        line = call.start_point[0] + 1
        if (line in anchors or line not in visible or line > len(safe)
                or safe[line-1] != lines[line-1] or lines[line-1].count(search) != 1):
            return data
        parent = call.parent
        while parent and parent.type not in {"method_declaration", "constructor_declaration", "lambda_expression"}:
            parent = parent.parent
        if (not parent or parent.type == "lambda_expression" or (scope is not None and parent != scope)
                or not parent.start_point[0] < ref.start_line <= (ref.end_line or ref.start_line) <= parent.end_point[0]+1):
            return data
        scope = parent
        anchors.append(line)
    expanded = []
    for part in items:
        if part is item:
            expanded.extend(dict(search=search, replace=replacement, anchor=n) for n in anchors)
        else:
            expanded.append(part)
    return {"edits": expanded}


_DISPLAY = re.compile(r"^>> +([1-9]\d{0,6}) \| ")


def recover_display(edits, source, ref, sanitizer, visible):
    """Recover copied finding markers only if the entire displayed block matches."""
    if not visible or not any(">>" in e["search"] for e in edits):
        return None
    lines = source.split("\n")
    with privacy.protect():
        safe = sanitizer.clean(source).split("\n")
    output = []
    changed = False
    for edit in edits:
        if re.search(r"(?m)^\s*(?:>>\s*)?\d+\s*\|", edit["replace"]):
            return None
        block = edit["search"].replace("\r\n", "\n").split("\n")
        first = None
        for i, line in enumerate(block):
            marker = _DISPLAY.match(line)
            if not marker:
                continue
            number = int(marker[1])
            if (not ref.start_line <= number <= (ref.end_line or ref.start_line)
                    or not line.startswith(f">> {number:5d} | ")
                    or (first is not None and first != number-i)):
                return None
            first = number-i
            block[i] = line[marker.end():]
        if first is None:
            output.append(edit)
            continue
        end = first + len(block) - 1
        if (first < 1 or end > len(lines) or len(block) > 80 or edit.get("anchor", first) != first
                or not all(n in visible for n in range(first, end+1))
                or block != lines[first-1:end] or block != safe[first-1:end]):
            return None
        output.append(dict(edit, search="\n".join(block), anchor=first))
        changed = True
    return output if changed else None


def normalize(data, source, path, ref, fingerprint):
    """Exclusive envelopes retain the common fingerprint and metadata checks."""
    # Only redundant labels on an otherwise exact edit are recoverable.
    # Never join incomplete values, drop a location, or reinterpret an abstention.
    if isinstance(data, dict) and not data_kind(path):
        if data.get("action") == "apply" and set(data) == {"action", "edits"}:
            edits = data["edits"]
            if (isinstance(edits, list) and len(edits) == 1 and isinstance(edits[0], dict)
                    and set(edits[0]) == {"search", "replace"}):
                search = edits[0]["search"]
                if (isinstance(search, str) and search.strip() and source.find(search) >= 0
                        and source.find(search) == source.rfind(search)):
                    data = {"edits": edits}
        if data.get("action") == "edit" and set(data) == {"action", "edits"}:
            data = {"edits": data["edits"]}
        if set(data) == {"edits"} and isinstance(data["edits"], list):
            items = data["edits"]
            if len(items) == 1 and isinstance(items[0], dict) and set(items[0]) == {"id","search","replace"}:
                label, search = items[0]["id"], items[0]["search"]
                if (isinstance(label, str) and re.fullmatch(r"[a-zA-Z]{1,48}", label)
                        and isinstance(search, str) and search.strip() and source.find(search) >= 0
                        and source.find(search) == source.rfind(search)):
                    data = {"edits": [dict(search=search, replace=items[0]["replace"])]}
            if items and all(isinstance(item, dict) and set(item) == {"id", "search", "replace"}
                             and item["id"] == f"edit_{i}" for i, item in enumerate(items, 1)):
                data = {"edits": [dict(search=item["search"], replace=item["replace"]) for item in items]}
    if not isinstance(data, dict) or "action" in data:
        return (*schemas.validate(data, fingerprint), "exact")
    kind = "exact"
    payload = dict(data)
    try:
        required = data_kind(path)
        if required:
            require(required in payload and "edits" not in payload)
            kind = required
            payload["edits"] = [data_edit(payload.pop(kind), source, path, ref)]
        elif "diff" in payload:
            kind = "unified_diff"
            require("edits" not in payload)
            payload["edits"] = unified(payload.pop("diff"), source, path)
        elif "method" in payload:
            kind = "method"
            require("edits" not in payload)
            payload["edits"] = [method_edit(payload.pop("method"), source, path, ref)]
        elif "companion" in payload:
            kind = "multi_file"
            payload.pop("companion")
        elif set(payload) == {"edits"}:
            parts = payload["edits"]
            if (isinstance(parts, list) and len(parts) == 2
                    and all(isinstance(part, dict) for part in parts)
                    and set(parts[0]) == {"search"} and set(parts[1]) == {"replace"}):
                search = parts[0]["search"]
                if (isinstance(search, str) and search.strip() and source.find(search) >= 0
                        and source.find(search) == source.rfind(search)):
                    payload["edits"] = [dict(parts[0], **parts[1])]
        return (*schemas.validate(payload, fingerprint), kind)
    except (ValueError, TypeError, RecursionError, AttributeError):
        return None, "Patch format or target does not match the scanned source", kind


def allowed_related(path, target):
    p = PurePosixPath(path)
    return (path != target and safe_path(path) and detect_language(path)
            and detect_language(path) == detect_language(target)
            and not any(part.lower() in {"test", "tests", "__tests__", "vendor", "fixtures"} for part in p.parts)
            and not re.search(r"(^test_|[._]test$|[._]spec$|Tests?$)", p.stem))


def companion(spec, target, sources, visible, sanitizer, remaining, *, primary, candidate, line):
    """Propose one atomic second-file edit, restricted to a displayed declaration."""
    require(isinstance(spec, dict) and set(spec) == {"path", "edits"})
    path = spec["path"]
    require(isinstance(path, str) and path in sources and path in visible and allowed_related(path, target))
    edits, error = schemas.validate({"edits": spec["edits"]}, "")
    require(not error and len(edits) == 1 and remaining > 0)
    edit = edits[0]
    original = sources[path]
    source = original.replace("\r\n", "\n")
    search = edit["search"]
    require(source.count(search) == 1 and not privacy.contains_marker(search + edit["replace"]))
    start = source.count("\n", 0, source.index(search)) + 1
    end = start + search.count("\n")
    require(set(range(start, end + 1)) <= visible[path])
    declaration = min((u for u in _units(source, path)
                       if u.kind in {"method", "field"} and u.start <= start <= end <= u.end),
                      key=lambda u: u.end - u.start, default=None)
    require(declaration is not None)
    # A direct reference in the affected method must survive the primary edit.
    caller = min((u for u in _units(primary, target) if u.kind == "method" and u.start <= line <= u.end),
                 key=lambda u: u.end - u.start, default=None)
    if caller and (linked := caller.refs & declaration.names):
        require(any(u.kind == "method" and u.names == caller.names and u.owner == caller.owner
                    and linked <= u.refs for u in _units(candidate, target)))
    patched, error = apply_edits(source, edits, path)
    require(not error and not privacy.contains_marker(patched))
    require(any(u.kind == declaration.kind and u.names == declaration.names and u.owner == declaration.owner
                for u in _units(patched, path)))
    ref = FindingRef(file_path=path, start_line=start, end_line=end)
    guard = validate_patch(source, patched, path, ref, {"max_changed_lines": remaining})
    require(guard.ok and check_syntax(patched, path).ok)
    from ..validation import contracts
    contract = contracts.check(source, patched, path, start)
    require(contract is None or contract.ok)
    require(check_no_new_findings(source, patched, path, ref).ok)
    if "\r\n" in original:
        patched = patched.replace("\n", "\r\n")
    diff = make_diff(original, patched, path)
    require(diff and sanitizer.clean(diff) == diff)
    return diff
