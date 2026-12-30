"""Extract declarations from Python without importing the scanned project."""
import ast
from pathlib import PurePosixPath

from .models import Unit


def import_info(node, alias, path):
    """Resolve absolute imports only when the package occurs in the source path."""
    parent = PurePosixPath(path).parent
    level = getattr(node, "level", 0)
    module = getattr(node, "module", None) or alias.name
    parts = module.split(".")
    symbol = alias.name if getattr(node, "module", None) else "*"
    if "*" in parts or symbol == "*" and alias.name == "*":
        return "", "", ""
    if level:
        if level - 1 > len(parent.parts):
            return "", "", ""
        base = PurePosixPath(*parent.parts[:len(parent.parts) - level + 1])
    elif parts[0] in parent.parts and len(parts) == 1 and getattr(node, "module", None):
        package = PurePosixPath(*parent.parts[:parent.parts.index(parts[0]) + 1])
        return str(package / "__init__.py"), symbol, ""
    elif parts[0] in parent.parts and len(parts) > 1:
        base = PurePosixPath(*parent.parts[:parent.parts.index(parts[0])])
    else:
        return "", "", parts[0].lower()
    return str(base.joinpath(*parts).with_suffix(".py")), symbol, ""


def usage(node):
    calls, members = [], []
    for expr in ast.walk(node):
        if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name):
            members.append((expr.value.id, expr.attr))
        if isinstance(expr, ast.Call):
            fn = expr.func
            if isinstance(fn, ast.Name):
                calls.append((fn.id, fn.lineno))
            elif (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                  and fn.value.id in {"self", "cls"}):
                calls.append((fn.attr, fn.lineno))
    return tuple(calls), tuple(members)


def declarations(text, path):
    tree = ast.parse(text)
    units = []

    def visit(body, owner=""):
        for node in body:
            start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            refs = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
            refs.update(n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute))
            names = set()
            kind = "statement"
            if isinstance(node, ast.ClassDef):
                first = node.body[0]
                header = min([first.lineno] + [d.lineno for d in getattr(first, "decorator_list", [])]) - 1
                if header >= start:
                    units.append(Unit(start, header, frozenset([node.name]), frozenset(), "class", node.name))
                visit(node.body, node.name)
                continue
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "method"
                names.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                kind = "field"
                names.update(n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    name = alias.asname or alias.name.split(".")[0]
                    remote, symbol, package = import_info(node, alias, path)
                    units.append(Unit(start, node.end_lineno, frozenset([name]), frozenset(),
                                      "import", owner, remote, symbol, package))
                continue
            calls, members = usage(node)
            units.append(Unit(start, node.end_lineno, frozenset(names), frozenset(refs), kind, owner,
                              calls=calls, members=members))

    visit(tree.body)
    return units
