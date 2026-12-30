"""Tree-sitter declarations for Java, JavaScript and TypeScript."""
import re
from pathlib import PurePosixPath

from ..verification import _new_ts_parser
from . import java_adapter
from .models import Unit

_IDENTIFIERS = {"identifier", "type_identifier", "property_identifier", "private_property_identifier"}
_CLASSES = {"class_declaration", "interface_declaration", "record_declaration", "enum_declaration"}
_METHODS = {"method_declaration", "constructor_declaration", "method_definition",
            "function_declaration", "generator_function_declaration", "method_signature"}
_FIELDS = {"field_declaration", "constant_declaration", "public_field_definition",
           "field_definition", "lexical_declaration", "variable_declaration", "type_alias_declaration"}


def walk(node):
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.named_children))


def identifiers(node):
    return frozenset(n.text.decode() for n in walk(node) if n.type in _IDENTIFIERS)


def js_source(spec, path):
    if not re.fullmatch(r"(?:\./|(?:\.\./)+)(?:[\w-]+/)*[\w-]+(?:\.[cm]?[jt]sx?)?", spec):
        if re.fullmatch(r"(?:@[\w-]+/)?[\w-]+", spec):
            return "", spec
        return "", ""
    parts = list(PurePosixPath(path).parent.parts)
    for part in PurePosixPath(spec).parts:
        if part == "..":
            if not parts:
                return "", ""
            parts.pop()
        else:
            parts.append(part)
    target = PurePosixPath(*parts)
    suffix = PurePosixPath(path).suffix
    return str(target if target.suffix else target.with_suffix({".tsx": ".ts", ".jsx": ".js"}.get(suffix, suffix))), ""


def js_imports(node, path):
    source = node.child_by_field_name("source")
    if not source:
        return
    spec = source.text.decode()[1:-1]
    remote, package = js_source(spec, path)
    for item in walk(node):
        if item.type == "import_specifier":
            name = item.child_by_field_name("name")
            alias = item.child_by_field_name("alias") or name
            yield alias.text.decode(), remote, name.text.decode(), package
        elif item.type == "identifier" and item.parent.type in {"import_clause", "namespace_import"}:
            symbol = "*" if item.parent.type == "namespace_import" else "default"
            yield item.text.decode(), remote, symbol, package


def commonjs(node, path):
    """Only literal require calls with an unambiguous binding."""
    if node.named_child_count != 1:
        return
    binding = node.named_children[0]
    key, value = binding.child_by_field_name("name"), binding.child_by_field_name("value")
    if not key or not value or value.type != "call_expression":
        return
    fn, args = value.child_by_field_name("function"), value.child_by_field_name("arguments")
    if not fn or fn.text != b"require" or not args or args.named_child_count != 1:
        return
    spec = args.named_children[0]
    if spec.type != "string":
        return
    specifier = spec.text.decode()[1:-1]
    remote, package = js_source(specifier, path)
    implicit = not PurePosixPath(specifier).suffix
    if key.type == "identifier":
        yield key.text.decode(), remote, "*", package, implicit
    elif key.type == "object_pattern":
        for item in key.named_children:
            if item.type == "shorthand_property_identifier_pattern":
                yield item.text.decode(), remote, item.text.decode(), package, implicit
            elif item.type == "pair_pattern":
                alias, name = item.child_by_field_name("value"), item.child_by_field_name("key")
                if alias and name and alias.type == "identifier":
                    yield alias.text.decode(), remote, name.text.decode(), package, implicit


def example_units(text, path):
    parser = _new_ts_parser(PurePosixPath(path).suffix.lower())
    if not parser:
        return
    root = parser.parse(text.encode()).root_node
    if root.has_error:
        return
    for expr in walk(root):
        if expr.type != "call_expression":
            continue
        fn = expr.child_by_field_name("function")
        if not fn or fn.type != "identifier" or fn.text not in (b"it", b"test"):
            continue
        yield Unit(expr.start_point[0] + 1, expr.end_point[0] + 1, frozenset(),
                   identifiers(expr), "method")


