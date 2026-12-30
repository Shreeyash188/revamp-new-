"""Never use a host build or attach application mounts to a worker."""
import os
import re
from pathlib import Path
import secrets
import shutil
import subprocess
import time

from .. import deadline


def runtime():
    name = os.getenv("AI_FIX_WORKER_RUNTIME", "runsc")
    return name if name in {"runsc", "kata", "kata-runtime"} else None


def _run_job(cmd, payload, timeout, env):
    """Release the worker on cancellation while keeping the hard runtime cap."""
    end = time.monotonic() + timeout
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=env) as process:
        try:
            while True:
                deadline.remaining()
                left = end - time.monotonic()
                if left <= 0:
                    raise deadline.Expired()
                try:
                    output, _ = process.communicate(payload, timeout=min(0.5, left))
                    return subprocess.CompletedProcess(cmd, process.returncode, output)
                except subprocess.TimeoutExpired:
                    payload = None
        finally:
            if process.poll() is None:
                process.kill()


def run(image, payload):
    docker = shutil.which("docker")
    if not docker:
        return 22
    if not image:
        return 20
    sandbox = runtime()
    if not sandbox:
        return 27
    name = "revamp-check-" + secrets.token_hex(12)
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
    cmd = [docker, "run", "--rm", "--pull=never", "--name", name, "-i",
           "--runtime=" + sandbox, "--ipc=private", "--log-driver=none",
           "--ulimit=nofile=1024:1024", "--ulimit=fsize=67108864:67108864",
           "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
           "--user=65534:65534", "--memory=2g", "--memory-swap=2g", "--cpus=2", "--pids-limit=192",
           "--tmpfs=/work:rw,nosuid,nodev,size=1024m,mode=1777",
           "--tmpfs=/tmp:rw,nosuid,nodev,size=128m,mode=1777",
           "-e", "HOME=/work/home", "-e", "GRADLE_USER_HOME=/work/home/.gradle",
           "--entrypoint=/usr/bin/timeout", image, "-k", "2s", "38s", "python3", "-I", "-c", Path(__file__).with_name("functional.py").read_text()]
    try:
        # The route's project stage already reserves publication time.
        timeout = min(40, deadline.remaining() or 40)
        if timeout < 1:
            return 124
        if deadline.current() and deadline.current().background:
            result = _run_job(cmd, payload, timeout, env)
        else:
            result = subprocess.run(cmd, input=payload, timeout=timeout, env=env,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if result.returncode in (125, 126, 127):
            return 27
        if result.returncode:
            return result.returncode
        if not re.fullmatch(rb"[0-9a-f]{64}:[1-9][0-9]{0,6}\r?\n?", result.stdout):
            return 20
        return result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired, deadline.Expired) as exc:
        try:
            subprocess.run([docker, "rm", "-f", name], env=env, timeout=4, capture_output=True)
        except (OSError, subprocess.TimeoutExpired):
            pass
        return 124 if isinstance(exc, (subprocess.TimeoutExpired, TimeoutError)) else 20
