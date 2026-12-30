"""Conservative source checks for the enclosing callable. Never run candidate code."""
import ast
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

from ..verification_policy import Check, FAIL, SKIPPED


@dataclass(frozen=True)
class Function:
    start: int
    end: int
    signature: tuple
    dynamic: bool
    stub: bool
    signals: Counter
    content: object


def _call_signal(signals, name):
    """Track selected effects even if a different call keeps the statement count unchanged."""
    normalized = name.replace("_", "").lower()
    if normalized.startswith(("authorize", "checkpermission", "requirepermission", "haspermission",
                              "hasrole", "isadmin", "isauthenticated", "requirelogin", "checkaccess")):
        signals["authorization", name] += 1
    elif normalized in {"save", "saveall", "commit", "rollback", "insert", "update", "delete",
                        "persist", "flush", "write", "publish", "send", "audit", "setattribute"}:
        signals["side effect", name] += 1


def _identity_operand(left, op, right):
    # Allow removal of a neutral integer term only if the other operand is retained.
    if (op in ("+", "-") and right == "0") or (op == "*" and right == "1"):
        return left
    if (op == "+" and left == "0") or (op == "*" and left == "1"):
        return right
    return None


def _simple_operand(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Constant) and type(node.value) is int and node.value in (0, 1):
        return str(node.value)
    return None


def _python_signals(node, body):
    params = {p.arg for p in ast.walk(node.args) if isinstance(p, ast.arg)}
    signals = Counter()
    for decorator in node.decorator_list:
        signals["decorator", ast.dump(decorator)] += 1
    stack = list(body)
    while stack:
        n = stack.pop()
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(n))
        if isinstance(n, ast.Call):
            _call_signal(signals, getattr(n.func, "attr", getattr(n.func, "id", "")))
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store):
            signals["assignment", ast.dump(n)] += 1
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in params:
            signals["parameter", n.id] = 1
        # A constant leading operand cannot gate behavior based on user input.
        if isinstance(n, (ast.If, ast.IfExp, ast.While, ast.Match, ast.Assert)):
            signals["condition"] += 1
        if isinstance(n, ast.If) and isinstance(n.test, ast.Compare):
            signals["guard", ast.dump(n.test)] += 1
        if isinstance(n, ast.If) and isinstance(n.test, ast.BoolOp) and isinstance(n.test.op, ast.And):
            for term in n.test.values:
                signals["conjunct", ast.dump(term)] += 1
        if isinstance(n, ast.Return) and isinstance(n.value, ast.BinOp) and isinstance(
                n.value.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)):
            value = n.value
            op = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}.get(type(value.op))
            identity = _identity_operand(_simple_operand(value.left), op, _simple_operand(value.right))
            signals["return calculation", ast.dump(value), identity] += 1
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Name):
            signals["returned name", n.value.id] += 1
        if isinstance(n, ast.BoolOp):
            signals["logical", type(n.op)] += 1
            signals["condition"] += sum(not isinstance(v, ast.Constant) for v in n.values[:-1])
        if isinstance(n, (ast.Return, ast.Yield, ast.YieldFrom)) and n.value is not None:
            signals["return"] += 1
        if isinstance(n, (ast.ExceptHandler, ast.Raise)) or getattr(n, "finalbody", None):
            signals["exception handling"] += 1
        if isinstance(n, ast.Expr) and isinstance(n.value, (ast.Call, ast.Await)):
            signals["operation"] += 1
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            signals["comparison", ast.dump(n.left), ast.dump(n.comparators[0]), type(n.ops[0])] = 1
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod)):
            signals["arithmetic", ast.dump(n.left), ast.dump(n.right), type(n.op)] = 1
    return signals


def _unwrapped(node):
    while node is not None and node.type == "parenthesized_expression":
        node = next((child for child in node.named_children if "comment" not in child.type), None)
    return node


