"""The Codex turn path must honour the background-review gate.

`chat_completions` turns fork their skill/memory review through
``turn_finalizer`` -> ``build_review_signals`` -> ``background_review_enabled``, which
suppresses the fork for cron and managed workers (``skip_background_review``), delegate
children and the auxiliary config. The Codex app-server path computed the same triggers but
spawned on the interval alone, so a cron job on a Codex model paid ~30K tokens per review it
never wanted. This pins the gate at that spawn.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest


def _turn(*, tool_iterations: int = 1, final_text: str = "done"):
    return SimpleNamespace(
        tool_iterations=tool_iterations,
        final_text=final_text,
        interrupted=False,
        error=None,
        projected_messages=[],
    )


@pytest.fixture
def codex_turn(monkeypatch):
    """A fake agent + a patched ``_finish_codex_turn`` environment (no DB, no client)."""
    from agent import codex_runtime as module

    spawned: list[dict] = []

    monkeypatch.setattr(module, "_record_codex_app_server_compaction", lambda *a, **k: None)
    monkeypatch.setattr(module, "_record_codex_app_server_usage", lambda *a, **k: {})

    def _call_guarded(fn, label=None, *a, **k):
        # Deliver the call (a no-op stub would make the spawn assertions vacuous).
        kwargs = k.pop("kwargs", {}) or {}
        return fn(*a, **kwargs) if callable(fn) else None

    monkeypatch.setattr(module, "_call_guarded", _call_guarded)

    def fake_agent(**overrides):
        base = dict(
            _iters_since_skill=0,
            _skill_nudge_interval=5,
            _turns_since_memory=0,
            valid_tool_names=["skill_manage"],
            skip_background_review=False,
            _delegate_depth=0,
            _sync_external_memory_for_turn=lambda **k: None,
            _spawn_background_review=lambda **k: spawned.append(k),
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    return module, spawned, fake_agent


def test_codex_turn_skips_the_review_when_suppressed(codex_turn):
    module, spawned, fake_agent = codex_turn
    agent = fake_agent(skip_background_review=True, _iters_since_skill=99)

    module._finish_codex_turn(
        agent, _turn(), [], original_user_message="hi",
        should_review_memory=False, final_response="done",
    )

    assert spawned == []


def test_codex_turn_forks_the_review_when_allowed(codex_turn):
    module, spawned, fake_agent = codex_turn
    agent = fake_agent()

    module._finish_codex_turn(
        agent, _turn(), [], original_user_message="hi",
        should_review_memory=True, final_response="done",
    )

    assert len(spawned) == 1
    assert spawned[0]["review_memory"] is True


def test_codex_turn_skips_the_review_for_a_delegate_child(codex_turn):
    """A subagent's own turn must not fork a review of itself."""
    module, spawned, fake_agent = codex_turn
    agent = fake_agent(_delegate_depth=1)

    module._finish_codex_turn(
        agent, _turn(), [], original_user_message="hi",
        should_review_memory=True, final_response="done",
    )

    assert spawned == []
