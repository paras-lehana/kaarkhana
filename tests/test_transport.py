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
