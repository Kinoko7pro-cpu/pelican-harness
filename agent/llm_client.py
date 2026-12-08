"""Module A: Unified LLM API adapter returning raw text, token usage, latency, and estimated cost.

See A1_项目统一框架与开发规范.pdf Sections 3.2 & 4.1.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional


@dataclass
class LLMResponse:
    raw_text: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    api_latency_sec: float
    estimated_cost_usd: float


def call_model(
    model: str,
    prompt: str,
    image_paths: Optional[List[Path]] = None,
    seed: Optional[int] = None,
) -> LLMResponse:
    """Call target LLM/VLM API and return standardized response with usage metadata."""
    raise NotImplementedError("Module A: implement call_model")
