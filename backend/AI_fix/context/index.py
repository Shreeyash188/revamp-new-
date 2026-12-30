"""Incremental, revision-scoped declaration index. Never retain source or prompts."""
from collections import OrderedDict
from hashlib import sha256
import os
import re
import threading
import time

from .project import safe_path


_files = OrderedDict()
_lock = threading.Lock()
MAX_FILES = 128
TTL = 300


def for_revision(user, owner, repo, commit):
    if (os.getenv("AI_FIX_CONTEXT_INDEX", "1") == "0" or not all((user, owner, repo))
            or not re.fullmatch(r"[a-fA-F0-9]{40}", commit or "")):
        return None
    return Revision((user, owner, repo, commit))


def _prune():
    now = time.monotonic()
    for key in list(_files):
        if _files[key][0] <= now:
            del _files[key]


class Revision:
    def __init__(self, scope):
        self.scope = scope
        self.hits = 0

    def units(self, path, text, parse):
        if not safe_path(path) or len(path) > 512 or len(text) > 65536:
            return parse(text, path)
        key = self.scope, path
        digest = sha256(text.encode()).digest()
        with _lock:
            _prune()
            cached = _files.get(key)
            if cached and cached[1] == digest:
                _files.move_to_end(key)
                self.hits += 1
                return cached[2]
        units = tuple(parse(text, path))
        weight = sum(len(u.refs) + len(u.calls) + len(u.members) + len(u.names) for u in units)
        with _lock:
            _files.pop(key, None)
            if units and len(units) <= 256 and weight <= 1024:
                _files[key] = time.monotonic() + TTL, digest, units
                while len(_files) > MAX_FILES:
                    _files.popitem(last=False)
        return units

    def callers(self, path, symbol):
        """Only direct named imports with a corresponding call, including aliases."""
        with _lock:
            _prune()
            files = [(other, digest, units) for (scope, other), (_, digest, units) in _files.items()
                     if scope == self.scope and other != path]
        for other, digest, units in sorted(files):
            aliases = {name for u in units if u.kind == "import" and u.remote == path
                       and u.symbol == symbol for name in u.names}
            if not aliases:
                continue
            aliases = {alias for alias in aliases if sum(alias in u.names for u in units) == 1}
            numbers = {n for u in units for name, n in u.calls if name in aliases}
            if numbers:
                yield other, digest, sorted(numbers)[:3]
