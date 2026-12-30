"""Look for conflicts with literal repository assertions. No imports or execution of project code."""
import ast
import operator
import re
from pathlib import PurePosixPath

from ..context.tree_adapter import walk
from ..verification import _new_ts_parser

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
       ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}


def _integer(value):
    if type(value) is not int or not -(2**31) <= value < 2**31:
        raise ValueError
    return value


def _value(node, env):
    if isinstance(node, ast.Constant):
        return _integer(node.value)
    if isinstance(node, ast.Name):
        return env[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return _integer(-_integer(_value(node.operand, env)))
    if isinstance(node, ast.BinOp):
        return _integer(OPS[type(node.op)](_integer(_value(node.left, env)), _integer(_value(node.right, env))))
    if isinstance(node, ast.Compare) and len(node.ops) == 1:
        return OPS[type(node.ops[0])](_integer(_value(node.left, env)), _integer(_value(node.comparators[0], env)))
    if isinstance(node, ast.BoolOp):
        values = [_value(v, env) for v in node.values]
        if all(type(v) is bool for v in values):
            return (all if isinstance(node.op, ast.And) else any)(values)
    raise ValueError


def _predict(body, env):
    for stmt in body:
        if isinstance(stmt, ast.Return):
            return _integer(_value(stmt.value, env))
        if not isinstance(stmt, ast.If):
            raise ValueError
        condition = _value(stmt.test, env)
        if type(condition) is not bool:
            raise ValueError
        if condition:
            return _predict(stmt.body, env)
        if stmt.orelse:
            return _predict(stmt.orelse, env)
    raise ValueError


def _literal_rows(test):
    """Only expand direct pytest tables. Never import fixtures or evaluate decorators."""
    if not test.decorator_list:
        return [{}]
    if len(test.decorator_list) != 1 or len(test.body) != 1:
        return []
    dec = test.decorator_list[0]
    if (not isinstance(dec, ast.Call) or len(dec.args) != 2 or dec.keywords
            or not isinstance(dec.func, ast.Attribute) or dec.func.attr != "parametrize"
            or not isinstance(dec.func.value, ast.Attribute) or dec.func.value.attr != "mark"
            or not isinstance(dec.func.value.value, ast.Name) or dec.func.value.value.id != "pytest"):
        return []
    labels, table = dec.args
    if (not isinstance(labels, ast.Constant) or not isinstance(labels.value, str)
            or not isinstance(table, (ast.List, ast.Tuple))):
        return []
    keys = [name.strip() for name in labels.value.split(",")]
    if (len(keys) > 32 or not set(keys) <= {a.arg for a in test.args.args}
            or len(set(keys)) != len(keys)):
        return []
    rows = []
    for row in table.elts[:256]:
        # A single string parameter receives the entire row, including a tuple.
        values = row.elts if len(keys) > 1 and isinstance(row, (ast.List, ast.Tuple)) else [row]
        if len(values) == len(keys):
            rows.append(dict(zip(keys, values)))
    return rows


def _test_functions(module):
    for node in module.body:
        if isinstance(node, ast.FunctionDef):
            yield node, False
        elif isinstance(node, ast.ClassDef) and not node.decorator_list:
            unit = any((isinstance(base, ast.Name) and base.id == "TestCase") or
                       (isinstance(base, ast.Attribute) and base.attr == "TestCase"
                        and isinstance(base.value, ast.Name) and base.value.id == "unittest")
                       for base in node.bases)
            if unit or (not node.bases and node.name.startswith("Test")):
                for child in node.body:
                    if isinstance(child, ast.FunctionDef):
                        yield child, unit


def _python(source, method, tests):
    fn, = [f for f in ast.parse(source).body if isinstance(f, ast.FunctionDef) and f.name == method]
    if fn.decorator_list or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or fn.args.posonlyargs:
        raise ValueError
    examples = []
    for test, unit in _test_functions(ast.parse(tests)):
        if not test.name.startswith("test_"):
            continue
        # A local fixture, assignment or nested definition may shadow the target.
        if any((isinstance(n, ast.arg) and n.arg == method)
               or (isinstance(n, ast.Name) and n.id == method and isinstance(n.ctx, ast.Store))
               or (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == method)
               or (isinstance(n, ast.alias) and (n.asname or n.name) == method)
               for n in ast.walk(test)):
            continue
        rows = _literal_rows(test)
        if not rows:
            continue
        for stmt in test.body:
            if isinstance(stmt, ast.Assert):
                expr = stmt.test
                if not (isinstance(expr, ast.Compare) and len(expr.ops) == 1 and isinstance(expr.ops[0], ast.Eq)):
                    continue
                call, expected = expr.left, expr.comparators[0]
            elif (unit and isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call)
                  and isinstance(stmt.value.func, ast.Attribute) and stmt.value.func.attr == "assertEqual"
                  and isinstance(stmt.value.func.value, ast.Name) and stmt.value.func.value.id == "self"
                  and len(stmt.value.args) == 2 and not stmt.value.keywords):
                call, expected = stmt.value.args
            else:
                continue
            if isinstance(expected, ast.Call) and not isinstance(call, ast.Call):
                call, expected = expected, call
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == method and not call.keywords):
                if len(call.args) != len(fn.args.args):
                    continue
                for row in rows:
                    args = [row.get(arg.id, arg) if isinstance(arg, ast.Name) else arg for arg in call.args]
                    value = row.get(expected.id, expected) if isinstance(expected, ast.Name) else expected
                    examples.append((args, value))
                    if len(examples) >= 256:
                        return [a.arg for a in fn.args.args], fn.body, examples
    return [a.arg for a in fn.args.args], fn.body, examples


