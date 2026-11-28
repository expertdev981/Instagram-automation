"""LLM providers: Claude (Anthropic SDK, structured outputs) and a deterministic offline provider."""
from __future__ import annotations

from typing import TYPE_CHECKING

from .base import LLMError, LLMProvider, LLMRefusal

if TYPE_CHECKING:
    from ..context import StudioContext

__all__ = ["LLMError", "LLMProvider", "LLMRefusal", "make_llm"]


def make_llm(ctx: "StudioContext") -> LLMProvider:
    cfg = ctx.settings.llm
    provider = cfg.provider
    if provider == "auto":
        provider = "anthropic" if ctx.settings.secrets.anthropic_api_key else "offline"
    if ctx.settings.quality_level == "draft" and cfg.provider == "auto":
        provider = "offline"
    if provider == "anthropic":
        from .anthropic_provider import AnthropicProvider
        return AnthropicProvider(ctx)
    from .offline import OfflineProvider
    return OfflineProvider(ctx)
