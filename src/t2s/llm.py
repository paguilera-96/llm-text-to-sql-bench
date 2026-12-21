"""Minimal clients for Anthropic, Mistral and Google Gemini over plain HTTPS.

No SDKs: one `complete(system, user)` call per provider, returning text, token
counts and latency. Keys come from environment variables. `oracle` is an offline
provider used by the tests.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass

import requests


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_s: float


class LLMError(RuntimeError):
    pass


def _post(url: str, headers: dict, body: dict, retries: int = 4, timeout: int = 120) -> dict:
    for attempt in range(retries + 1):
        try:
            r = requests.post(url, headers=headers, json=body, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as e:
            # A slow or dropped connection is retried like a 5xx; if it persists it is
            # recorded as a failed call instead of stopping the whole run.
            if attempt < retries:
                time.sleep(min(60, 2 ** attempt * 2))
                continue
            raise LLMError(f"{type(e).__name__}: {e}") from e
        if r.status_code == 200:
            return r.json()
        if r.status_code in (429, 500, 502, 503, 529) and attempt < retries:
            time.sleep(min(60, 2 ** attempt * 2))
            continue
        raise LLMError(f"{r.status_code}: {r.text[:500]}")
    raise LLMError("unreachable")


def _key(var: str) -> str:
    k = os.environ.get(var)
    if not k:
        raise LLMError(f"set the {var} environment variable")
    return k


def complete(provider: str, model: str, system: str, user: str, temperature: float | None = 0.0,
             max_tokens: int = 1024, oracle_answer: str | None = None) -> Completion:
    t0 = time.perf_counter()
    if provider == "oracle":
        return Completion(oracle_answer or "", 0, 0, 0.0)
    if provider == "anthropic":
        body = {"model": model, "max_tokens": max_tokens, "system": system,
                "messages": [{"role": "user", "content": user}]}
        if temperature is not None:
            body["temperature"] = temperature
        j = _post("https://api.anthropic.com/v1/messages",
                  {"x-api-key": _key("ANTHROPIC_API_KEY"), "anthropic-version": "2023-06-01",
                   "content-type": "application/json"}, body)
        text = "".join(b.get("text", "") for b in j.get("content", []) if b.get("type") == "text")
        u = j.get("usage", {})
        return Completion(text, u.get("input_tokens", 0), u.get("output_tokens", 0), time.perf_counter() - t0)
    if provider == "mistral":
        body = {"model": model, "max_tokens": max_tokens,
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        if temperature is not None:
            body["temperature"] = temperature
        j = _post("https://api.mistral.ai/v1/chat/completions",
                  {"Authorization": f"Bearer {_key('MISTRAL_API_KEY')}", "content-type": "application/json"}, body)
        u = j.get("usage", {})
        return Completion(j["choices"][0]["message"]["content"] or "", u.get("prompt_tokens", 0),
                          u.get("completion_tokens", 0), time.perf_counter() - t0)
    if provider == "gemini":
        cfg = {"maxOutputTokens": max_tokens}
        if temperature is not None:
            cfg["temperature"] = temperature
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": cfg}
        j = _post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                  {"x-goog-api-key": _key("GEMINI_API_KEY"), "content-type": "application/json"}, body)
        parts = (j.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        u = j.get("usageMetadata", {})
        out = u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
        return Completion("".join(p.get("text", "") for p in parts), u.get("promptTokenCount", 0), out,
                          time.perf_counter() - t0)
    raise LLMError(f"unknown provider {provider}")
