"""Offline retrieval controls. Score selected evidence, not model correctness."""
import json
from collections import OrderedDict
from unittest.mock import patch

from .. import verification
from ..context import budget, builder, index


CASES = [
    ("python_import", "src/view.py", "from .policy import check\ndef view(x): return check(x)",
     {"src/policy.py": "def check(x): return x == 42\ndef unrelated(): return 0"}, "x == 42", ""),
    ("typescript_import", "src/view.ts", 'import {check} from "./policy";\nfunction view(x:number){return check(x)}',
     {"src/policy.ts": "export function check(x:number){return x===42}\nfunction unrelated(){}"}, "x===42", ""),
    ("python_package", "src/view.py", "from .policy import check\ndef view(x): return check(x)",
     {"src/policy/__init__.py": "def check(x): return x == 42"}, "x == 42", ""),
    ("typescript_directory", "src/view.ts", 'import {check} from "./policy";\nfunction view(x:number){return check(x)}',
     {"src/policy/index.ts": "export function check(x:number){return x===42}"}, "x===42", ""),
    ("authorization", "src/view.py",
     "from .audit import log\nfrom .format import display\nfrom .access import authorize\n"
     "def view(x): return log(display(authorize(x)))",
     {"src/access.py": "def authorize(x): return x.role == 'member'"}, "x.role", "CWE-862"),
    ("helper_dependency", "src/view.py", "from .policy import check\ndef view(x): return check(x)",
     {"src/policy.py": "def check(x): return valid(x)\ndef valid(x): return x == 42\ndef unrelated(): pass"},
     "x == 42", ""),
]


def run():
    cases = {}
    with patch.object(index, "_files", OrderedDict()), patch.object(builder, "_units", wraps=builder._units) as parse:
        for name, path, source, files, expected, cwe in CASES:
            reads = []
            def read(p):
                reads.append(p)
                return files.get(p)
            ctx = builder.build_context(source, path, verification.FindingRef(start_line=len(source.splitlines())),
                                        read_related=read, cwe=cwe,
                                        index=index.for_revision("fixture", "owner", name, "a"*40))
            cases[name] = dict(found=expected in ctx.snippet, reads=len(reads),
                               unrelated="unrelated" in ctx.snippet,
                               bounded=budget.estimate(ctx.snippet) <= budget.LIMITS[ctx.tier])
        return dict(cases=cases, parses=parse.call_count)


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
