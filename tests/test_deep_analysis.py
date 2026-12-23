# tests/test_deep_analysis.py
# Chế độ phân tích sâu của node chat: câu hỏi "vì sao tăng/giảm" (deep_intents) soạn bằng deep_model với prompt
# phân tích + đòn bẩy kinh doanh; câu khác giữ model thường; deep_model lỗi / rỗng / quá giờ thì soạn lại bằng
# model thường. Không gọi API thật: get_llm / get_deep_llm được thay bằng LLM giả.

import asyncio
import os

for k, v in {"ANTHROPIC_API_KEY": "x", "TELEGRAM_BOT_TOKEN": "x", "DB_PASSWORD": "x"}.items():
    os.environ.setdefault(k, v)

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent import knowledge, models
from app.agent.models import AgentConfigError, parse_agents_config
from app.agent.nodes import _common as C
from app.agent.nodes import chat

BASE = {"max_steps": 1, "timeout_seconds": 10}


def cfg(**supervisor):
    agents = {n: {"model": "claude-haiku-5-5", **BASE} for n in ("analyst", "coder")}
    agents["supervisor"] = {"model": "claude-haiku-5-5", **BASE, **supervisor}
    return {"agents": agents}


# ----------------------------------------------------------------------------- cấu hình

def test_deep_options_parsed_and_used(monkeypatch):
    c = parse_agents_config(cfg(deep_model="claude-sonnet-5-5", deep_effort="high", deep_max_tokens=6000,
                                deep_timeout_seconds=40, deep_intents=["explain_change"]))
    monkeypatch.setattr(models, "load_agents_config", lambda path=None: c)
    deep, normal = models.get_model("supervisor", deep=True), models.get_model("supervisor")
    assert (deep.model, deep.reasoning_effort, deep.max_tokens, deep.max_retries) == ("claude-sonnet-5-5", "high", 6000, 1)
    assert normal.model == "claude-haiku-5-5" and normal.max_retries == 2
    assert models.deep_intents("supervisor") == ("explain_change",)
    assert models.deep_timeout("supervisor") == 40
    assert models.deep_intents("coder") == ()                 # không khai deep_model -> tắt


@pytest.mark.parametrize("bad", [dict(deep_model=""), dict(deep_model="m", deep_effort="rat_cao"),
                                 dict(deep_model="m", deep_max_tokens=0), dict(deep_model="m", deep_intents="x")])
def test_bad_deep_options_rejected(bad):
    with pytest.raises(AgentConfigError):
        parse_agents_config(cfg(**bad))


def test_repo_config_explain_change_uses_sonnet():
    spec = models.load_agents_config().get("supervisor")
    assert spec.model == "claude-haiku-5-5"                   # câu thường vẫn rẻ
    assert spec.options["deep_model"] == "claude-sonnet-5-5"
    assert "explain_change" in models.deep_intents("supervisor")
    # đủ thời gian cho analyst + coder + soạn lại bằng Haiku trong 120s của cả lượt
    assert models.deep_timeout("supervisor") <= 60


def test_levers_knowledge_drops_placeholders_and_unconfirmed():
    text = knowledge.levers()
    assert "Đòn bẩy kinh doanh" in text and "Khách quay lại giảm" in text
    assert "[ĐIỀN" not in text and "Chưa rõ" not in text


# ----------------------------------------------------------------------------- node chat

class Fake:
    def __init__(self, reply=None, error=None, delay=0.0):
        self.reply, self.error, self.delay, self.calls = reply, error, delay, []

    async def ainvoke(self, msgs):
        self.calls.append(msgs)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return self.reply


def system_text(msgs) -> str:
    return "\n".join(b["text"] for b in msgs[0].content)


def state(intent: str) -> dict:
    return {"messages": [HumanMessage(content="Vì sao tuần trước doanh thu giảm?")],
            "brief": {"question": "x", "intent": intent, "period_start": "2026-11-09", "period_end": "2026-11-15"},
            "coder_notes": "Chẩn đoán biến động: ...", "coder_messages": []}


@pytest.fixture
def llms(monkeypatch):
    def install(normal: Fake, deep: Fake):
        monkeypatch.setattr(C, "get_llm", lambda agent: normal)
        monkeypatch.setattr(C, "get_deep_llm", lambda agent: deep)
        monkeypatch.setattr(chat, "deep_intents", lambda agent: ("explain_change",))
        monkeypatch.setattr(chat, "deep_timeout", lambda agent: 0.2)
    return install


@pytest.mark.asyncio
async def test_explain_change_uses_deep_model_with_analysis_prompt(llms):
    normal, deep = Fake(AIMessage(content="thường")), Fake(AIMessage(content="phân tích sâu"))
    llms(normal, deep)
    out = await chat.chat_node(state("explain_change"), {"configurable": {"user_role": "manager"}})
    assert out["messages"][0].content == "phân tích sâu" and not normal.calls
    sys = system_text(deep.calls[0])
    assert "CHẾ ĐỘ PHÂN TÍCH SÂU" in sys and "Đề xuất:" in sys
    assert "Đòn bẩy kinh doanh" in sys
    # phần cố định (prompt + tài liệu) vẫn là khối đầu có cache_control, dữ liệu nằm ở khối sau
    first, second = deep.calls[0][0].content
    assert "cache_control" in first and "Đòn bẩy" in first["text"] and "Chẩn đoán biến động" in second["text"]


@pytest.mark.asyncio
async def test_other_intent_keeps_normal_model_without_analysis_prompt(llms):
    normal, deep = Fake(AIMessage(content="thường")), Fake(AIMessage(content="sâu"))
    llms(normal, deep)
    out = await chat.chat_node(state("lookup"), {"configurable": {}})
    assert out["messages"][0].content == "thường" and not deep.calls
    assert "CHẾ ĐỘ PHÂN TÍCH SÂU" not in system_text(normal.calls[0])


@pytest.mark.asyncio
@pytest.mark.parametrize("deep", [
    Fake(error=RuntimeError("overloaded")),
    Fake(AIMessage(content="")),
    Fake(AIMessage(content="muộn"), delay=1.0),                 # quá deep_timeout (0,2s)
])
async def test_deep_failure_falls_back_to_normal_model(llms, deep):
    normal = Fake(AIMessage(content="thường"))
    llms(normal, deep)
    out = await chat.chat_node(state("explain_change"), {"configurable": {}})
    assert out["messages"][0].content == "thường"
    assert "CHẾ ĐỘ PHÂN TÍCH SÂU" in system_text(normal.calls[0])   # cùng prompt phân tích
