from __future__ import annotations

from pathlib import Path
from typing import Callable, Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """Non-retryable LLM failure (bad request, auth, schema violation)."""


class LLMRefusal(LLMError):
    """The model declined; the stage must change its input rather than retry blindly."""


class LLMProvider(Protocol):
    name: str
    generator_label: str

    def structured(
        self,
        *,
        agent: str,
        stage: str,
        system: str,
        prompt: str,
        schema: type[T],
        offline: Callable[[], T],
        images: list[Path] | None = None,
        cheap: bool = False,
    ) -> T:
        """Return a validated instance of ``schema``.

        ``offline`` is the deterministic builder used by the offline provider;
        cloud providers ignore it (they never silently downgrade quality).
        """
        ...
