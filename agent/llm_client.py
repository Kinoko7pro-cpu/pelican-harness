"""One OpenAI-compatible Chat Completions request per call (Python 3.10+).

Set OPENAI_API_KEY and, for a compatible gateway, OPENAI_BASE_URL. Prices
are standard USD per million tokens. Override or add a model with e.g.
PELICAN_PRICES_JSON='{"my-model":{"input":2,"cached_input":0.5,"output":8}}'.
Use the rates for the endpoint, tier and context length of the experiment.
"""

from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener


# https://developers.openai.com/api/docs/models/gpt-4.1
# https://developers.openai.com/api/docs/models/gpt-4.1-mini
STANDARD_PRICES = {
    "gpt-4.1": {"input": 2.0, "cached_input": 0.50, "output": 8.0},
    "gpt-4.1-mini": {"input": 0.40, "cached_input": 0.10, "output": 1.60},
}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass
class ModelReply:
    raw_text: str
    usage: dict | None
    latency: float

    def metrics(self, prices: dict) -> dict:
        if not isinstance(self.usage, dict):
            raise ValueError("Missing or invalid API usage object")
        counts = {}
        for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = self.usage.get(key)
            if type(value) is not int or value < 0:
                raise ValueError(f"Missing or invalid API usage.{key}")
            counts[key] = value
        details = self.usage.get("prompt_tokens_details")
        if details is None:
            details = {}
        if not isinstance(details, dict):
            raise ValueError("Invalid API usage.prompt_tokens_details")
        cached = details.get("cached_tokens", 0)
        if type(cached) is not int or not 0 <= cached <= counts["prompt_tokens"]:
            raise ValueError("Invalid API usage.prompt_tokens_details.cached_tokens")
        cost = (
            (counts["prompt_tokens"] - cached) * prices["input"]
            + cached * prices.get("cached_input", prices["input"])
            + counts["completion_tokens"] * prices["output"]
        ) / 1_000_000
        return {**counts, "api_latency_sec": self.latency, "estimated_cost_usd": cost}


def model_prices(model: str) -> dict:
    overrides = json.loads(os.environ.get("PELICAN_PRICES_JSON", "{}"))
    if not isinstance(overrides, dict):
        raise ValueError("PELICAN_PRICES_JSON must be an object keyed by model ID")
    prices = overrides.get(model, STANDARD_PRICES.get(model))
    if not isinstance(prices, dict) or not {"input", "output"} <= prices.keys():
        raise ValueError(f"Set input and output rates for {model!r} in PELICAN_PRICES_JSON")
    for rate in prices.values():
        if type(rate) not in (float, int) or not math.isfinite(rate) or rate < 0:
            raise ValueError(f"Invalid token price for {model!r}")
    return prices


def call_model(model: str, messages: list[dict], seed: int) -> ModelReply:
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise ValueError("Set OPENAI_API_KEY for the configured Chat Completions endpoint")
    base = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    payload = {"model": model, "messages": messages, "seed": seed}
    request = Request(
        f"{base}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    opener = build_opener(_NoRedirect())
    start = time.perf_counter()
    try:
        with opener.open(request, timeout=300) as response:
            data = response.read()
    except HTTPError as error:
        raise RuntimeError(f"Model API returned HTTP {error.code}: {error.reason}") from error
    latency = time.perf_counter() - start
    reply = json.loads(data)
    try:
        message = reply["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as error:
        raise ValueError("Missing API choices[0].message") from error
    if not isinstance(message, dict):
        raise ValueError("Invalid API choices[0].message")
    raw_text = message.get("content")
    if raw_text is None or raw_text == "":
        raw_text = message.get("refusal")
    if raw_text is None:
        raw_text = ""
    if not isinstance(raw_text, str):
        raise ValueError("Expected a text completion in choices[0].message.content")
    return ModelReply(raw_text, reply.get("usage"), latency)
