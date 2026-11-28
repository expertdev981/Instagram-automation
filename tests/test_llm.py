from types import SimpleNamespace

import pytest

from studio.llm.anthropic_provider import AnthropicProvider, estimate_cost
from studio.llm.base import LLMRefusal
from studio.schemas import ResearchNotes


class FakeMessages:
    def __init__(self, stop_reason="end_turn", parsed=None):
        self.calls, self.stop_reason, self.parsed = [], stop_reason, parsed

    def parse(self, **kw):
        self.calls.append(kw)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(usage=usage, model=kw["model"], stop_reason=self.stop_reason, parsed_output=self.parsed)


def _client(msgs):
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs))


NOTES = ResearchNotes(themes=["t"], cultural_notes=[], facts_to_verify=[], originality_guardrails=[], audience_hooks=[], avoid=[])


def test_call_shape_and_cost(make_ctx):
    ctx = make_ctx()
    msgs = FakeMessages(parsed=NOTES)
    prov = AnthropicProvider(ctx, client=_client(msgs))
    out = prov.structured(agent="research", stage="research", system="SYS", prompt="P", schema=ResearchNotes, offline=lambda: None)
    assert out == NOTES
    kw = msgs.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_format"] is ResearchNotes
    assert kw["cache_control"] == {"type": "ephemeral"}
    assert kw["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in kw["betas"]
    assert kw["output_config"]["effort"] == "medium"
    assert "thinking" not in kw and "temperature" not in kw
    assert ctx.spent_usd() == pytest.approx(estimate_cost("claude-opus-5-5", SimpleNamespace(
        input_tokens=1000, output_tokens=500, cache_read_input_tokens=0, cache_creation_input_tokens=0)))


def test_cheap_model_has_no_fallbacks(make_ctx):
    ctx = make_ctx()
    msgs = FakeMessages(parsed=NOTES)
    AnthropicProvider(ctx, client=_client(msgs)).structured(agent="a", stage="s", system="", prompt="", schema=ResearchNotes,
                                                            offline=lambda: None, cheap=True)
    assert msgs.calls[0]["model"] == "claude-haiku-5-5" and "fallbacks" not in msgs.calls[0]


def test_refusal_raises(make_ctx):
    ctx = make_ctx()
    prov = AnthropicProvider(ctx, client=_client(FakeMessages(stop_reason="refusal")))
    with pytest.raises(LLMRefusal):
        prov.structured(agent="a", stage="s", system="", prompt="", schema=ResearchNotes, offline=lambda: None)
