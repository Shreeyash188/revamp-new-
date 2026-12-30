"""Require a passing baseline before attributing failures to an edit."""
import os
import re
import time

from . import build, isolation
from ..verification_policy import publish


def evaluate(image, path, original, candidate, progress):
    if not image:
        if os.getenv("AI_FIX_BUILD") != "1":
            return "skipped", "Isolated project tests are disabled. Runtime behavior has not been tested."
        if not os.getenv("AI_FIX_BUILD_REGISTRY"):
            return "skipped", "No test image registry configured. Runtime behavior has not been tested."
        return "skipped", "No usable test image pinned to this commit. Check the build registry."
    runs = []

    def run(edited):
        started = time.monotonic()
        outcome = isolation.run(image, build.request(path, original, candidate if edited else None))
        elapsed = round(1000 * (time.monotonic() - started))
        label = "Patched" if edited else "Original"
        # Never pass worker output, test names, paths or source to the client.
        summary = f"{label} {elapsed} ms"
        if isinstance(outcome, bytes) and re.fullmatch(rb"[0-9a-f]{64}:[1-9][0-9]{0,6}", outcome):
            digest, count = outcome.decode("ascii").split(":")
            summary += f", {count} completed, suite {digest[:12]}"
        runs.append(summary)
        return outcome

    status, detail = compare(run, progress)
    return status, f"{detail} ({', '.join(runs)})"


def compare(run, progress):
    progress("baseline")
    baseline = run(False)
    if baseline == 124:
        return "timeout", "Baseline tests timed out"
    if baseline == 21:
        return "skipped", "No complete focused baseline for this file. Review test discovery and skipped tests."
    if baseline == 22:
        return "skipped", "Docker is unavailable. The isolated test worker could not start."
    if baseline == 23:
        return "fail", "Snapshot source differs from the scanned file. Patch withheld."
    if baseline == 24:
        return "skipped", "TypeScript compiler unavailable for the configured project."
    if baseline == 25:
        return "skipped", "The package declares a build but no reviewed offline build command is configured."
    if baseline == 27:
        return "skipped", "Isolated worker startup failed. Check the pinned image and sandbox runtime."
    if baseline in (10, 11, 12):
        step = {10: "build", 11: "focused tests", 12: "type check"}[baseline]
        return "error", f"Original {step} failed. Cannot attribute this failure to the edit."
    if not isinstance(baseline, bytes) or not baseline:
        return "error", "Original build or focused tests incomplete. No regression conclusion."
    progress("testing")
    patched = run(True)
    if patched == baseline:
        return "pass", "Original and patched versions passed the same focused tests."
    if isinstance(patched, bytes):
        return "error", "Focused test coverage changed. Review required."
    return {
        124: ("timeout", "Patched tests timed out"),
        10: ("fail", "Patch broke the module build"),
        11: ("fail", "Patch failed focused tests"),
        12: ("fail", "Patch failed the project type check"),
        13: ("fail", "Patch failed a required regression test"),
        23: ("fail", "Patched workspace failed the scanned source integrity check"),
        26: ("error", "Required regression tests did not complete"),
        27: ("error", "Patched worker could not start"),
        21: ("error", "The patched run did not complete the same focused tests."),
    }.get(patched, ("error", "Patched build or focused tests incomplete"))


def apply(result, status, detail):
    result.checks["project_tests"] = status
    result.check_details["project_tests"] = detail
    publish(result)
