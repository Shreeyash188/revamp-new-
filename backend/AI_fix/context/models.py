from dataclasses import dataclass, field


@dataclass(frozen=True)
class Unit:
    start: int
    end: int
    names: frozenset[str]
    refs: frozenset[str]
    kind: str
    owner: str = ""
    remote: str = ""
    symbol: str = ""
    package: str = ""
    calls: tuple[tuple[str, int], ...] = ()
    members: tuple[tuple[str, str], ...] = ()
    default_export: bool = False
    directory_import: bool = False


@dataclass
class CodeContext:
    file_path: str
    language: str
    region_start: int
    region_end: int
    snippet: str
    full_code_included: bool
    mode: str = "fallback"
    tier: str = "local"
    truncated: bool = False
    related_files: int = 0
    # Prioritized, already sanitized lines. Only the target uses finding markers.
    rows: list[tuple[int, str, int, str]] = field(default_factory=list, repr=False)
    method: str = ""
    visible: dict[str, frozenset[int]] = field(default_factory=dict, repr=False)
    caller_paths: frozenset[str] = frozenset()
    index_hits: int = 0
