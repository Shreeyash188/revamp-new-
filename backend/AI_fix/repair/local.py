"""Narrow, locally authored repairs keyed by the actual scanner rule."""
import ast
import re

SAMESITE = "java.servlets.security.audit.cookie-missing-samesite.cookie-missing-samesite"


def _spring_cookie(source, ref):
    """Replace one servlet emission only when its construction and state are local."""
    from ..context.tree_adapter import walk
    from ..java_syntax import java_parser
    parser = java_parser()
    if not parser or (ref.end_line or ref.start_line) != ref.start_line:
        return None
    root = parser.parse(source.encode()).root_node
    if root.has_error:
        return None
    imports = [n.text.decode() for n in root.named_children if n.type == "import_declaration"]
    if not (any(s.startswith("import org.springframework.web.") for s in imports)
            and any(s in {"import jakarta.servlet.http.Cookie;", "import javax.servlet.http.Cookie;"} for s in imports)):
        return None
    lines = source.split("\n")
    if not 1 <= ref.start_line <= len(lines):
        return None
    original = lines[ref.start_line - 1]
    match = re.fullmatch(r"(\s*)(\w+)\.addCookie\((\w+)\);\s*", original)
    if not match:
        return None
    indent, response, name = match.groups()
    for node in walk(root):
        if (node.type != "expression_statement" or node.start_point[0] + 1 != ref.start_line
                or node.text.decode() != original.strip() or node.parent.type != "block"):
            continue
        method = node.parent
        while method and method.type != "method_declaration":
            method = method.parent
        if not method or not re.search(r"\bHttpServletResponse\s+" + response + r"\b",
                                       method.child_by_field_name("parameters").text.decode()):
            return None
        # Reject aliases, helper calls, custom attributes and unknown constructors.
        for prev in reversed(node.parent.named_children[:node.parent.named_children.index(node)]):
            text = prev.text.decode()
            if "comment" in prev.type:
                continue
            if re.fullmatch(r"(?:final\s+)?(?:Cookie|var)\s+" + name + r"\s*=\s*new Cookie\([^;]+\);", text):
                break
            if not re.fullmatch(name + r"\.set(?:HttpOnly|Secure|MaxAge|Domain|Path)\([^;]+\);", text):
                return None
        else:
            return None
        replacement = [
            f'{response}.addHeader("Set-Cookie", org.springframework.http.ResponseCookie.from({name}.getName(), {name}.getValue())',
            f'    .path({name}.getPath()).domain({name}.getDomain()).maxAge({name}.getMaxAge())',
            f'    .secure({name}.getSecure()).httpOnly({name}.isHttpOnly())',
            '    .sameSite("Lax").build().toString());',
        ]
        return dict(search=original, replace="\n".join(indent + line for line in replacement), anchor=ref.start_line)
    return None


JINJA_AUTOESCAPE = "python.jinja2.security.audit.autoescape-disabled-false.incorrect-autoescape-disabled"
JINJA_MISSING = "python.jinja2.security.audit.missing-autoescape-disabled.missing-autoescape-disabled"
FLASK_DEBUG = "python.flask.security.audit.debug-enabled.debug-enabled"
RULES = {
    SAMESITE: ("spring", "Emit one Spring response cookie with SameSite=Lax. Check Spring compatibility and cross-site login behavior."),
    JINJA_AUTOESCAPE: ("jinja2", "Enable HTML escaping in the existing Jinja environment."),
    JINJA_MISSING: ("jinja2", "Enable HTML escaping in the existing Jinja environment."),
    FLASK_DEBUG: ("flask", "Disable debug mode on the Flask development server."),
}


def supported(path, ref):
    return (path.lower().endswith(".py") and ref.scanner.strip().lower() == "semgrep"
            and ref.rule_id in RULES and ref.rule_id != SAMESITE and ref.file_path == path)


def _stable(tree, name, binding):
    """Reject alternate bindings anywhere, including nested scopes."""
    for node in ast.walk(tree):
        if node is binding:
            continue
        if isinstance(node, ast.Name) and node.id == name and not isinstance(node.ctx, ast.Load):
            return False
        if isinstance(node, ast.arg) and node.arg == name:
            return False
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                             ast.ExceptHandler, ast.MatchAs, ast.MatchStar)) and node.name == name:
            return False
        if isinstance(node, ast.alias) and (node.name == "*" or (node.asname or node.name.split(".")[0]) == name):
            return False
        if isinstance(node, ast.MatchMapping) and node.rest == name:
            return False
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == name and not isinstance(node.ctx, ast.Load)):
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"setattr", "delattr", "exec"}:
            return False
    return True


