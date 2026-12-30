"""Resolve the isolated scanner consistently for scans and AI verification."""
import os
from pathlib import Path
import shutil


def semgrep_executable() -> str | None:
    environment = Path(__file__).resolve().parents[2] / ".venv" / "semgrep"
    binary = environment / ("Scripts/semgrep.exe" if os.name == "nt" else "bin/semgrep")
    if binary.is_file():
        return str(binary)
    return shutil.which("semgrep")
