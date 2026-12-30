"""Read-only configuration audit for prospective AI Fix providers."""
import json
import os

from .. import privacy


# These are expected destinations, never additions to the deployment allowlist.
ENDPOINTS = {
    "NVIDIA": "https://integrate.api.nvidia.com/v1",
    "SANDBASE": "https://api.sandbase.ai/v1",
    "NUMES": "https://api.numes.ai/api/v1",
    "TOKENROUTER": "https://api.tokenrouter.com/v1",
    "ZRO": "https://zro.moonmath.ai/v1",
}


def inventory():
    """Report configuration only. Never return credentials or probe endpoints."""
    report = {}
    for name, expected in ENDPOINTS.items():
        base = os.getenv(name + "_BASE_URL", "").strip().rstrip("/")
        if not base or not os.getenv(name + "_API_KEY", "").strip():
            state = "missing"
        elif base != expected:
            state = "wrong_endpoint"
        elif privacy.public_origin(base) == "blocked":
            state = "blocked"
        else:
            state = "configured"
        report[name.lower()] = state
    return report


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(".env")
    print(json.dumps(inventory(), indent=2))
