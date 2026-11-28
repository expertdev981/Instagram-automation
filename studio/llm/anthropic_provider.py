"""Claude via the official Anthropic Python SDK.

- Structured outputs: ``client.beta.messages.parse(output_format=<PydanticModel>)``
- Prompt caching: top-level ``cache_control`` (agent system prompts are frozen strings)
- Refusal fallbacks: server-side ``fallbacks="default"`` on models that support it
- Retries: SDK retries 408/409/429/5xx and connection errors (max_retries=3)
"""
from __future__ import annotations

import base64
import mimetypes
from pathlib import Path
from typing import TYPE_CHECKING, Callable, TypeVar

import anthropic
from pydantic import BaseModel

from .base import LLMError, LLMRefusal

if TYPE_CHECKING:
    from ..context import StudioContext

T = TypeVar("T", bound=BaseModel)

# USD per million tokens: (input, output, cache_read, cache_write)
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-fable-5-2": (8.0, 40.0, 0.20, 10.0),
    "claude-opus-5-5": (4.0, 20.0, 0.20, 5.0),
    "claude-opus-5": (5.0, 25.0, 0.50, 6.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.10, 2.5),
    "claude-sonnet-5": (2.0, 10.0, 0.20, 2.5),
    "claude-haiku-5-5": (0.10, 0.50, 0.01, 0.125),
}
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def estimate_cost(model: str, usage) -> float:
    pin, pout, pcr, pcw = PRICES.get(model, PRICES["claude-opus-5-5"])
    inp = getattr(usage, "input_tokens", 0) or 0
    out = getattr(usage, "output_tokens", 0) or 0
    cr = getattr(usage, "cache_read_input_tokens", 0) or 0
    cw = getattr(usage, "cache_creation_input_tokens", 0) or 0
    return (inp * pin + out * pout + cr * pcr + cw * pcw) / 1_000_000


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, ctx: "StudioContext", client: anthropic.Anthropic | None = None):
        self.ctx = ctx
        self.cfg = ctx.settings.llm
        self.client = client or anthropic.Anthropic(api_key=ctx.settings.secrets.anthropic_api_key, max_retries=3)
        self.generator_label = f"anthropic:{self.cfg.model}"

    def _content(self, prompt: str, images: list[Path] | None) -> list[dict]:
        blocks: list[dict] = []
        for img in images or []:
            mime = mimetypes.guess_type(img.name)[0] or "image/png"
            blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime,
                                                        "data": base64.b64encode(Path(img).read_bytes()).decode()}})
        blocks.append({"type": "text", "text": prompt})
        return blocks

    def structured(self, *, agent: str, stage: str, system: str, prompt: str, schema: type[T],
                   offline: Callable[[], T], images: list[Path] | None = None, cheap: bool = False) -> T:
        model = self.cfg.cheap_model if cheap and self.ctx.settings.quality_level != "premium" else self.cfg.model
        self.ctx.ensure_budget(0.05)
        kwargs: dict = dict(
            model=model,
            max_tokens=self.cfg.max_tokens,
            system=system,
            messages=[{"role": "user", "content": self._content(prompt, images)}],
            output_format=schema,
            output_config={"effort": "low" if cheap else self.cfg.effort},
            cache_control={"type": "ephemeral"},
        )
        if model in FALLBACK_MODELS:
            kwargs["betas"] = [FALLBACK_BETA]
            kwargs["fallbacks"] = "default"
        try:
            resp = self.client.beta.messages.parse(**kwargs)
        except anthropic.BadRequestError as e:
            raise LLMError(f"{agent}: bad request: {e.message}") from e
        except anthropic.AuthenticationError as e:
            raise LLMError(f"{agent}: authentication failed - check ANTHROPIC_API_KEY") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError(f"{agent}: permission denied: {e.message}") from e
        except anthropic.NotFoundError as e:
            raise LLMError(f"{agent}: model not found: {model}") from e
        # RateLimitError / APIStatusError(5xx) / APIConnectionError propagate after SDK retries;
        # the stage engine treats them as retryable.

        usage = resp.usage
        served = getattr(resp, "model", model) or model
        cost = estimate_cost(served, usage)
        self.ctx.charge(stage, "anthropic", f"{agent}:{served}", cost,
                        quantity=(usage.input_tokens or 0) + (usage.output_tokens or 0), unit="tokens")
        if resp.stop_reason == "refusal":
            raise LLMRefusal(f"{agent}: model declined ({getattr(resp, 'stop_details', None)})")
        if resp.stop_reason == "max_tokens":
            raise LLMError(f"{agent}: output truncated at max_tokens={self.cfg.max_tokens}")
        parsed = resp.parsed_output
        if parsed is None:
            raise LLMError(f"{agent}: no structured output returned")
        return parsed
