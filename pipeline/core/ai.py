"""Every AI text call goes through here: the model menu, retries, quota
handling, the free-first research chain, web-search grounding, and token
usage logging.

Three entry points:
    call_text(model, prompt, max_tokens, label)        plain generation
    call_search(model, prompt, label, allowed_domains)  generation grounded in live web search
    call_cheap(prompt, max_tokens, label)               small utility calls on CHEAP_MODEL
"""

import csv
import logging
import os
import re
import time

import pipeline_config as cfg
from core.util import now_iso

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

try:
    from google import genai
    from google.genai import types as genai_types
except ImportError:
    genai = None
    genai_types = None


MAX_RETRIES = 3
RETRY_WAIT = 10

AUTO = {
    "key": "0", "provider": "auto", "model": "auto",
    "name": "Auto (free Gemini first, paid OpenAI only when free quota runs out)",
    "description": "", "reasoning": False, "free_tier": False,
}

# Token usage goes here when a step calls set_usage_log().
_USAGE_LOG = None

# A daily quota does not come back until midnight Pacific, so once a model
# reports it the model is skipped for the rest of this process instead of
# being retried three times per topic. A per-MINUTE limit clears by itself,
# so a model gets exactly one grace retry for that before it is written off.
_QUOTA_DEAD = set()
_MINUTE_RETRIED = set()


# ============================================================
# model menu
# ============================================================

def model_by_key(key):
    key = str(key)
    if key == "0":
        return dict(AUTO)
    if key not in cfg.MODEL_OPTIONS:
        raise SystemExit(f"Unknown model option {key!r}. Valid: 0-{len(cfg.MODEL_OPTIONS)}")
    option = dict(cfg.MODEL_OPTIONS[key])
    option["key"] = key
    return option


def ask_model(title, allow_auto=False):
    print("\n" + "=" * 70)
    print(title)
    print("=" * 70)
    if allow_auto:
        chain = " -> ".join(cfg.MODEL_OPTIONS[k]["name"] for k in cfg.AUTO_CHAIN_KEYS)
        print(f"\n  0) {AUTO['name']}  (RECOMMENDED)\n     tries: {chain}")
    for key, info in cfg.MODEL_OPTIONS.items():
        print(f"\n  {key}) {info['name']}\n     {info['description']}")
    first = 0 if allow_auto else 1
    while True:
        raw = input(f"\nChoice ({first}-{len(cfg.MODEL_OPTIONS)}): ").strip()
        if raw == "0" and allow_auto:
            return dict(AUTO)
        if raw in cfg.MODEL_OPTIONS:
            chosen = model_by_key(raw)
            print(f"Selected: {chosen['name']} ({chosen['model']})")
            return chosen
        print("Invalid choice.")


def resolve_model(value, title, allow_auto=False):
    """--model flag value, or an interactive menu when it is missing."""
    if value not in (None, ""):
        if str(value) == "0" and not allow_auto:
            raise SystemExit("Auto (0) is only available for research.")
        return model_by_key(value)
    return ask_model(title, allow_auto)


def check_key(provider):
    if provider == "openai" and not cfg.OPENAI_API_KEY:
        raise RuntimeError("OPENAI_API_KEY is not set.")
    if provider == "gemini" and not cfg.GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY is not set.")
    if provider == "xai" and not cfg.XAI_API_KEY:
        raise RuntimeError("XAI_API_KEY is not set.")


# ============================================================
# usage logging
# ============================================================

def set_usage_log(path):
    global _USAGE_LOG
    _USAGE_LOG = path if cfg.LOG_TOKEN_USAGE else None


