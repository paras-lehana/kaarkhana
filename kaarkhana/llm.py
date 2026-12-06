"""One door for every model call: OpenAI-compatible chat, failover, rate guard and a record/replay cassette.

Responsibility: send chat requests, cache each exchange by content hash, replay offline for byte-identical reruns.
Boundary: no prompt building and no parsing beyond `extract_json`; stages own their prompts.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GEMINI_OPENAI_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
# Free tier only. The strongest models the free tier serves come first; the lite models take over when one is
# overloaded (503) or its daily quota is spent (429 PerDay). Measured 2026-12-06: the pro models have no free quota;
# gemini-3-flash-preview allows only 20 requests a day; the lite models allow 500 a day each.
DEFAULT_MODELS = ("gemini-4-hydrogen", "gemini-3.6-flash", "gemini-3-flash-preview", "gemini-3.5-flash-lite",
                  "gemini-3.1-flash-lite")
# Roles that run on the high-quota models only, so the strong models' small daily quota goes to writing
# (ideas, statements, tests, code). The fairness judge answers a checklist, which the lite models do well.
LIGHT_ROLES = frozenset({"align"})
LIGHT_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
# Spacing per model, from the free tier's requests per minute (preview models: 10/min; lite: 15/min).
MODEL_INTERVAL_S = {"gemini-3-flash-preview": 6.2, "gemini-4-hydrogen": 6.2, "gemini-3.6-flash": 6.2}
# Reasoning effort per pipeline role (OpenAI-compatible `reasoning_effort`). Writing code and choosing features get
# more thought; statements, tests and the checklist judge are bounded so output is never starved of tokens.
ROLE_EFFORT = {"ideate": "medium", "implement": "medium"}
# A cool-down longer than this is never slept through: the model is skipped until it ends.
MAX_COOL_WAIT_S = 120.0


class ReplayMiss(RuntimeError):
    """Raised in replay mode when a request has no recorded answer."""


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: str
    models: tuple[str, ...]  # first is primary, the rest are failovers
    mode: str  # live | record | replay
    min_interval_s: float  # per-model spacing; 4.1 s keeps a 15 requests/minute free tier safe
    light_models: tuple[str, ...] = ()  # models for LIGHT_ROLES; empty = the main list

    @staticmethod
    def from_env() -> LLMConfig:
        def names(var: str, default: tuple[str, ...]) -> tuple[str, ...]:
            return tuple(m.strip() for m in os.environ.get(var, ",".join(default)).split(",") if m.strip())

        return LLMConfig(
            base_url=os.environ.get("KK_LLM_BASE_URL", GEMINI_OPENAI_URL).rstrip("/"),
            api_key=os.environ.get("KK_LLM_API_KEY") or os.environ.get("GEMINI_FREE_TIER_KEY", ""),
            models=names("KK_LLM_MODELS", DEFAULT_MODELS),
            mode=os.environ.get("KK_LLM_MODE", "record"),
            min_interval_s=float(os.environ.get("KK_LLM_MIN_INTERVAL", "4.1")),
            light_models=names("KK_LLM_LIGHT_MODELS", LIGHT_MODELS),
        )

    def models_for(self, role: str) -> tuple[str, ...]:
        return self.light_models if role in LIGHT_ROLES and self.light_models else self.models


@dataclass
class Reply:
    text: str
    model: str
    cached: bool
    seconds: float
    usage: dict[str, Any]


class LLM:
    """Thread-safe chat client with a cassette at `<cassette_dir>/<sha256>.json`."""

    def __init__(self, config: LLMConfig, cassette_dir: Path) -> None:
        self.cfg = config
        self.dir = cassette_dir
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._last_call: dict[str, float] = {}
        self._cool_until: dict[str, float] = {}  # model -> time before which it is skipped (after a 429)
        self._strikes: dict[str, int] = {}  # consecutive 429s; 4 means the daily quota is gone for this run
        self.calls: list[dict[str, Any]] = []  # provenance log, one row per request
        self._index: dict[str, Path] | None = None  # replay: masked key -> cassette file

    # -- public -----------------------------------------------------------------------------------
    def chat(self, role: str, messages: list[dict[str, str]], *, temperature: float = 0.2,
             max_tokens: int = 32000) -> Reply:
        """Send one chat request. `role` names the pipeline stage (it also sets the reasoning effort).

        Thinking models count hidden reasoning tokens against `max_tokens`; a 16k cap once cut a statement in half
        after ~15k reasoning tokens, hence the higher cap and an explicit effort per role."""
        effort = ROLE_EFFORT.get(role, "low")
        models = self.cfg.models_for(role)
        request = {"models": list(models), "messages": messages, "temperature": temperature,
                   "max_tokens": max_tokens, "reasoning_effort": effort}
        key = _key(request)
        exact = path = self.dir / f"{key}.json"
        if self.cfg.mode == "record" and not path.exists():  # reuse an answer to an equivalent earlier request
            path = self._replay_index().get(_key(_masked(request)), path)
        # Replay is exact only: a record run stores every answer it served under the request's own key, so a miss
        # here means the pipeline asked something different, and it must fail loudly, not serve a look-alike.
        if path.exists() and self.cfg.mode in ("record", "replay"):
            rec = json.loads(path.read_text(encoding="utf-8"))
            reply = Reply(rec["text"], rec["model"], True, 0.0, rec.get("usage", {}))
            if self.cfg.mode == "record" and path != exact:
                # Served by the masked lookup: store it under this request's own key too, so a replay of THIS run
                # finds exactly the answer this run used (the masked index may hold several candidates).
                alias = {**rec, "role": role, "request": request, "served_from": path.stem}
                exact.write_text(json.dumps(alias, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        elif self.cfg.mode == "replay":
            misses = self.dir.parent / "replay-misses"  # the request that found no answer, to diff with the record
            misses.mkdir(exist_ok=True)
            (misses / f"{key}.json").write_text(json.dumps({"role": role, "request": request}, ensure_ascii=False,
                                                           indent=1), encoding="utf-8", newline="\n")
            raise ReplayMiss(f"no cassette entry {key[:12]} for stage '{role}' (request saved in {misses.name}/)")
        else:
            reply = self._live(models, messages, temperature, max_tokens, effort)
            if self.cfg.mode == "record":
                rec = {"role": role, "request": request, "text": reply.text, "model": reply.model,
                       "usage": reply.usage}
                path.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
        with self._lock:
            self.calls.append({"role": role, "key": key[:16], "model": reply.model, "cached": reply.cached,
                               "seconds": round(reply.seconds, 2), "usage": reply.usage})
        return reply

    def _replay_index(self) -> dict[str, Path]:
        """Masked request key -> cassette file, for record mode only (replay is exact). Test-runner output that is
        fed back to the model (pytest's "in 1.23s", memory addresses, temp-dir counters, hash-ordered assertion
        detail) differs between runs; a resumed record run matches on everything else."""
        with self._lock:
            if self._index is None:
                self._index = {}
                # Oldest first, so the newest answer to an equivalent request wins: the one the last run used.
                for f in sorted(self.dir.glob("*.json"), key=lambda p: (p.stat().st_mtime, p.name)):
                    rec = json.loads(f.read_text(encoding="utf-8"))
                    if "request" in rec:
                        self._index[_key(_masked(rec["request"]))] = f
            return self._index

    # -- transport --------------------------------------------------------------------------------
    def _live(self, models: tuple[str, ...], messages: list[dict[str, str]], temperature: float, max_tokens: int,
              effort: str) -> Reply:
        """Strongest model first. A rate-limit 429 makes the caller WAIT for that model (quality over speed); only
        an overload (503), a timeout or an exhausted daily quota moves the request to the next model."""
        if not self.cfg.api_key:
            raise RuntimeError("no API key: set KK_LLM_API_KEY (or GEMINI_FREE_TIER_KEY), or use KK_LLM_MODE=replay")
        errors: list[str] = []
        for sweep in range(2):  # a second sweep over every model after a pause, for short overload spikes
            if sweep:
                time.sleep(20.0)
            for model in models:
                wait = self._wait_for(model)
                if wait is None:
                    continue
                if wait > 0:
                    time.sleep(wait)
                send_effort = effort
                for attempt in range(3):
                    self._pace(model)
                    t0 = time.time()
                    try:
                        data = self._post(model, messages, temperature, max_tokens, send_effort)
                        text = data["choices"][0]["message"].get("content") or ""
                        if not text.strip():
                            raise ValueError("empty completion")
                        with self._lock:
                            self._strikes[model] = 0
                        return Reply(text, model, False, time.time() - t0, data.get("usage", {}))
                    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, ValueError, KeyError) as exc:
                        code = getattr(exc, "code", None)
                        daily, wait = quota_kind(_error_body(exc)) if code == 429 else (False, 0.0)
                        errors.append(f"{model}#{attempt}: {code or type(exc).__name__}"
                                      + (" daily quota" if daily else ""))
                        print(f"[{time.strftime('%H:%M:%S')}]   llm retry {errors[-1]} after {time.time() - t0:.0f}s",
                              file=sys.stderr, flush=True)
                        if code == 429:  # per-minute limit: wait and retry here; daily quota gone: next model
                            with self._lock:
                                self._strikes[model] = 4 if daily else self._strikes.get(model, 0) + 1
                                exhausted = self._strikes[model] >= 4
                                pause = min(max(wait, 10.0), 90.0) if wait else 65.0
                                self._cool_until[model] = time.time() + (24 * 3600.0 if exhausted else pause)
                            if exhausted:
                                break
                            time.sleep(pause)
                            continue
                        if code == 400 and send_effort:
                            send_effort = ""  # a model without reasoning control: ask again without it
                            continue
                        if code in (400, 401, 403, 404):
                            break  # not retryable on this model
                        if code == 503 and attempt >= 1:
                            break  # overloaded: let the next model take it
                        time.sleep(4.0 * (attempt + 1))
        raise RuntimeError("all models failed: " + "; ".join(errors[-8:]))

    def _wait_for(self, model: str) -> float | None:
        """Seconds to wait before using `model`, or None to skip it. A short cool-down (a per-minute limit) is
        waited out; a long one (a spent daily quota) means skip, even if a request that was already in flight
        succeeded afterwards and reset the strike count (that once put every worker to sleep for 24 hours)."""
        with self._lock:
            cool = self._cool_until.get(model, 0.0) - time.time()
        if cool > MAX_COOL_WAIT_S:
            return None
        return max(cool, 0.0)

    def _post(self, model: str, messages: list[dict[str, str]], temperature: float, max_tokens: int,
              effort: str = "") -> dict:
        payload: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature,
                                   "max_tokens": max_tokens}
        if effort:
            payload["reasoning_effort"] = effort
        body = json.dumps(payload).encode()
        req = urllib.request.Request(f"{self.cfg.base_url}/chat/completions", data=body, method="POST",
                                     headers={"Authorization": f"Bearer {self.cfg.api_key}",
                                              "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=300) as resp:  # noqa: S310 - fixed https endpoint
            return json.loads(resp.read().decode())

    def _pace(self, model: str) -> None:
        """Space calls per model so the free tier's requests-per-minute limit is never hit."""
        while True:
            with self._lock:
                spacing = max(self.cfg.min_interval_s, MODEL_INTERVAL_S.get(model, 0.0))
                wait = self._last_call.get(model, 0.0) + spacing - time.time()
                if wait <= 0:
                    self._last_call[model] = time.time()
                    return
            time.sleep(wait)


