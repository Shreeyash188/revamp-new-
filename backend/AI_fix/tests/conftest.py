# Local diagnostic scripts contact providers at import time.
collect_ignore = ["test_live_fix.py", "test_key_check.py", "test_chat_path.py", "test_groq.py"]

import pytest


@pytest.fixture(autouse=True, scope="session")
def isolated_diagnostics(tmp_path_factory):
    from backend.AI_fix import failure_log
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(failure_log, "PATH", tmp_path_factory.mktemp("ai-fix") / "failures.jsonl")
        yield