def _record_usage(label, provider, model, input_tokens, output_tokens):
    total = (input_tokens or 0) + (output_tokens or 0)
    print(f"    [tokens] {model}: in={input_tokens} out={output_tokens} total={total}")
    if not _USAGE_LOG:
        return
    try:
        new_file = not os.path.exists(_USAGE_LOG)
        os.makedirs(os.path.dirname(_USAGE_LOG), exist_ok=True)
        with open(_USAGE_LOG, "a", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            if new_file:
                writer.writerow(["time", "label", "provider", "model",
                                 "input_tokens", "output_tokens"])
            writer.writerow([now_iso(), label, provider, model,
                             input_tokens or 0, output_tokens or 0])
    except OSError:
        pass  # accounting must never break a run


# ============================================================
# provider calls (one attempt each)
# ============================================================

def _openai_call(model_option, prompt, max_tokens, label, reasoning_effort=None,
                 allowed_domains=None, search=False):
    if OpenAI is None:
        raise RuntimeError("openai package missing: python -m pip install -U openai")
    client = OpenAI(api_key=cfg.OPENAI_API_KEY)
    kwargs = {}
    if reasoning_effort and model_option.get("reasoning"):
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if search:
        tool = {"type": "web_search"}
        if allowed_domains:
            # Enforced API-side: the model cannot even see results outside
            # this list, which is far stronger than asking it nicely.
            tool["filters"] = {"allowed_domains": list(allowed_domains)}
        kwargs["tools"] = [tool]
    response = client.responses.create(
        model=model_option["model"],
        input=[{"role": "user", "content": prompt}],
        max_output_tokens=max_tokens,
        **kwargs,
    )
    usage = getattr(response, "usage", None)
    if usage is not None:
        _record_usage(label, "openai", model_option["model"],
                      getattr(usage, "input_tokens", None),
                      getattr(usage, "output_tokens", None))
    if not response.output_text:
        status = getattr(response, "status", "unknown")
        raise RuntimeError(
            f"OpenAI returned no text (status={status}). With status=incomplete "
            "the usual cause is a reasoning model spending its whole token budget "
            "on hidden reasoning - raise max tokens or lower the reasoning effort."
        )
    return response.output_text.strip()


def _gemini_call(model_option, prompt, max_tokens, label, search=False):
    if genai is None:
        raise RuntimeError("google-genai package missing: python -m pip install -U google-genai")
    logging.getLogger("google.genai").setLevel(logging.ERROR)
    client = genai.Client(api_key=cfg.GEMINI_API_KEY)
    config = None
    if search:
        # Gemini grounding has no API-level domain filter - the reliable
        # source list is enforced only through the prompt on this path.
        config = genai_types.GenerateContentConfig(
            tools=[genai_types.Tool(google_search=genai_types.GoogleSearch())],
            max_output_tokens=max_tokens,
        )
    response = client.models.generate_content(
        model=model_option["model"], contents=prompt, config=config,
    )
    usage = getattr(response, "usage_metadata", None)
    if usage is not None:
        _record_usage(label, "gemini", model_option["model"],
                      getattr(usage, "prompt_token_count", None),
                      getattr(usage, "candidates_token_count", None))
    if not response.text:
        raise RuntimeError("Gemini returned no text.")
    return response.text.strip()


def _xai_call(model_option, prompt, max_tokens, label, reasoning_effort=None, search=False):
    if OpenAI is None:
        raise RuntimeError("openai package missing (xAI uses it): python -m pip install -U openai")
    client = OpenAI(api_key=cfg.XAI_API_KEY, base_url="https://api.x.ai/v1")
    kwargs = {}
    if reasoning_effort and model_option.get("reasoning"):
        kwargs["reasoning"] = {"effort": reasoning_effort}
    if search:
        # UNVERIFIED request shape for xAI live search. If this errors, the
        # shape is wrong - nothing else in the pipeline is.
        kwargs["extra_body"] = {"search_parameters": {"mode": "on"}}
    response = client.responses.create(
        model=model_option["model"],
        input=[{"role": "user", "content": prompt}],
        max_output_tokens=max_tokens,
        **kwargs,
    )
    usage = getattr(response, "usage", None)
    if usage is not None:
        _record_usage(label, "xai", model_option["model"],
                      getattr(usage, "input_tokens", None),
                      getattr(usage, "output_tokens", None))
    if not response.output_text:
        raise RuntimeError("xAI returned no text.")
    return response.output_text.strip()


# ============================================================
# quota handling
# ============================================================

def _looks_like_quota(exc):
    text = str(exc).lower()
    return any(k in text for k in ("429", "quota", "rate limit", "resource_exhausted", "exceeded"))


def _looks_like_daily_quota(exc):
    text = str(exc).lower()
    return any(k in text for k in ("perday", "per day", "limit: 0"))


def _suggested_wait(exc, default=RETRY_WAIT, cap=60):
    """Gemini's 429 carries its own hint ("retryDelay': '28s'" / "retry in
    28.3s"); honour it instead of guessing."""
    text = str(exc)
    for pattern in (r"retryDelay\W{0,4}(\d+(?:\.\d+)?)s", r"retry in (\d+(?:\.\d+)?)s"):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return min(cap, max(1, int(float(match.group(1))) + 1))
    return default


def is_quota_dead(model_option):
    return model_option["model"] in _QUOTA_DEAD


def _single(model_option, prompt, max_tokens, label, reasoning_effort=None,
            search=False, allowed_domains=None):
    """One model, its own retry loop, no fallback to anything else."""
    provider = model_option["provider"]
    model = model_option["model"]
    if model in _QUOTA_DEAD:
        raise RuntimeError(f"{model_option['name']}: quota already exhausted this run - skipped.")
    check_key(provider)

    last_error = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            print(f"    {label} - {model_option['name']} (attempt {attempt}/{MAX_RETRIES})...")
            if provider == "openai":
                result = _openai_call(model_option, prompt, max_tokens, label,
                                      reasoning_effort, allowed_domains, search)
            elif provider == "gemini":
                result = _gemini_call(model_option, prompt, max_tokens, label, search)
            elif provider == "xai":
                result = _xai_call(model_option, prompt, max_tokens, label,
                                   reasoning_effort, search)
            else:
                raise RuntimeError(f"Unknown provider {provider!r}")
            _MINUTE_RETRIED.discard(model)
            return result
        except Exception as exc:
            last_error = exc
            print(f"    {label} - error (attempt {attempt}/{MAX_RETRIES}): {exc}")
            if _looks_like_quota(exc):
                if _looks_like_daily_quota(exc) or model in _MINUTE_RETRIED:
                    _QUOTA_DEAD.add(model)
                    print(f"    {label} - {model_option['name']} quota exhausted; "
                          "not trying it again this run.")
                    break
                _MINUTE_RETRIED.add(model)
                wait = _suggested_wait(exc)
                print(f"    {label} - probably a per-minute limit, one more try in {wait}s...")
                time.sleep(wait)
                continue
            if attempt < MAX_RETRIES:
                time.sleep(RETRY_WAIT * attempt)
    raise last_error


def _chain(options, prompt, max_tokens, label, reasoning_effort=None,
           search=False, allowed_domains=None):
    last_error = None
    for index, option in enumerate(options, 1):
        if is_quota_dead(option):
            last_error = RuntimeError(f"{option['name']}: quota exhausted")
            continue
        try:
            check_key(option["provider"])
        except Exception as exc:
            print(f"    {label} - chain {index}/{len(options)} ({option['name']}) skipped: {exc}")
            last_error = exc
            continue
        try:
            return _single(option, prompt, max_tokens, label, reasoning_effort,
                           search, allowed_domains)
        except Exception as exc:
            last_error = exc
            if index < len(options):
                print(f"    {label} - moving on to {options[index]['name']}...")
    raise RuntimeError(f"Every model in the chain failed -> {last_error}")


# ============================================================
# public entry points
# ============================================================

def call_text(model_option, prompt, max_tokens, label, reasoning_effort=None):
    if model_option["provider"] == "auto":
        chain = [model_by_key(k) for k in cfg.AUTO_CHAIN_KEYS]
        return _chain(chain, prompt, max_tokens, label, reasoning_effort)
    return _single(model_option, prompt, max_tokens, label, reasoning_effort)


def call_search(model_option, prompt, label, allowed_domains=None, max_tokens=12000):
    """Generation grounded in live web search.

    Auto: the AUTO_CHAIN_KEYS chain. Manual pick with RESEARCH_TRY_FREE_FIRST:
    free-tier models first, then the pick, then the other paid models - so one
    topic does not die because one model had a bad minute."""
    if model_option["provider"] == "auto":
        chain = [model_by_key(k) for k in cfg.AUTO_CHAIN_KEYS]
        return _chain(chain, prompt, max_tokens, label, search=True,
                      allowed_domains=allowed_domains)
    if not cfg.RESEARCH_TRY_FREE_FIRST:
        return _single(model_option, prompt, max_tokens, label, search=True,
                       allowed_domains=allowed_domains)
    free = [model_by_key(k) for k, v in cfg.MODEL_OPTIONS.items()
            if v.get("free_tier") and k != model_option.get("key")]
    paid = [model_by_key(k) for k in cfg.PAID_FALLBACK_KEYS if k != model_option.get("key")]
    return _chain(free + [model_option] + paid, prompt, max_tokens, label,
                  search=True, allowed_domains=allowed_domains)


def call_cheap(prompt, max_tokens, label, fallback_model=None):
    """Small utility call. CHEAP_MODEL on OpenAI when a key exists, otherwise
    the run's own model with reasoning switched off."""
    if cfg.OPENAI_API_KEY and OpenAI is not None:
        option = {"provider": "openai", "model": cfg.CHEAP_MODEL, "name": cfg.CHEAP_MODEL,
                  "reasoning": False, "key": "cheap"}
        return _single(option, prompt, max_tokens, label)
    if fallback_model is None:
        raise RuntimeError("No OPENAI_API_KEY for the cheap utility model and no "
                           "fallback model given.")
    return call_text(fallback_model, prompt, max_tokens, label, reasoning_effort="none")


def cheap_available(fallback_model=None):
    return bool(cfg.OPENAI_API_KEY and OpenAI is not None) or fallback_model is not None


# ============================================================
# output cleaning
# ============================================================

def clean_fences(text):
    text = (text or "").strip()
    text = re.sub(r"^```(?:\w+)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()


def parse_json_object(text):
    """First {...} object in a model reply, fences and chatter stripped.
    Raises ValueError when there is none."""
    import json
    cleaned = clean_fences(text)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise ValueError("no JSON object in reply")
    return json.loads(cleaned[start:end + 1])
