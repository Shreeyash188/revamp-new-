"""Strict response boundary. Never expose provider prose as an error."""

REASONS = {
    "need_context": "Additional context requested for this finding.",
    "multi_file": "Multiple files require developer review.",
    "defer": "Fix deferred to a developer.",
    "dependency": "A new dependency requires developer review.",
}


class Review(Exception):
    def __init__(self, action):
        self.action = action
        super().__init__(REASONS[action])


class Incomplete(Exception):
    pass


def validate(data, fingerprint):
    if not isinstance(data, dict):
        return None, "Expected a JSON object"
    if "source_fingerprint" in data and data["source_fingerprint"] != fingerprint:
        return None, "Source fingerprint mismatch"
    if "action" in data:
        action = data["action"]
        reason = data.get("reason")
        if (action in ("need_context", "multi_file", "defer")
                and isinstance(reason, str) and reason.strip() and data.get("edits", []) == []
                and not data.keys() - {"action", "reason", "edits", "source_fingerprint"}):
            raise Review(action)
        return None, "Invalid abstention"
    if data.keys() - {"source_fingerprint", "analysis", "explanation", "edits", "confidence"}:
        return None, "Unexpected response fields"
    if any(not isinstance(data.get(k, ""), str) for k in ("analysis", "explanation")):
        return None, "Invalid explanation"
    edits = data.get("edits")
    if not isinstance(edits, list) or not edits:
        return None, "Expected a nonempty edits array"
    cleaned = []
    for edit in edits:
        normalized = normalize(edit)
        if normalized is None:
            return None, "Invalid search, replacement or edit location"
        cleaned.append(normalized)
    return cleaned, None


def normalize(edit):
    searches = {"search", "original_code", "original_snippet"}
    replacements = {"replace", "fixed_code", "fixed_snippet"}
    if not isinstance(edit, dict) or edit.keys() - searches - replacements - {"method", "anchor"}:
        return None
    keys = edit.keys()
    if len(keys & searches) != 1 or len(keys & replacements) != 1:
        return None
    search = edit[next(iter(keys & searches))]
    replace = edit[next(iter(keys & replacements))]
    if not isinstance(search, str) or not search.strip() or not isinstance(replace, str):
        return None
    if "anchor" in edit and (type(edit["anchor"]) is not int or edit["anchor"] < 1):
        return None
    if "method" in edit and (not isinstance(edit["method"], str) or not edit["method"].strip()):
        return None
    return dict(search=search, replace=replace, **{k: edit[k] for k in keys & {"anchor", "method"}})