def _return_text(stmt):
    if stmt.type == "else_clause":
        stmt, = [c for c in stmt.named_children if "comment" not in c.type]
    if stmt.type in {"block", "statement_block"}:
        stmt, = [c for c in stmt.named_children if "comment" not in c.type]
    if stmt.type != "return_statement":
        raise ValueError
    match = re.fullmatch(r"return[ \t]+([^{};\r\n]+);?", stmt.text.decode())
    if not match:
        raise ValueError
    return "return " + match[1]


def _disabled(node):
    parent = node.parent
    while parent:
        if parent.type == "call_expression":
            target = parent.child_by_field_name("function")
            if target and target.end_byte - target.start_byte <= 100:
                name = re.sub(rb"\s+", b"", target.text)
                if name in {b"test.skip", b"it.skip", b"describe.skip", b"xit", b"xtest", b"xdescribe"}:
                    return True
        elif parent.type in {"method_declaration", "class_declaration"}:
            for child in parent.children:
                if child.type == "modifiers" and re.search(rb"@(?:[\w.]+\.)?(Disabled|Ignore)\b", child.text):
                    return True
        parent = parent.parent
    return False


def _braced(source, path, method, tests):
    parser = _new_ts_parser(PurePosixPath(path).suffix.lower())
    if not parser:
        raise ValueError
    root, suite = (parser.parse(text.encode()).root_node for text in (source, tests))
    if root.has_error or suite.has_error:
        raise ValueError
    fn, = [n for n in walk(root) if n.type in {"method_declaration", "function_declaration", "method_definition"}
           and (name := n.child_by_field_name("name")) and name.text.decode() == method]
    params = fn.child_by_field_name("parameters").text.decode()[1:-1]
    names = []
    for p in params.split(","):
        match = re.fullmatch(r"\s*(?:int\s+)?([a-zA-Z_]\w*)\s*(?::\s*number)?\s*", p)
        if not match:
            raise ValueError
        names.append(match[1])
    lines = []
    for stmt in fn.child_by_field_name("body").named_children:
        if "comment" in stmt.type:
            continue
        if stmt.type == "if_statement":
            guard = "if " + stmt.child_by_field_name("condition").text.decode() + ": "
            lines.append(guard + _return_text(stmt.child_by_field_name("consequence")))
            alternative = stmt.child_by_field_name("alternative")
            if alternative:
                lines.append("else: " + _return_text(alternative))
        else:
            lines.append(_return_text(stmt))
    text = "\n".join(lines).replace("||", " or ").replace("&&", " and ").replace("===", "==").replace("!==", "!=")
    body = ast.parse(text).body
    examples = []
    number = r"-?(?:0|[1-9][0-9]{0,9})"
    expected = rf"(?P<out>{number})"
    call = re.escape(method) + rf"\((?P<args>{number}(?:,{number})*)\)"
    if path.endswith(".java"):
        owner = fn.parent.parent.child_by_field_name("name")
        if owner and b"static" in [token.text for child in fn.children if child.type == "modifiers"
                                   for token in child.children]:
            call = r"(?:" + re.escape(owner.text.decode()) + r"\.)?" + call
        assertion = r"(?:(?:Assert|Assertions)\.)?assertEquals"
        patterns = []
        native_asserts = [re.compile(rf"assert{a}=={b}") for a,b in ((call,expected),(expected,call))]
    else:
        native_asserts = []
        assertion = r"assert\.(?:strictEqual|deepStrictEqual)"
        patterns = [rf"expect\({a}\)\.to(?:Equal|Be|StrictEqual)\({b}\)"
                    for a, b in ((call, expected), (expected, call))]
    patterns.extend(rf"{assertion}\({a},{b}\)" for a,b in ((call,expected),(expected,call)))
    patterns = [re.compile(pattern) for pattern in patterns]
    for node in walk(suite):
        if node.type not in {"expression_statement", "assert_statement"} or node.end_byte - node.start_byte > 256:
            continue
        line = re.sub(r"\s+", "", node.text.decode()).rstrip(";")
        applicable = native_asserts if node.type == "assert_statement" else patterns
        for pattern in applicable:
            match = pattern.fullmatch(line)
            if match and not _disabled(node):
                examples.append(([ast.Constant(int(v)) for v in match["args"].split(",")],
                                 ast.Constant(int(match["out"]))))
                break
        if len(examples) >= 256:
            break
    return names, body, examples