def _attribute(node, owner, name):
    return (isinstance(node, ast.Attribute) and node.attr == name
            and isinstance(node.value, ast.Name) and node.value.id == owner)


def _main_guard(test):
    return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "__name__" and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq) and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__")


def _flask_debug(tree, ref, imported):
    # Only a module-level Flask instance and a direct, guarded startup call.
    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        factory = stmt.value
        if (len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name)
                or not imported < stmt.lineno < ref.start_line
                or not isinstance(factory, ast.Call) or not _attribute(factory.func, "flask", "Flask")
                or factory.keywords or len(factory.args) != 1 or not isinstance(factory.args[0], ast.Name)
                or factory.args[0].id != "__name__"):
            continue
        app = stmt.targets[0]
        if not _stable(tree, app.id, app):
            continue
        for guard in tree.body:
            if (not isinstance(guard, ast.If) or guard.lineno <= stmt.lineno
                    or not _main_guard(guard.test) or len(guard.body) != 1):
                continue
            expr = guard.body[0]
            if not isinstance(expr, ast.Expr) or not isinstance(expr.value, ast.Call):
                continue
            call = expr.value
            if (call.lineno == ref.start_line and call.end_lineno == (ref.end_line or ref.start_line)
                    and _attribute(call.func, app.id, "run") and not call.args
                    and len(call.keywords) == 1 and call.keywords[0].arg == "debug"):
                value = call.keywords[0].value
                if isinstance(value, ast.Constant) and value.value is True:
                    return value


def candidate(source, path, ref):
    if (path.endswith(".java") and ref.file_path == path and ref.rule_id == SAMESITE
            and ref.scanner.strip().lower() == "semgrep"):
        return _spring_cookie(source, ref)
    if not supported(path, ref) or not ref.start_line:
        return None
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return None
    module = RULES[ref.rule_id][0]
    imports = [a for node in tree.body if isinstance(node, ast.Import)
               for a in node.names if a.name == module and not a.asname]
    if len(imports) != 1 or imports[0].lineno >= ref.start_line or not _stable(tree, module, imports[0]):
        return None
    if ref.rule_id == FLASK_DEBUG:
        value = _flask_debug(tree, ref, imports[0].lineno)
        return _edit(source, value, b"True", b"False") if value else None

    matches = []
    for node in ast.walk(tree):
        if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute)
                or node.func.attr != "Environment" or not isinstance(node.func.value, ast.Name)
                or node.func.value.id != "jinja2"):
            continue
        loader = next((kw.value for kw in node.keywords if kw.arg == "loader"), None)
        if not _html_loader(loader) or node.args or any(kw.arg is None for kw in node.keywords):
            continue
        if ref.rule_id == JINJA_MISSING:
            if (node.lineno == ref.start_line and node.end_lineno == (ref.end_line or ref.start_line)
                    and len(node.keywords) == 1
                    and all(isinstance(v, ast.Constant) and isinstance(v.value, str)
                            for v in loader.args[0].values)):
                matches.append(node.keywords[0])
            continue
        for kw in node.keywords:
            value = kw.value
            if (kw.arg == "autoescape" and isinstance(value, ast.Constant) and value.value is False
                    and value.lineno == ref.start_line == (ref.end_line or ref.start_line)):
                matches.append(value)
    if len(matches) != 1:
        return None
    if ref.rule_id == JINJA_MISSING:
        return _edit(source, matches[0], b"loader", b"autoescape=True, loader")
    return _edit(source, matches[0], b"False", b"True")


def _edit(source, value, old, new):
    line = source.split("\n")[value.lineno-1]
    raw = line.encode()
    start, end = value.col_offset, value.col_offset + len(old)
    if raw[start:end] != old:
        return None
    fixed = (raw[:start] + new + raw[end:]).decode()
    return {"search": line, "replace": fixed, "anchor": value.lineno}

def _html_loader(node):
    """Apply automatic escaping only when the configured templates are explicitly HTML."""
    if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute)
            or node.func.attr != "DictLoader" or not isinstance(node.func.value, ast.Name)
            or node.func.value.id != "jinja2" or len(node.args) != 1 or node.keywords):
        return False
    templates = node.args[0]
    return isinstance(templates, ast.Dict) and bool(templates.keys) and all(
        isinstance(key, ast.Constant) and isinstance(key.value, str)
        and key.value.lower().endswith((".html", ".htm")) for key in templates.keys
    )