def _key(request: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(request, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


_VOLATILE = (
    (re.compile(r"\b\d+(?:\.\d+)?s\b"), "<T>s"),  # pytest durations: "in 1.23s", "0.01s call"
    (re.compile(r"\b\d+:\d\d:\d\d\b"), "<T>"),  # long-run durations "(0:01:05)"
    (re.compile(r"0x[0-9a-fA-F]{6,}"), "0x<ADDR>"),  # object reprs
    (re.compile(r"pytest-\d+"), "pytest-<N>"),  # tmp_path counters
    (re.compile(r"results-[0-9a-f]{6}"), "results-<ID>"),
)


def mask_volatile(text: str) -> str:
    for pattern, repl in _VOLATILE:
        text = pattern.sub(repl, text)
    return text


# pytest's assertion detail ("E   Differing items: {'a': 1} != {'a': 2}") lists dict and set items in hash order,
# which varied between runs until the workbench pinned PYTHONHASHSEED; the lookup key ignores those lines, so a
# record run can still reuse an answer recorded before the pin. Replay never uses this key.
_ASSERT_DETAIL = re.compile(r"^E\s.*\n?", re.MULTILINE)


def _lookup_text(text: str) -> str:
    return _ASSERT_DETAIL.sub("", mask_volatile(text))


def _masked(request: dict[str, Any]) -> dict[str, Any]:
    return {**request, "messages": [{**m, "content": _lookup_text(m.get("content", ""))}
                                    for m in request.get("messages", [])]}


def _error_body(exc: Exception) -> str:
    try:
        return exc.read().decode(errors="replace") if hasattr(exc, "read") else ""
    except (OSError, ValueError):
        return ""


_RETRY_IN = re.compile(r"retry in (?:(\d+)h)?(?:(\d+)m)?(\d+(?:\.\d+)?)s", re.IGNORECASE)


def quota_kind(body: str) -> tuple[bool, float]:
    """Read a 429 body: (is the daily quota gone, seconds the server asks us to wait).

    The free tier answers both limits with 429; only the body tells a per-minute limit (wait a little) from a
    per-day one (this model is done until midnight Pacific, so move on at once instead of waiting)."""
    daily = "PerDay" in body or "per day" in body.lower()
    m = _RETRY_IN.search(body)
    wait = (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + float(m.group(3))) if m else 0.0
    return daily, wait


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)


def extract_json(text: str) -> Any:
    """Parse the first JSON object or array in a model reply (fenced or bare)."""
    for chunk in [m.group(1) for m in _FENCE.finditer(text)] + [text]:
        chunk = chunk.strip()
        pairs = sorted((("{", "}"), ("[", "]")), key=lambda p: (chunk.find(p[0]) == -1, chunk.find(p[0])))
        for opener, closer in pairs:  # the outermost bracket comes first: a bare list is not its first element
            start, end = chunk.find(opener), chunk.rfind(closer)
            if start != -1 and end > start:
                try:
                    return json.loads(chunk[start:end + 1])
                except json.JSONDecodeError:
                    continue
    raise ValueError("no JSON found in model reply")


def extract_block(text: str, lang: str) -> str:
    """Return the content of the ```<lang> fenced block, or the whole text if there is none.

    A markdown statement carries its own fenced examples (```python ... ``` and bare ``` output blocks), so a
    markdown block runs to the LAST bare fence in the reply; a code block runs to the first bare fence.
    """
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if re.match(rf"^\s*```{re.escape(lang)}\s*$", ln)), None)
    if start is None:
        return text.strip() + "\n"
    closers = [i for i in range(start + 1, len(lines)) if lines[i].strip() == "```"]
    if not closers:
        end = len(lines)
    elif lang in ("markdown", "md"):
        end = closers[-1]
    else:
        end = closers[0]
    return "\n".join(lines[start + 1:end]).strip() + "\n"