def usage(node):
    calls, members = [], []
    for expr in walk(node):
        if expr.type == "method_invocation":
            receiver = expr.child_by_field_name("object")
            name = expr.child_by_field_name("name")
            if name and (not receiver or receiver.type == "this"):
                calls.append((name.text.decode(), name.start_point[0] + 1))
            elif name and receiver.type == "identifier":
                members.append((receiver.text.decode(), name.text.decode()))
        elif expr.type == "call_expression":
            fn = expr.child_by_field_name("function")
            if fn and fn.type == "identifier":
                calls.append((fn.text.decode(), fn.start_point[0] + 1))
        elif expr.type == "member_expression":
            obj, key = expr.child_by_field_name("object"), expr.child_by_field_name("property")
            if obj and key and obj.type in {"identifier", "this"}:
                members.append((obj.text.decode(), key.text.decode()))
                if obj.type == "this" and expr.parent.type == "call_expression":
                    calls.append((key.text.decode(), key.start_point[0] + 1))
    return tuple(calls), tuple(members)


def declarations(text, path):
    parser = _new_ts_parser(PurePosixPath(path).suffix.lower())
    if not parser:
        return []
    root = parser.parse(text.encode()).root_node
    if root.has_error:
        return []
    units = []
    base = java_adapter.source_root(root, path) if path.endswith(".java") else None

    def visit(parent, owner=""):
        for outer in parent.named_children:
            node = outer.child_by_field_name("declaration") if outer.type == "export_statement" else outer
            if node is None or node.type in {"comment", "line_comment", "block_comment", "empty_statement"}:
                continue
            start, end = outer.start_point[0] + 1, outer.end_point[0] + 1
            name = node.child_by_field_name("name")
            names = {name.text.decode()} if name else set()
            if node.type == "import_declaration":
                item = java_adapter.imported(node.text.decode(), base, path)
                if item:
                    symbol, remote = item
                    units.append(Unit(start, end, frozenset([symbol]), frozenset(), "import",
                                      remote=remote, symbol=symbol))
                elif "*" in node.text.decode():
                    units.append(Unit(start, end, frozenset(), frozenset(), "wildcard"))
                continue
            if node.type == "import_statement":
                source = node.child_by_field_name("source")
                implicit = bool(source and not PurePosixPath(source.text.decode()[1:-1]).suffix)
                for local, remote, symbol, package in js_imports(node, path):
                    units.append(Unit(start, end, frozenset([local]), frozenset(), "import",
                                      remote=remote, symbol=symbol, package=package, directory_import=implicit))
                continue
            if node.type in {"lexical_declaration", "variable_declaration"}:
                imports = list(commonjs(node, path))
                if imports:
                    for local, remote, symbol, package, implicit in imports:
                        units.append(Unit(start, end, frozenset([local]), frozenset(), "import",
                                          remote=remote, symbol=symbol, package=package, directory_import=implicit))
                    continue
            default = outer.type == "export_statement" and any(c.type == "default" for c in outer.children)
            if node.type in _CLASSES and name:
                body = node.child_by_field_name("body")
                if body:
                    cls = name.text.decode()
                    refs = frozenset().union(*(identifiers(c) for c in node.named_children if c != body))
                    units.append(Unit(start, body.start_point[0] + 1, frozenset(names), refs, "class", cls,
                                      default_export=default))
                    visit(body, cls)
                    continue
            kind = "statement"
            if node.type in _METHODS:
                kind = "method"
            elif node.type in _FIELDS:
                kind = "field"
                for part in node.named_children:
                    if part.type == "variable_declarator":
                        key = part.child_by_field_name("name")
                        if key:
                            names.update(identifiers(key))
                        value = part.child_by_field_name("value")
                        if value and value.type in {"arrow_function", "function_expression"}:
                            kind = "method"
            calls, members = usage(node)
            units.append(Unit(start, end, frozenset(names), identifiers(node) - names, kind, owner,
                              calls=calls, members=members, default_export=default))

    visit(root)
    return units
