import json

import pytest

from aie.llm import Budget, BudgetExceeded, FakeLLM, Gemini, QuotaExhausted


def test_budget_limits():
    for limit, spend in (("dollars", (1, 0)), ("tokens", (0, 10))):
        b = Budget(**{limit: 1})
        b.check()
        b.add(*spend)
        with pytest.raises(BudgetExceeded):
            b.check()
    b = Budget(calls=2)
    b.add(0, 0)
    b.check()
    b.add(0, 0)
    with pytest.raises(BudgetExceeded):
        b.check()
    now = [0.0]
    b = Budget(seconds=10, clock=lambda: now[0])
    now[0] = 11
    with pytest.raises(BudgetExceeded):
        b.check()


class Replies:
    def __init__(self, *replies):
        self.replies = list(replies)

    def post(self, url, json, headers):
        assert "k-secret" not in url + str(json)
        return self.replies.pop(0)


class Reply:
    def __init__(self, status, data):
        self.status_code, self.data, self.text = status, data, json.dumps(data)

    def json(self):
        return self.data


GOOD = Reply(200, {"candidates": [{"content": {"role": "model", "parts": [
    {"functionCall": {"name": "f", "args": {}}, "thoughtSignature": "sig"}]}}],
    "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 100, "thoughtsTokenCount": 50}})


def gemini(*replies):
    return Gemini(key="k-secret", model="gemini-3.5-flash-lite", rpm=60000, client=Replies(*replies),
                  sleep=lambda s: None)


def test_model_turn_is_returned_unchanged_and_priced():
    out = gemini(Reply(429, {"retryDelay": "1s"}), Reply(503, {}), GOOD).generate("s", [], [])
    assert out["content"]["parts"][0]["thoughtSignature"] == "sig"
    assert out["cost"] == pytest.approx((1000 * 0.30 + 150 * 2.50) / 1e6)


def test_daily_quota_pauses_and_unknown_model_is_refused():
    with pytest.raises(QuotaExhausted):
        gemini(Reply(429, {"quotaId": "GenerateRequestsPerDayPerProject"})).generate("s", [], [])
    with pytest.raises(ValueError):
        Gemini(key="k", model="unpriced").cost(1, 1)


def test_fake_model_is_marked():
    assert FakeLLM(None).real is False and Gemini(key="k").real is True


def test_spaces_around_the_key_are_ignored():
    assert Gemini(key=" k ").key == "k"


def test_a_transport_error_is_not_reported_with_the_key():
    import httpx

    class Broken:
        def post(self, *a, **k):
            raise httpx.ConnectError("header k-secret")

    with pytest.raises(QuotaExhausted) as failure:
        Gemini(key="k-secret", rpm=60000, client=Broken(), sleep=lambda s: None).generate("s", [], [])
    assert "k-secret" not in str(failure.value)
