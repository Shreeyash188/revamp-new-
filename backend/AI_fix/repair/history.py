"""Ephemeral evidence. Never log rejected code or share diagnostics across providers."""
from dataclasses import dataclass, field
from hashlib import sha256

from .. import deadline, privacy


@dataclass
class History:
    source_id: str
    sanitizer: privacy.Sanitizer
    budget: deadline.Budget | None = field(default_factory=deadline.current)
    models: list[tuple[bool, str]] = field(default_factory=list)
    diagnostics: list[tuple[str, str]] = field(default_factory=list)
    rejected: dict[str, str] = field(default_factory=dict)
    candidates: int = 0
    structured: bool = False
    scanner_blocked: bool = False

    def key(self, text):
        return sha256((self.source_id + text).encode()).hexdigest()

    def record(self, category, diagnostic):
        with privacy.protect():
            safe = self.sanitizer.clean(diagnostic)[:2600]
        self.diagnostics.append((category, safe))
        return safe