def _tokens(node):
    # Ignore layout and comments without changing whitespace inside literals.
    stack, parts = [node], []
    while stack:
        item = stack.pop()
        if "comment" in item.type:
            continue
        if item.child_count:
            stack.extend(reversed(item.children))
        else:
            parts.append(item.text)
    return tuple(parts)


def _tree_signals(node, body):
    params = node.child_by_field_name("parameters")
    names = set()
    for p in params.named_children if params else [node.child_by_field_name("parameter")]:
        if p is None:
            continue
        name = p.child_by_field_name("name") or p.child_by_field_name("pattern") or p
        if name.type == "identifier":
            names.add(name.text)
    signals = Counter()
    stack = [body]
    while stack:
        n = stack.pop()
        if n.type in {"arrow_function", "function_expression", "method_definition",
                      "function_declaration", "method_declaration", "lambda_expression"}:
            continue
        stack.extend(n.named_children)
        if n.type in {"method_invocation", "call_expression"}:
            target = n.child_by_field_name("name") or n.child_by_field_name("function")
            if target:
                _call_signal(signals, target.text.decode().rsplit(".", 1)[-1])
        if n.type == "assignment_expression":
            left = n.child_by_field_name("left")
            if left and left.type in {"field_access", "member_expression"}:
                signals["assignment", left.text] += 1
        if n.type == "identifier" and n.text in names and n.parent.child_by_field_name("field") != n:
            signals["parameter", n.text] = 1
        if n.type in {"if_statement", "while_statement", "ternary_expression",
                      "conditional_expression", "switch_expression", "switch_statement"}:
            signals["condition"] += 1
        if n.type == "return_statement" and any("comment" not in c.type for c in n.named_children):
            signals["return"] += 1
            value = _unwrapped(next(c for c in n.named_children if "comment" not in c.type))
            if value and value.type == "binary_expression":
                operator = value.child_by_field_name("operator")
                if operator and operator.text in {b"+", b"-", b"*", b"/", b"%"}:
                    identity = _identity_operand(value.child_by_field_name("left").text.decode(),
                                                 operator.text.decode(), value.child_by_field_name("right").text.decode())
                    signals["return calculation", _tokens(value), identity] += 1
            elif value and value.type == "identifier":
                signals["returned name", value.text.decode()] += 1
        if n.type == "if_statement":
            condition = _unwrapped(n.child_by_field_name("condition"))
            if condition and condition.type == "binary_expression":
                operator = condition.child_by_field_name("operator")
                if operator and operator.text == b"&&":
                    for child in condition.named_children:
                        if "comment" not in child.type:
                            signals["conjunct", _tokens(_unwrapped(child))] += 1
                elif operator and operator.text in {b"<", b">", b"<=", b">=", b"==", b"!=", b"===", b"!=="}:
                    signals["guard", _tokens(condition)] += 1
        if n.type in {"catch_clause", "finally_clause", "throw_statement"}:
            signals["exception handling"] += 1
        if n.type == "expression_statement":
            signals["operation"] += 1
        if n.type == "binary_expression":
            op = n.child_by_field_name("operator")
            if op and op.text in {b"&&", b"||"}:
                signals["logical", op.text] += 1
                signals["condition"] += 1
            elif op and op.text in {b"+", b"-", b"*", b"/", b"%", b"<", b"<=", b">", b">=",
                                    b"==", b"!=", b"===", b"!=="}:
                group = "arithmetic" if op.text in {b"+", b"-", b"*", b"/", b"%"} else "comparison"
                signals[group, n.child_by_field_name("left").text,
                        n.child_by_field_name("right").text, op.text] = 1
    return signals


