# tests/test_agents_config.py: đọc config/agents.yaml (effort, fast_model) mà không gọi API.
import os

for k, v in {"ANTHROPIC_API_KEY": "x", "TELEGRAM_BOT_TOKEN": "x", "DB_PASSWORD": "x"}.items():
    os.environ.setdefault(k, v)

import pytest

from app.agent import models
from app.agent.models import AgentConfigError, parse_agents_config

BASE = {"max_steps": 1, "timeout_seconds": 10}


def cfg(**coder):
    agents = {n: {"model": "claude-haiku-5-5", **BASE} for n in ("supervisor", "analyst", "designer")}
    agents["coder"] = {"model": "claude-sonnet-5-5", **BASE, **coder}
    return {"agents": agents}


def test_effort_and_fast_model_are_parsed():
    c = parse_agents_config(cfg(effort="medium", fast_model="claude-haiku-5-5", fast_effort="low"))
    coder = c.get("coder")
    assert coder.effort == "medium"
    assert coder.options == {"fast_model": "claude-haiku-5-5", "fast_effort": "low"}
    assert c.get("analyst").effort is None


@pytest.mark.parametrize("bad", [dict(effort="rat_thap"), dict(fast_effort="nhanh"), dict(fast_model="")])
def test_bad_effort_or_fast_model_rejected(bad):
    with pytest.raises(AgentConfigError):
        parse_agents_config(cfg(**bad))


def test_get_model_uses_fast_model_and_effort(monkeypatch):
    c = parse_agents_config(cfg(effort="medium", fast_model="claude-haiku-5-5", fast_effort="low"))
    monkeypatch.setattr(models, "load_agents_config", lambda path=None: c)
    normal, fast = models.get_model("coder"), models.get_model("coder", fast=True)
    assert (normal.model, normal.reasoning_effort) == ("claude-sonnet-5-5", "medium")
    assert (fast.model, fast.reasoning_effort) == ("claude-haiku-5-5", "low")
    assert models.has_fast_model("coder") and not models.has_fast_model("analyst")


def test_repo_config_chat_on_haiku_and_coder_has_fast_route():
    c = models.load_agents_config()
    assert c.get("supervisor").model == "claude-haiku-5-5"
    assert c.get("coder").model == "claude-sonnet-5-5" and models.has_fast_model("coder")
