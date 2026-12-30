from backend.AI_fix.pipeline import (  # noqa: E402
    ProviderRateLimitError, chat_completion, make_openai_compatible_generator,
    resolve_base_url,
)

class FakeResp:
    def __init__(self, status, payload=None, text=""):
        self.status_code = status
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    def __init__(self, resp):
        self.resp = resp
        self.calls = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=True):
        self.calls.append({"url": url, "headers": headers, "json": json})
        return self.resp


def test_client_regressions(monkeypatch):
    monkeypatch.setattr("backend.AI_fix.pipeline.time.sleep", lambda _: None)
    monkeypatch.setenv("AI_FIX_ALLOWED_BASE_URLS",
                       "https://opencode.ai/inference/openai/v1,http://localhost:11434/v1,https://api.groq.com/openai/v1")
    monkeypatch.delenv("AI_FIX_BASE_URL", raising=False)
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS" if cond else "FAIL", name, extra))

    OK = FakeResp(200, {"choices": [{"message": {"content": '{"edits": []}'}}]})

    # --- 1. happy path + URL composition + auth header -------------------------
    s = FakeSession(OK)
    content = chat_completion(
        [{"role": "user", "content": "hi"}], "deepseek-v4.1-flash-free", "sk-test",
        base_url="https://opencode.ai/inference/openai/v1", session=s,
    )
    check("client: parses content", content == '{"edits": []}', repr(content))
    check("client: url = base + /chat/completions",
          s.calls[0]["url"] == "https://opencode.ai/inference/openai/v1/chat/completions",
          s.calls[0]["url"])
    check("client: bearer header", s.calls[0]["headers"]["Authorization"] == "Bearer sk-test")
    check("client: model passed", s.calls[0]["json"]["model"] == "deepseek-v4.1-flash-free")
    check("client: temperature low", s.calls[0]["json"]["temperature"] <= 0.2,
          str(s.calls[0]["json"]["temperature"]))

    # --- 2. trailing slash tolerated -------------------------------------------
    s = FakeSession(OK)
    chat_completion([], "m", "k", base_url="http://localhost:11434/v1/", session=s)
    check("client: trailing slash tolerated",
          s.calls[0]["url"] == "http://localhost:11434/v1/chat/completions", s.calls[0]["url"])

    # --- 3. 429 -> ProviderRateLimitError --------------------------------------
    try:
        chat_completion([], "m", "k", session=FakeSession(FakeResp(429)))
        check("client: 429 raises", False)
    except ProviderRateLimitError:
        check("client: 429 raises", True)

    # --- 4. 401 -> clear auth error --------------------------------------------
    try:
        chat_completion([], "m", "k", session=FakeSession(FakeResp(401)))
        check("client: 401 raises", False)
    except RuntimeError as e:
        check("client: 401 raises", "API key" in str(e), str(e))

    # --- 5. 404 -> model not found ---------------------------------------------
    try:
        chat_completion([], "nope", "k", session=FakeSession(FakeResp(404)))
        check("client: 404 raises", False)
    except RuntimeError as e:
        check("client: 404 raises", "model not found" in str(e), str(e))

    # --- 6. max_tokens -> max_completion_tokens fallback ------------------------
    class SequenceSession:
        def __init__(self):
            self.calls = []

        def post(self, url, headers=None, json=None, timeout=None, allow_redirects=True):
            self.calls.append(json)
            if len(self.calls) == 1:
                return FakeResp(400, {"error": {"message": "max_tokens is not supported"}})
            return OK


    seq = SequenceSession()
    chat_completion([], "m", "k", session=seq)
    check("client: retries with max_completion_tokens",
          len(seq.calls) == 2 and "max_completion_tokens" in seq.calls[1], str(seq.calls))

    # --- 7. base url resolution precedence -------------------------------------
    monkeypatch.setenv("AI_FIX_BASE_URL", "https://opencode.ai/inference/openai/v1/")
    check("resolve: env used", resolve_base_url() == "https://opencode.ai/inference/openai/v1",
          resolve_base_url())
    check("resolve: explicit wins", resolve_base_url("http://localhost:11434/v1/")
          == "http://localhost:11434/v1")
    monkeypatch.delenv("AI_FIX_BASE_URL")
    check("resolve: default groq", resolve_base_url() == "https://api.groq.com/openai/v1",
          resolve_base_url())

    # --- 8. generator single-key path ------------------------------------------
    s = FakeSession(OK)
    gen = make_openai_compatible_generator(single_api_key="sk-x",
                                           base_url="https://opencode.ai/inference/openai/v1",
                                           session=s)
    out = gen("deepseek-v4.1-flash-free", [{"role": "user", "content": "x"}])
    check("generator: single key works", out == '{"edits": []}', repr(out))

    # --- 9. generator without key raises (never hangs) -------------------------
    try:
        make_openai_compatible_generator(single_api_key=None, session=FakeSession(OK))("m", [])
        check("generator: no key raises", False)
    except RuntimeError as e:
        check("generator: no key raises", "no API key" in str(e), str(e))

    # --- 10. generator retries 429 then succeeds -------------------------------
    class FlakySession:
        def __init__(self):
            self.n = 0

        def post(self, url, headers=None, json=None, timeout=None, allow_redirects=True):
            self.n += 1
            return FakeResp(429) if self.n == 1 else OK


    flaky = FlakySession()
    gen = make_openai_compatible_generator(single_api_key="sk-x", session=flaky, max_retries=3)
    out = gen("m", [])
    check("generator: retries after 429", out == '{"edits": []}' and flaky.n == 2,
          f"n={flaky.n}")

    assert not [r for r in results if r[0] == "FAIL"]
