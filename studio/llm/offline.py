"""Deterministic offline provider: runs each agent's own rule-based builder.

Used when no API key is configured (development) or quality_level=draft. Its
outputs are labelled ``offline-template`` so the publishing gate can require
human approval for them.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Callable, TypeVar

from pydantic import BaseModel

if TYPE_CHECKING:
    from ..context import StudioContext

T = TypeVar("T", bound=BaseModel)


class OfflineProvider:
    name = "offline"
    generator_label = "offline-template"

    def __init__(self, ctx: "StudioContext"):
        self.ctx = ctx

    def structured(self, *, agent: str, stage: str, system: str, prompt: str, schema: type[T],
                   offline: Callable[[], T], images: list[Path] | None = None, cheap: bool = False) -> T:
        result = offline()
        # Re-validate so offline builders are held to the same contract as the LLM.
        return schema.model_validate(result.model_dump())
