"""Only completed, passing mandatory checks authorize a verified result."""
from dataclasses import dataclass

PASS, FAIL, SKIPPED = "pass", "fail", "skipped"
ERROR, TIMEOUT, NOT_APPLICABLE = "error", "timeout", "not_applicable"
REQUIRED = ("syntax", "finding_removed", "no_new_findings")


@dataclass(frozen=True)
class Check:
    name: str
    status: str = PASS
    detail: str = ""
    required: bool = True

    @property
    def ok(self):
        return self.status == PASS or (not self.required and self.status == NOT_APPLICABLE)


def complete(checks):
    return all(checks.get(name) == PASS for name in REQUIRED)


POLICY_VERSION = "execution-v13"
PUBLIC_REQUIRED = REQUIRED + ("project_tests",)


def evidence(checks):
    return {
        name: {"required": True, "status": checks.get(name, SKIPPED)}
        for name in PUBLIC_REQUIRED + tuple(k for k in ("source_contract", "build", "dependencies", "related_file", "independent_review") if k in checks)
    }


def publish(result):
    """Finalize the scanner's provisional verdict before exposing any code."""
    checks = evidence(result.checks) if result.diff or result.checks else {}
    failed = [name for name, item in checks.items() if item["status"] == FAIL]
    if failed or not result.diff or result.status == "no_fix":
        result.status = "no_fix"
        result.diff = result.original_code = result.fixed_code = result.candidate = ""
        if failed:
            reason = result.check_details.get(failed[0]) or f"{failed[0]} failed"
            result.analysis = result.error = reason
            result.changes_made = [reason]
            result.explanation = ""
    elif result.status != "verified" or any(item["status"] != PASS for item in checks.values()):
        result.status = "unverified"
    return checks


def cacheable(response):
    return bool(response and response.diff and response.success and response.verification_complete
                and response.status == response.verification_level == "verified"
                and response.verification_evidence == evidence(response.checks)
                and all(item["status"] == PASS for item in response.verification_evidence.values()))