def _losses(before, after):
    inverses = [(ast.Eq, ast.NotEq), (ast.Is, ast.IsNot), (ast.In, ast.NotIn),
                (ast.Gt, ast.LtE), (ast.Lt, ast.GtE), (b"==", b"!="), (b"===", b"!=="),
                (b">", b"<="), (b"<", b">=")]
    opposite = dict(inverses + [(b, a) for a, b in inverses])
    bounds = {ast.Lt, ast.LtE, ast.Gt, ast.GtE, b"<", b"<=", b">", b">="}
    replacements = {k[:-1] for k in after - before if isinstance(k, tuple) and len(k) == 4}
    for key in before - after:
        if isinstance(key, str):
            yield key
        elif key[0] == "parameter":
            yield "parameter use"
        elif key[0] in {"guard", "conjunct"}:
            if key[0] == "guard" and ("conjunct", key[1]) in after:
                yield "existing guard now requires an additional condition"
        elif key[0] == "returned name":
            continue
        elif key[0] == "return calculation":
            if not key[2] or after["returned name", key[2]] <= before["returned name", key[2]]:
                yield "return calculation removed or changed"
        elif key[0] in {"decorator", "authorization", "side effect", "assignment"}:
            yield key[0] + " removed or changed"
        elif key[0] == "logical":
            if any(isinstance(k, tuple) and k[0] == "logical" for k in after - before):
                yield "logical operator changed"
        elif key[0] == "arithmetic":
            if (key[-1] in (ast.Sub, ast.Div, ast.FloorDiv, ast.Mod, b"-", b"/", b"%")
                    and ("arithmetic", key[2], key[1], key[3]) in after):
                yield "operand order changed"
            if key[:-1] in replacements:
                yield "arithmetic operator changed"
        elif (*key[:-1], opposite.get(key[-1])) in after:
            yield "comparison reversed"
        elif key[-1] in bounds and key[:-1] not in replacements:
            yield "original bound removed"


def _python(source):
    tree = ast.parse(source)
    scopes = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    stack = [(tree, ())]
    while stack:
        node, owner = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            signature = (owner, type(node), node.name, ast.dump(node.args),
                         ast.dump(node.returns) if node.returns else None)
            body = node.body[1:] if ast.get_docstring(node) is not None else node.body
            stub = len(body) == 1 and (
                isinstance(body[0], ast.Pass) or
                isinstance(body[0], ast.Return) and
                (body[0].value is None or isinstance(body[0].value, ast.Constant)))
            dynamic = any(isinstance(n, (ast.Call, ast.Name, ast.If, ast.Yield, ast.Await))
                          for statement in body for n in ast.walk(statement))
            yield Function(node.lineno, node.end_lineno, signature, dynamic, stub,
                           _python_signals(node, body), ast.dump(node))
        if isinstance(node, scopes):
            owner += (node.name,)
        stack.extend((child, owner) for child in ast.iter_child_nodes(node))


def _tree(source, parser):
    from ..context.tree_adapter import walk
    root = parser.parse(source.encode()).root_node
    if root.has_error:
        raise SyntaxError
    literals = {"true", "false", "null", "null_literal", "string", "string_literal",
                "number", "decimal_integer_literal", "character_literal"}
    for node in walk(root):
        if node.type not in {"method_declaration", "function_declaration", "method_definition",
                             "generator_function_declaration", "constructor_declaration", "arrow_function"}:
            continue
        body = node.child_by_field_name("body")
        if body is None:
            continue
        owner = []
        parent = node.parent
        while parent:
            name = parent.child_by_field_name("name")
            if name:
                owner.append(name.text)
            parent = parent.parent
        # Include punctuation and modifiers, ignore formatting and comments.
        parts = []
        stack = [node]
        while stack:
            item = stack.pop()
            if item.start_byte >= body.start_byte or "comment" in item.type:
                continue
            if not item.child_count:
                parts.append(item.text)
            else:
                stack.extend(reversed(item.children))
        signature = (tuple(owner), node.type, tuple(parts))
        statements = [c for c in body.named_children if "comment" not in c.type]
        stub = body.type in literals or (body.type in {"block", "statement_block"} and not statements)
        if len(statements) == 1 and statements[0].type == "return_statement":
            values = [c for c in statements[0].named_children if "comment" not in c.type]
            stub = not values or values[0].type in literals
        dynamic = any(n.type in {"identifier", "call_expression", "method_invocation", "if_statement"}
                      for n in walk(body))
        yield Function(node.start_point[0]+1, node.end_point[0]+1, signature, dynamic, stub,
                       _tree_signals(node, body), body.text)