_BOUNDARIES = {
    ast.Lt: (ast.LtE, "<"), ast.LtE: (ast.Lt, "<="),
    ast.Gt: (ast.GtE, ">"), ast.GtE: (ast.Gt, ">="),
}


def _explain_conflict(body, env, expected, examples):
    """Test a local counterfactual, never edit code or expose assertion values."""
    generic = "A repository assertion conflicts with the proposed result."
    # The parsed body belongs only to this request. Limit extra interpretation
    # to small functions and the first conflicting example.
    if sum(1 for stmt in body for _ in ast.walk(stmt)) > 512:
        return generic
    comparisons = [node for stmt in body for node in ast.walk(stmt)
                   if isinstance(node, ast.Compare) and len(node.ops) == 1
                   and type(node.ops[0]) in _BOUNDARIES]
    if len(comparisons) > 12:
        return generic
    matches = []
    for node in comparisons:
        original = node.ops[0]
        alternate, symbol = _BOUNDARIES[type(original)]
        try:
            if _value(node.left, env) != _value(node.comparators[0], env):
                continue
            node.ops[0] = alternate()
            if _predict(body, env) == expected:
                matches.append((node, alternate, symbol))
        except (ValueError, KeyError, RecursionError):
            continue
        finally:
            node.ops[0] = original
    if len(matches) == 1:
        node, alternate, symbol = matches[0]
        original = node.ops[0]
        try:
            node.ops[0] = alternate()
            if any(_predict(body, values) != wanted for values, wanted in examples):
                return generic
        except (ValueError, KeyError, RecursionError):
            return generic
        finally:
            node.ops[0] = original
        return (generic + f" At equality, changing a single comparison ({symbol}) "
                "would match this example. Check both sides of the limit before changing it.")
    return generic


def _literal_examples(source, path, method, tests):
    if not tests or len(tests) > 204800:
        return
    try:
        names, body, examples = (_python(source, method, tests) if path.endswith(".py")
                                 else _braced(source, path, method, tests))
        # Bound both example count and the work of interpreting a long function.
        limit = min(256, max(1, 65536 // (1 + sum(1 for stmt in body for _ in ast.walk(stmt)))))
        for args, expected in examples[:limit]:
            if len(args) != len(names):
                continue
            try:
                env = {name: _integer(_value(arg, {})) for name, arg in zip(names, args)}
                wanted = _integer(_value(expected, {}))
                yield body, env, wanted
            except (ValueError, KeyError):
                continue
    except (SyntaxError, ValueError, KeyError, AttributeError, RecursionError, UnicodeError):
        pass


def review_suites(source, path, method, suites):
    """Use only the bounded local examples already available for this request."""
    if not method or len(source) > 204800:
        return ""
    mismatch = None
    examples = []
    for tests in suites:
        for body, env, wanted in _literal_examples(source, path, method, tests):
            try:
                predicted = _predict(body, env)
            except (ValueError, KeyError, RecursionError):
                continue
            examples.append((env, wanted))
            if predicted != wanted and mismatch is None:
                mismatch = (body, env, wanted)
    return _explain_conflict(*mismatch, examples) if mismatch else ""


def conflict_detail(source, path, method, tests):
    """Return fixed review guidance. Unsupported constructs yield no evidence."""
    return review_suites(source, path, method, [tests])


def conflicts(source, path, method, tests):
    """A match never certifies runtime behavior."""
    return bool(conflict_detail(source, path, method, tests))
