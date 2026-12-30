"""Offline estimates for heterogeneous provider tokenizers. Never fetch a vocabulary."""
from dataclasses import replace

LIMITS = {"local": 2000, "method": 4000, "framework": 6000, "cross_file": 8000}


def estimate(text):
    return (len(text.encode("utf-8")) + 2) // 3


def fit(ctx, overhead, *, limit=None):
    """Spend the budget on the finding and signature first, then intact nearby lines."""
    available = (LIMITS[ctx.tier] if limit is None else limit) - overhead
    selected = {}
    omitted = False
    for priority, path, number, line in sorted(ctx.rows):
        header = f"[Read-only reference {path}]\n" if path and path not in selected else ""
        cost = estimate(header + line + "\n")
        if cost > available:
            if priority == 0:
                raise ContextTooLarge()
            omitted = True
            continue
        available -= cost
        selected.setdefault(path, {})[number] = line
    chunks = []
    for path, lines in selected.items():
        if path:
            chunks.append(f"[Read-only reference {path}]")
        chunks.extend(lines[n] for n in sorted(lines))
    return replace(ctx, snippet="\n".join(chunks), truncated=omitted,
                   visible={path: frozenset(lines) for path, lines in selected.items()},
                   full_code_included=ctx.full_code_included and not omitted,
                   related_files=sum(bool(path) for path in selected))


class ContextTooLarge(Exception):
    """Even the marked original lines cannot fit safely."""
