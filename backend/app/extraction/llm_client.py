"""The only code that talks to a model: one OpenAI-compatible chat call, with bounded retries.

Gemini (default) and Groq both accept this request format, so the provider is a setting, not code.

A circuit breaker opens after two failed extractions in a row and keeps runs off the model for
60 seconds, so a provider outage costs one slow run, not every run.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time

import httpx

from ..config import settings

BREAKER_THRESHOLD = 2
BREAKER_SECONDS = 60.0
MAX_RETRY_WAIT = 5.0
OPTIONAL_PARAMS = ("response_format", "reasoning_effort")   # dropped once if the provider answers 400

log = logging.getLogger("extraction.llm")

transport: httpx.BaseTransport | None = None      # tests inject a mock transport here
_lock = threading.Lock()
_failures = 0
_open_until = 0.0


class ModelError(Exception):
    """`code` is recorded on the run as the fallback reason."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


def breaker_open() -> bool:
    return time.monotonic() < _open_until


def record_success() -> None:
    global _failures
    with _lock:
        _failures = 0


def record_failure() -> None:
    global _failures, _open_until
    with _lock:
        _failures += 1
        if _failures >= BREAKER_THRESHOLD:
            _open_until = time.monotonic() + BREAKER_SECONDS


def reset_breaker() -> None:
    global _failures, _open_until
    with _lock:
        _failures, _open_until = 0, 0.0


def _provider_message(resp: httpx.Response) -> str:
    """The provider's own error text, shortened. Used in logs and reason messages; never contains the key."""
    try:
        body = resp.json()
        if isinstance(body, list) and body:
            body = body[0]
        err = body.get("error", body) if isinstance(body, dict) else body
        text = err.get("message", "") if isinstance(err, dict) else str(err)
    except ValueError:
        text = resp.text
    return " ".join(str(text).split())[:240]


def _payload(llm, messages: list[dict]) -> dict:
    payload = {"model": llm.model_id, "messages": messages, "temperature": 0,
               "response_format": {"type": "json_object"}}
    if llm.provider == "gemini":
        payload["max_tokens"] = settings.MODEL_MAX_TOKENS
        if settings.MODEL_REASONING_EFFORT:
            payload["reasoning_effort"] = settings.MODEL_REASONING_EFFORT
    else:
        payload["max_completion_tokens"] = settings.MODEL_MAX_TOKENS
    return payload


def _text(content) -> str:
    """Some providers return the answer as a list of text parts instead of one string."""
    if isinstance(content, list):
        content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content if isinstance(content, str) else ""


def chat(messages: list[dict]) -> tuple[str, dict]:
    """Returns (assistant text, metadata). Raises ModelError with a reason code."""
    llm = settings.llm()
    if llm is None:
        raise ModelError("NO_API_KEY", "No model API key is set.")
    payload = _payload(llm, messages)
    url = llm.base_url.rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {llm.api_key}"}
    try:
        with httpx.Client(transport=transport, timeout=settings.MODEL_TIMEOUT_SECONDS) as client:
            for attempt in (1, 2):
                resp = client.post(url, json=payload, headers=headers)
                if resp.status_code == 429:
                    try:
                        wait = float(resp.headers.get("retry-after", "99"))
                    except ValueError:
                        wait = 99.0
                    if attempt == 1 and wait <= MAX_RETRY_WAIT:
                        time.sleep(wait)
                        continue
                    raise ModelError("RATE_LIMITED", "The model provider is rate limiting requests.")
                if resp.status_code == 400 and attempt == 1 and any(k in payload for k in OPTIONAL_PARAMS):
                    log.warning("provider refused the request (%s); retrying without %s",
                                _provider_message(resp), ", ".join(OPTIONAL_PARAMS))
                    for k in OPTIONAL_PARAMS:                 # some models refuse JSON mode or a thinking setting
                        payload.pop(k, None)
                    continue
                if resp.status_code in (401, 403):
                    raise ModelError("AUTH_ERROR", "The model provider rejected the API key.")
                if resp.status_code == 404:
                    raise ModelError("MODEL_NOT_FOUND", f"The provider does not know the model '{llm.model_id}'.")
                if resp.status_code >= 400:
                    raise ModelError("PROVIDER_ERROR", f"The model provider answered HTTP {resp.status_code}: "
                                                       f"{_provider_message(resp)}")
                body = resp.json()
                choice = body["choices"][0]
                content = _text(choice["message"].get("content"))
                if choice.get("finish_reason") == "length":
                    raise ModelError("OUTPUT_TRUNCATED", "The model's answer was cut off at the token limit.")
                if not content.strip():
                    raise ModelError("INVALID_JSON", "The model returned an empty answer.")
                return content, {"model": body.get("model") or llm.model_id, "provider": llm.provider,
                                 "usage": body.get("usage", {})}
    except httpx.TimeoutException as exc:
        raise ModelError("TIMEOUT", f"The model did not answer within {settings.MODEL_TIMEOUT_SECONDS:.0f} seconds.") from exc
    except httpx.HTTPError as exc:
        raise ModelError("PROVIDER_ERROR", f"The model provider could not be reached ({type(exc).__name__}).") from exc
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise ModelError("PROVIDER_ERROR", "The model provider returned an unexpected response.") from exc
    raise ModelError("RATE_LIMITED", "The model provider is rate limiting requests.")


def list_models() -> list[str]:
    """Model ids the configured key can use. For the `check` command only; the pipeline never calls this."""
    llm = settings.llm()
    if llm is None:
        raise ModelError("NO_API_KEY", "No model API key is set.")
    try:
        with httpx.Client(transport=transport, timeout=settings.MODEL_TIMEOUT_SECONDS) as client:
            resp = client.get(llm.base_url.rstrip("/") + "/models", headers={"Authorization": f"Bearer {llm.api_key}"})
        if resp.status_code in (401, 403):
            raise ModelError("AUTH_ERROR", "The model provider rejected the API key.")
        if resp.status_code >= 400:
            raise ModelError("PROVIDER_ERROR", f"HTTP {resp.status_code}: {_provider_message(resp)}")
        return sorted(str(m.get("id", "")).removeprefix("models/") for m in resp.json().get("data", []))
    except httpx.HTTPError as exc:
        raise ModelError("PROVIDER_ERROR", f"The model provider could not be reached ({type(exc).__name__}).") from exc
    except (ValueError, AttributeError, TypeError) as exc:
        raise ModelError("PROVIDER_ERROR", "The model provider returned an unexpected response.") from exc


def parse_json(content: str) -> dict:
    """The JSON object in a model answer, tolerating reasoning tags and code fences around it."""
    text = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise ModelError("INVALID_JSON", "The model did not return a JSON object.")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as exc:
        raise ModelError("INVALID_JSON", "The model returned JSON that does not parse.") from exc
    if not isinstance(data, dict):
        raise ModelError("INVALID_JSON", "The model did not return a JSON object.")
    return data
