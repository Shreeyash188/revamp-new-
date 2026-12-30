"""Time local verification on synthetic Java controls. No provider or repository access."""
import argparse
import json
import os
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from .. import semgrep_evidence, verification

RULE = "java.spring.security.injection."
CASES = {
    "session": ("java.lang.security.audit.tainted-session-from-http-request.tainted-session-from-http-request",
                "CWE-501", "void save(HttpServletRequest request, Principal authenticated)",
                'String user = request.getParameter("user");\n    request.getSession().setAttribute("user", user);',
                'String user = authenticated.getName();\n    request.getSession().setAttribute("user", user);'),
    "sort": (RULE+"tainted-sql-string.tainted-sql-string", "CWE-89",
             "String list(@RequestParam String column)",
             'return "SELECT id, name FROM records ORDER BY " + column;',
             'switch (column) {\n      case "id": return "SELECT id, name FROM records ORDER BY id";\n'
             '      case "name": return "SELECT id, name FROM records ORDER BY name";\n'
             '      default: throw new IllegalArgumentException();\n    }'),
    "upload": (RULE+"tainted-file-path.tainted-file-path", "CWE-22",
               "File store(@RequestParam MultipartFile part, File root) throws IOException",
               'File output = new File(root, part.getOriginalFilename());\n    part.transferTo(output);\n    return output;',
               'File output = File.createTempFile("upload-", ".bin", root);\n    part.transferTo(output);\n    return output;'),
}


def fixture(name):
    rule, cwe, signature, old, new = CASES[name]
    source = f"class Fixture {{\n  {signature} {{\n    {old}\n  }}\n}}\n"
    return rule, source, source.replace(old, new)


def compare(mode):
    rows = []
    with patch.dict(os.environ, AI_FIX_SEMGREP_MODE=mode):
        for name in CASES:
            rule, original, patched = fixture(name)
            config = verification._single_rule_yaml(rule, "Fixture.java")
            assert config
            start = perf_counter()
            before, after = [semgrep_evidence.run_scan(text, "Fixture.java", rule, config)
                             for text in (original, patched)]
            row = dict(case=name, before=before, after=after, seconds=round(perf_counter()-start, 3))
            print(mode, name, len(before), len(after), row["seconds"], flush=True)
            rows.append(row)
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["standard", "native"])
    mode = parser.parse_args().mode
    rows = compare(mode)
    assert all(len(r["before"]) == 1 and r["after"] == [] for r in rows)
    Path(__file__).with_name(f"phase104-{mode}.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