def _java_references(original, patched, parser):
    """Report new references without local evidence. This does not resolve a classpath."""
    from ..context.tree_adapter import walk

    def references(source):
        root = parser.parse(source.encode()).root_node
        known = set(b"String Object Integer Long Double Boolean Math System Character StringBuilder RuntimeException IllegalArgumentException IllegalStateException Exception".split())
        invoked = set()
        for node in walk(root):
            name = node.child_by_field_name("name")
            if name and node.type in {"method_declaration", "class_declaration", "formal_parameter",
                                      "catch_formal_parameter", "variable_declarator", "interface_declaration"}:
                known.add(name.text)
            if node.type == "import_declaration":
                path = node.named_children[-1].text
                if path.startswith((b"java.", b"javax.")):
                    known.add(path.split(b".")[-1])
                else:
                    invoked.add(path)
                    known.add(path.split(b".")[-1])
            if node.type == "method_invocation" and name:
                owner = node.child_by_field_name("object")
                if owner is None or owner.type == "this":
                    invoked.add(name.text)
                elif owner.type in {"identifier", "field_access"}:
                    if owner.type == "field_access" and owner.text.startswith((b"org.", b"com.", b"net.")):
                        invoked.add(owner.text)
                    else:
                        invoked.add(owner.text.split(b".")[0])
            if node.type == "object_creation_expression":
                kind = node.child_by_field_name("type")
                if kind:
                    invoked.add(kind.text.split(b"<")[0])
        return (invoked - known) - {b"java", b"this", b"super"}

    return references(patched) - references(original)


def check(original, patched, path, line):
    from ..verification import _new_ts_parser, detect_language
    language = detect_language(path)
    if not line or language not in {"python", "java", "javascript", "typescript"}:
        return None
    declarations = _python
    if language != "python":
        parser = _new_ts_parser(PurePosixPath(path).suffix.lower())
        if parser is None:
            return Check("source_contract", SKIPPED, "No parser for the function contract")
        def declarations(text):
            return _tree(text, parser)
    try:
        before = list(declarations(original))
        target = min((f for f in before if f.start <= line <= f.end),
                     key=lambda f: f.end - f.start, default=None)
        if target is None:
            return None
        after = list(declarations(patched))
        matches = [f for f in after if f.signature == target.signature]
    except (SyntaxError, ValueError, RecursionError, UnicodeError):
        return Check("source_contract", SKIPPED, "Could not compare the enclosing function")
    if not matches:
        return Check("source_contract", FAIL, "Preserve the enclosing function and its original signature.")
    if len(matches) != 1 or sum(f.signature == target.signature for f in before) != 1:
        return Check("source_contract", SKIPPED, "Ambiguous function signature. Review the edit manually.")
    if target.dynamic and not target.stub and matches[0].stub:
        return Check("source_contract", FAIL, "Preserve existing logic. Do not replace it with an empty body or constant return.")
    risks = set(_losses(target.signals, matches[0].signals))
    if language == "java" and _java_references(original, patched, parser):
        risks.add("new Java reference without local declaration or prior usage, check imports and dependencies")
    if original == patched:
        risks.add("no source change")
    unchanged = Counter((f.signature, f.content) for f in after)
    for f in before:
        if f.end < target.start or f.start > target.end:
            key = f.signature, f.content
            if not unchanged[key]:
                risks.add("unrelated function changed")
            unchanged[key] -= 1
    if risks:
        return Check("source_contract", "review_required",
                     "Review possible behavior changes in this edit — " + ", ".join(sorted(risks)) + ".")
    return Check("source_contract", detail="Signature preserved and no obvious behavior loss detected. Runtime behavior still requires tests.")
