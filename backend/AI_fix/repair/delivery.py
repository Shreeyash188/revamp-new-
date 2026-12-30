"""Request-local candidate selection. Only fixed messages and check states leave the request."""
from ..verification_policy import REQUIRED


MESSAGES = {
    "unused": "Another attempt finished before this response was evaluated.",
    "timeout": "The provider timed out. Retry when the provider is available.",
    "deadline": "The request ran out of time before validation finished.",
    "incomplete_response": "The provider stopped before completing the edit.",
    "rate_limit": "The request limit was reached. Wait before retrying.",
    "paused": "The provider is temporarily paused. Retry later.",
    "unavailable": "The provider is unavailable. Retry later.",
    "billing": "The provider rejected the request. Check the account quota.",
    "provider": "The model request failed before an edit was received.",
    "parse": "The response did not contain a valid structured edit. Request another attempt.",
    "companion": "The related edit did not match a permitted declaration or failed validation. Both edits were withheld.",
    "apply": "The edit could not be matched to the scanned source. Check the selected lines.",
    "placeholder": "The edit touched a masked value. Review the affected lines manually.",
    "duplicate": "The provider repeated a previously rejected edit.",
    "dependency": "The change requires an unapproved import. Review project dependencies.",
    "guardrails": "The edit failed the change safety checks. Review the proposed scope.",
    "verification": "The patch failed a required check and was withheld.",
    "incomplete": "Some checks could not finish. Review the patch manually.",
    "passed": "The patch passed the source checks.",
    "need_context": "The provider needs more context. Review related declarations.",
    "multi_file": "The fix requires changes across files. Review them together.",
    "defer": "The provider could not propose a safe single-file edit.",
    "context_limit": "The relevant source exceeded the model context limit.",
    "privacy": "Source protection stopped this attempt.",
    "project_failed": "The patch failed the build or behavior tests and was withheld.",
}


class Delivery:
    def __init__(self):
        self.entries = []
        self.candidates = {}
        self.rejection = None

    def start(self, role):
        entry = dict(role=role, outcome="unused", checks={}, selected=False)
        self.entries.append(entry)
        return entry

    def checked(self, entry, verification):
        entry["checks"] = dict(verification.checks)
        if "fail" in verification.checks.values():
            self.rejection = verification
            entry["outcome"] = "verification"

    def invalidate(self, candidate):
        self.candidates = {key: item for key, item in self.candidates.items()
                           if item.candidate != candidate}

    def keep(self, entry, result):
        if not result.candidate or not result.diff or "fail" in result.checks.values():
            return
        result.delivery_entry = entry
        entry["outcome"] = "passed" if result.status == "verified" else "incomplete"
        # A second check of identical source supersedes the earlier snapshot.
        key = result.diff if result.patch_strategy == "multi_file" else result.candidate
        self.candidates[key] = result

    def finish(self, result, attempts, *, behavior_retry=False):
        def rank(candidate):
            return (candidate.status == "verified",
                    sum(candidate.checks.get(k) == "pass" for k in REQUIRED),
                    candidate.checks.get("finding_removed") == "pass",
                    candidate.delivery_entry["role"] == "primary")

        candidates = list(self.candidates.values())
        if result.status == "rate_limited":
            # A denied optional retry cannot authorize any more calls. Keep only
            # a previously checked, review-only result from this request.
            candidates = [c for c in candidates if behavior_retry and c.status == "unverified"
                          and c.checks.get("source_contract") == "review_required"
                          and all(c.checks.get(k) == "pass" for k in REQUIRED)
                          and "fail" not in c.checks.values()]
        if candidates:
            result, *remaining = sorted(candidates, key=rank, reverse=True)
            result.alternatives = remaining
            result.delivery_entry["selected"] = True
        elif self.rejection and not result.checks:
            result.checks = dict(self.rejection.checks)
            result.check_details = dict(self.rejection.details)
        for entry in self.entries:
            entry["message"] = MESSAGES[entry["outcome"]]
            if entry["outcome"] == "incomplete" and entry["checks"].get("source_contract") == "review_required":
                entry["message"] = ("Behavior needs manual review. Check the original and proposed outputs."
                                    if entry["selected"] else "Behavior review requested a different edit.")
            if entry["outcome"] == "apply":
                entry["message"] = {
                    "conflict": "The edit matched multiple locations or overlapped another edit.",
                    "target_not_found": "The edit target was absent at the requested source location.",
                    "no_change": "The proposed edit left the source unchanged.",
                }.get(entry.get("reason"), entry["message"])
        if (result.status == "no_fix" and attempts > 1 and self.entries
                and self.entries[-1]["outcome"] in {"parse", "apply", "verification", "duplicate",
                                                    "guardrails", "incomplete_response"}):
            self.entries[-1]["repair"] = "exhausted"
        result.attempts = attempts
        result.attempt_history = self.entries
        return result
