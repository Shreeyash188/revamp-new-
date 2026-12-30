"""Run python setup_semgrep.py to install or repair the isolated scanner."""
import os
from pathlib import Path
import subprocess
import venv


def main():
    root = Path(__file__).resolve().parent
    environment = root / ".venv" / "semgrep"
    venv.create(environment, with_pip=True)
    binaries = environment / ("Scripts" if os.name == "nt" else "bin")
    python = binaries / ("python.exe" if os.name == "nt" else "python")
    requirements = root / "backend" / "scanning_repos" / "requirements-semgrep.in"
    subprocess.run([python, "-m", "pip", "install", "-r", requirements], check=True)
    subprocess.run([python, "-m", "pip", "check"], check=True)


if __name__ == "__main__":
    main()
