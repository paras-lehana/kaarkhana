"""LLM transport rules that need no network: reading a 429 body, routing the judge to high-quota models."""

from kaarkhana.llm import LIGHT_MODELS, LLMConfig, quota_kind

DAILY = ('{"error": {"code": 429, "message": "Quota exceeded ... Generate content requests per day limit exceeded on '
         'Free Tier.\\nPlease retry in 21h26m18.89126707s.", "details": [{"violations": [{"quotaId": '
         '"GenerateRequestsPerDayPerProjectPerModel-FreeTier", "quotaValue": "20"}]}]}}')
MINUTE = ('{"error": {"code": 429, "message": "Quota exceeded. Please retry in 17.5s.", "details": [{"violations": '
          '[{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"}]}]}}')


def test_daily_quota_is_recognised_with_its_wait():
    daily, wait = quota_kind(DAILY)
    assert daily
    assert round(wait) == 21 * 3600 + 26 * 60 + 19


def test_minute_quota_is_not_daily():
    daily, wait = quota_kind(MINUTE)
    assert not daily
    assert wait == 17.5


def test_unknown_body_gives_no_hint():
    assert quota_kind("") == (False, 0.0)


def test_judge_role_uses_light_models_and_writers_use_main_list():
    cfg = LLMConfig("u", "k", ("strong", "lite"), "replay", 4.1, LIGHT_MODELS)
    assert cfg.models_for("align") == LIGHT_MODELS
    assert cfg.models_for("implement") == ("strong", "lite")
    assert LLMConfig("u", "k", ("strong",), "replay", 4.1).models_for("align") == ("strong",)


def test_replay_matches_a_request_whose_runner_output_changed(tmp_path):
    import json

    from kaarkhana.llm import LLM, _key, mask_volatile

    cfg = LLMConfig("u", "", ("strong", "lite"), "replay", 4.1, LIGHT_MODELS)
    recorded = {"models": ["strong", "lite"], "temperature": 0.1, "max_tokens": 32000, "reasoning_effort": "medium",
                "messages": [{"role": "user", "content": "FAILED t.py::test_a - <obj at 0x7f3a9c2b1d90>\n"
                                                         "=== 1 failed, 4 passed in 1.23s ==="}]}
    (tmp_path / f"{_key(recorded)}.json").write_text(
        json.dumps({"role": "implement", "request": recorded, "text": "PATCH", "model": "strong", "usage": {}}),
        encoding="utf-8")
    now = "FAILED t.py::test_a - <obj at 0x7f00deadbeef>\n=== 1 failed, 4 passed in 0.98s ==="
    reply = LLM(cfg, tmp_path).chat("implement", [{"role": "user", "content": now}], temperature=0.1)
    assert reply.text == "PATCH" and reply.cached
    assert mask_volatile("in 1.23s") == mask_volatile("in 0.98s")
    assert mask_volatile("R1 returns 3") == "R1 returns 3"


def test_spent_daily_quota_is_skipped_even_after_a_late_success(tmp_path):
    import time

    from kaarkhana.llm import LLM

    llm = LLM(LLMConfig("u", "k", ("strong", "lite"), "record", 4.1), tmp_path)
    llm._cool_until["strong"] = time.time() + 24 * 3600  # daily quota spent
    llm._strikes["strong"] = 0  # an in-flight request succeeded afterwards
    assert llm._wait_for("strong") is None
    llm._cool_until["lite"] = time.time() + 30  # per-minute limit: wait it out
    assert 0 < llm._wait_for("lite") <= 30
    assert llm._wait_for("fresh") == 0.0
