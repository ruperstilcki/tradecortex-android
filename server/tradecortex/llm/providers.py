"""LLM provider calls and error classification (SPEC §6.2, §6.3)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum

import httpx

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
TIMEOUT = httpx.Timeout(60.0, connect=10.0)


class ErrorKind(StrEnum):
    RATE_LIMIT = "rate_limit"  # per-minute limit: short cooldown
    DAILY_QUOTA = "daily_quota"  # until the provider's daily reset
    CREDITS = "credits"  # no credits / billing: retry in 24 h
    INVALID = "invalid"  # bad key, unknown model, rejected request: off until edited
    TRANSIENT = "transient"  # 5xx, timeout, network, unusable answer: short cooldown


class LlmError(Exception):
    def __init__(self, kind: ErrorKind, detail: str = "", retry_after_s: float | None = None) -> None:
        super().__init__(f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail[:300]
        self.retry_after_s = retry_after_s


@dataclass(frozen=True)
class ModelSpec:
    provider: str  # gemini | openai
    model: str
    api_key: str
    base_url: str | None = None


@dataclass(frozen=True)
class LlmRequest:
    system: str
    prompt: str
    max_output_tokens: int = 4096


@dataclass(frozen=True)
class LlmResponse:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


async def call_model(http: httpx.AsyncClient, spec: ModelSpec, req: LlmRequest) -> LlmResponse:
    try:
        if spec.provider == "gemini":
            return await _gemini(http, spec, req)
        if spec.provider == "openai":
            return await _openai(http, spec, req)
    except httpx.TimeoutException as e:
        raise LlmError(ErrorKind.TRANSIENT, f"timeout: {e}") from e
    except httpx.HTTPError as e:
        raise LlmError(ErrorKind.TRANSIENT, f"network: {e}") from e
    raise LlmError(ErrorKind.INVALID, f"unknown provider {spec.provider}")


# -- Gemini ------------------------------------------------------------------------------------------


async def _gemini(http: httpx.AsyncClient, spec: ModelSpec, req: LlmRequest) -> LlmResponse:
    body = {
        "systemInstruction": {"parts": [{"text": req.system}]},
        "contents": [{"role": "user", "parts": [{"text": req.prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": req.max_output_tokens,
            "responseMimeType": "application/json",
        },
    }
    r = await http.post(
        GEMINI_URL.format(model=spec.model),
        json=body,
        headers={"x-goog-api-key": spec.api_key},
        timeout=TIMEOUT,
    )
    if r.status_code != 200:
        raise classify_gemini_error(r.status_code, _json(r))
    data = r.json()
    candidates = data.get("candidates") or []
    parts = ((candidates[0].get("content") or {}).get("parts") or []) if candidates else []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if not text.strip():
        reason = candidates[0].get("finishReason") if candidates else (data.get("promptFeedback") or {})
        raise LlmError(ErrorKind.TRANSIENT, f"empty answer ({reason})")
    usage = data.get("usageMetadata") or {}
    return LlmResponse(
        text=text,
        input_tokens=int(usage.get("promptTokenCount") or 0),
        output_tokens=int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
    )


def classify_gemini_error(status: int, body: dict) -> LlmError:
    error = body.get("error") or {}
    message = str(error.get("message") or body)[:300]
    details = error.get("details") or []
    if status == 429:
        quota_ids = [
            str(v.get("quotaId", ""))
            for d in details
            if "QuotaFailure" in str(d.get("@type", ""))
            for v in d.get("violations") or []
        ]
        if any("PerDay" in q for q in quota_ids):
            return LlmError(ErrorKind.DAILY_QUOTA, message)
        retry = None
        for d in details:
            if "RetryInfo" in str(d.get("@type", "")):
                retry = _seconds(str(d.get("retryDelay", "")))
        return LlmError(ErrorKind.RATE_LIMIT, message, retry)
    if status in (401, 403, 404) or (status == 400 and "API key" in message):
        return LlmError(ErrorKind.INVALID, message)
    if status == 400:
        return LlmError(ErrorKind.INVALID, f"bad request: {message}")
    return LlmError(ErrorKind.TRANSIENT, f"HTTP {status}: {message}")


# -- OpenAI-compatible -------------------------------------------------------------------------------


async def _openai(http: httpx.AsyncClient, spec: ModelSpec, req: LlmRequest) -> LlmResponse:
    if not spec.base_url:
        raise LlmError(ErrorKind.INVALID, "base_url is required")
    url = spec.base_url.rstrip("/") + "/chat/completions"
    body: dict = {
        "model": spec.model,
        "messages": [{"role": "system", "content": req.system}, {"role": "user", "content": req.prompt}],
        "response_format": {"type": "json_object"},
    }
    headers = {"Authorization": f"Bearer {spec.api_key}"}
    r = await http.post(url, json=body, headers=headers, timeout=TIMEOUT)
    if r.status_code == 400 and "response_format" in r.text:
        # Some providers have no JSON mode; the prompt still asks for JSON only.
        body.pop("response_format")
        r = await http.post(url, json=body, headers=headers, timeout=TIMEOUT)
    if r.status_code != 200:
        raise classify_openai_error(r.status_code, _json(r), r.headers.get("retry-after"))
    data = r.json()
    choices = data.get("choices") or []
    text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
    if not text.strip():
        raise LlmError(ErrorKind.TRANSIENT, "empty answer")
    usage = data.get("usage") or {}
    return LlmResponse(
        text=text,
        input_tokens=int(usage.get("prompt_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or 0),
    )


_DAILY = re.compile(r"per[ -]?day|daily|requests per day|\bRPD\b", re.IGNORECASE)


def classify_openai_error(status: int, body: dict, retry_after: str | None = None) -> LlmError:
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    message = str(error.get("message") or body.get("message") or body)[:300]
    code = str(error.get("code") or "") + " " + str(error.get("type") or "")
    if status == 402 or "insufficient_quota" in code or "insufficient_quota" in message:
        return LlmError(ErrorKind.CREDITS, message)
    if status == 429:
        if _DAILY.search(message):
            return LlmError(ErrorKind.DAILY_QUOTA, message)
        return LlmError(ErrorKind.RATE_LIMIT, message, _seconds(retry_after or ""))
    if status in (400, 401, 403, 404, 422):
        return LlmError(ErrorKind.INVALID, f"HTTP {status}: {message}")
    return LlmError(ErrorKind.TRANSIENT, f"HTTP {status}: {message}")


# -- helpers -----------------------------------------------------------------------------------------


def _json(r: httpx.Response) -> dict:
    try:
        data = r.json()
        return data if isinstance(data, dict) else {"message": str(data)}
    except ValueError:
        return {"message": r.text[:300]}


def _seconds(value: str) -> float | None:
    """'36s', '1.5s' or '20' → seconds."""
    m = re.match(r"^\s*([\d.]+)\s*s?\s*$", value or "")
    return float(m.group(1)) if m else None


def extract_json(text: str) -> dict:
    """Parse the model's JSON object, tolerating ```json fences or text around it."""
    text = text.strip()
    try:
        data = json.loads(text)
    except ValueError:
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("no JSON object in the answer") from None
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("answer is not a JSON object")
    return data
