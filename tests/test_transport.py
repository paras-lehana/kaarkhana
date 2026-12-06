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


def test_replay_is_exact_only(tmp_path):
    import json

    import pytest

    from kaarkhana.llm import LLM, ReplayMiss, _key

    old = {"models": ["strong"], "temperature": 0.1, "max_tokens": 32000, "reasoning_effort": "medium",
           "messages": [{"role": "user", "content": "=== 1 failed in 1.23s ==="}]}
    (tmp_path / f"{_key(old)}.json").write_text(
        json.dumps({"role": "implement", "request": old, "text": "PATCH", "model": "strong", "usage": {}}),
        encoding="utf-8")
    llm = LLM(LLMConfig("u", "", ("strong",), "replay", 4.1), tmp_path)
    assert llm.chat("implement", old["messages"], temperature=0.1).text == "PATCH"
    with pytest.raises(ReplayMiss):  # a look-alike request is a divergence, never silently served
        llm.chat("implement", [{"role": "user", "content": "=== 1 failed in 0.98s ==="}], temperature=0.1)


def test_record_mode_reuses_a_request_whose_runner_output_changed(tmp_path):
    import json

    from kaarkhana.llm import LLM, _key, mask_volatile

    cfg = LLMConfig("u", "", ("strong", "lite"), "record", 4.1, LIGHT_MODELS)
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


def test_record_mode_stores_a_masked_hit_under_the_request_s_own_key(tmp_path):
    import json

    from kaarkhana.llm import LLM, _key

    old = {"models": ["strong"], "temperature": 0.1, "max_tokens": 32000, "reasoning_effort": "medium",
           "messages": [{"role": "user", "content": "=== 1 failed in 1.23s ==="}]}
    (tmp_path / f"{_key(old)}.json").write_text(
        json.dumps({"role": "implement", "request": old, "text": "PATCH", "model": "strong", "usage": {}}),
        encoding="utf-8")
    llm = LLM(LLMConfig("u", "", ("strong",), "record", 4.1), tmp_path)
    reply = llm.chat("implement", [{"role": "user", "content": "=== 1 failed in 0.98s ==="}], temperature=0.1)
    assert reply.text == "PATCH" and reply.cached
    new = {**old, "messages": [{"role": "user", "content": "=== 1 failed in 0.98s ==="}]}
    alias = json.loads((tmp_path / f"{_key(new)}.json").read_text(encoding="utf-8"))
    assert alias["text"] == "PATCH" and alias["request"] == new and alias["served_from"] == _key(old)


def test_record_mode_reuses_the_newest_answer_when_only_hash_ordered_detail_changed(tmp_path):
    """The strict replay of `sample` missed one implement prompt: pytest listed a dict's differing items in another
    order. A record run must reuse the answer the last run used, and only for that kind of difference."""
    import json
    import os

    from kaarkhana.llm import LLM, _key

    def req(text):
        return {"models": ["strong"], "temperature": 0.1, "max_tokens": 32000, "reasoning_effort": "medium",
                "messages": [{"role": "user", "content": text}]}

    head = "def f(a, b):\n    return a != b\n\n```\nFAILED t.py::test_info\n"
    run_order = head + "E     {'commands': {}} != {'commands': {'x': 1}}\nE     {'params': []} != {'params': [1]}\n"
    for name, text, answer, age in (("older", run_order, "OLD PATCH", 100), ("newer", run_order, "RUN PATCH", 50)):
        path = tmp_path / f"{name}.json"  # two recordings of the same request, from two runs
        path.write_text(json.dumps({"role": "implement", "request": req(text), "text": answer, "model": "strong",
                                    "usage": {}}), encoding="utf-8")
        os.utime(path, (1_000_000 - age, 1_000_000 - age))
    llm = LLM(LLMConfig("u", "", ("strong",), "record", 4.1), tmp_path)
    seed0 = head + "E     {'params': []} != {'params': [1]}\nE     {'commands': {}} != {'commands': {'x': 1}}\n"
    reply = llm.chat("implement", [{"role": "user", "content": seed0}], temperature=0.1)
    assert reply.text == "RUN PATCH" and reply.cached
    assert (tmp_path / f"{_key(req(seed0))}.json").exists()  # stored under its own key for an exact replay
    code_changed = seed0.replace("return a != b", "return a == b")  # a code line is never ignored
    assert _key(req(code_changed)) not in {p.stem for p in tmp_path.glob("*.json")}
    from kaarkhana.llm import _masked
    assert _key(_masked(req(code_changed))) != _key(_masked(req(seed0)))


def test_runner_output_is_stable_before_anyone_slices_it():
    from kaarkhana.workbench import stable_output

    a = "x" * 50 + "\n=== 9 failed, 2425 passed in 63.08s (0:01:03) ===\n<obj at 0x7f3a9c2b1d90> pytest-12"
    b = "x" * 50 + "\n=== 9 failed, 2425 passed in 103.21s (0:01:43) ===\n<obj at 0x7f00deadbeef> pytest-7"
    assert stable_output(a)[-60:] == stable_output(b)[-60:]  # a fixed-size tail no longer shifts
    assert stable_output("assert parse('5s') == 5") == "assert parse('5s') == 5"  # a feature's own text survives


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
