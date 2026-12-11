# tests/test_clarify.py
# Hỏi lại người dùng khi câu hỏi mơ hồ: Analyst điền clarify_question -> supervisor gửi câu hỏi lại rồi kết thúc
# lượt (không coder, không chat). Lượt ngay sau đó không được hỏi lại nữa. Chạy graph thật với LLM giả.
import os

for k, v in {"ANTHROPIC_API_KEY": "x", "TELEGRAM_BOT_TOKEN": "x", "DB_PASSWORD": "x"}.items():
    os.environ.setdefault(k, v)

import pytest
from langchain_core.messages import AIMessage

from app.agent.contracts import MAX_CLARIFY_CHARS, AnalysisBrief
from app.agent.graph import build_graph
from app.agent.models import load_agents_config
from app.agent.nodes import _common as C
from app.agent.nodes.analyst import AnalystOutput
from app.agent.nodes.supervisor import CLARIFY, decide_next
from app.agent.tools import ALL_TOOLS
from tests.test_graph_flow import llms, run  # noqa: F401  (fixture llms dùng chung)

ASK = "Bạn muốn xem cửa hàng nào ạ? Nguyên Hồng, Nguyễn Trãi hay toàn hệ thống?"


def vague():
    return AnalystOutput(question="x", intent="lookup", period_text="tuần này", clarify_question=ASK)


@pytest.mark.asyncio
async def test_vague_question_is_answered_with_clarify_question(llms):
    f = llms(analyst=[vague()], coder=[], designer=[], supervisor=[])
    out = await run(build_graph(ALL_TOOLS), "cửa hàng đó tuần này bán sao")
    assert out["messages"][-1].content == ASK
    assert out["clarify_asked"] is True
    assert len(f["analyst"].calls) == 1                  # chỉ tốn đúng 1 lần gọi Analyst
    assert not f["coder"].calls and not f["supervisor"].calls


@pytest.mark.asyncio
async def test_next_turn_does_not_ask_again_and_runs_coder(llms):
    f = llms(
        analyst=[vague(), vague()],                       # Analyst lỡ muốn hỏi lại lần nữa
        coder=[AIMessage(content="Nguyên Hồng tuần này: 10.000.000")],
        designer=[], supervisor=[AIMessage(content="Nguyên Hồng tuần này bán 10 triệu")],
    )
    g = build_graph(ALL_TOOLS)
    await run(g, "cửa hàng đó tuần này bán sao", thread="c")
    out = await run(g, "Nguyên Hồng", thread="c")
    assert out["messages"][-1].content.startswith("Nguyên Hồng tuần này bán")
    assert out["clarify_asked"] is False and f["coder"].calls
    # Analyst lượt 2 thấy cả câu hỏi gốc và câu hỏi lại trong lịch sử
    texts = [C.extract_text(m.content) for m in f["analyst"].calls[1]]
    assert any("cửa hàng đó" in t for t in texts) and ASK in texts
    # coder/chat không thấy clarify_question trong bản tóm tắt
    coder_sys = C.extract_text(f["coder"].calls[0][0].content)
    assert "clarify_question" not in coder_sys and "Bản tóm tắt phân tích" in coder_sys


@pytest.mark.asyncio
async def test_may_ask_again_after_a_normal_turn(llms):
    f = llms(
        analyst=[vague(), AnalystOutput(question="x", intent="lookup"), vague()],
        coder=[AIMessage(content="ok")], designer=[], supervisor=[AIMessage(content="xong")],
    )
    g = build_graph(ALL_TOOLS)
    await run(g, "cửa hàng đó bán sao", thread="d")
    await run(g, "toàn hệ thống", thread="d")
    out = await run(g, "còn món kia thì sao", thread="d")
    assert out["messages"][-1].content == ASK and out["clarify_asked"] is True


@pytest.mark.asyncio
async def test_clear_question_never_clarifies(llms):
    f = llms(analyst=[AnalystOutput(question="x", intent="lookup", clarify_question="   ")],
             coder=[AIMessage(content="n")], designer=[], supervisor=[AIMessage(content="Doanh thu 1 triệu")])
    out = await run(build_graph(ALL_TOOLS), "doanh thu hôm qua")
    assert out["messages"][-1].content == "Doanh thu 1 triệu" and out["clarify_asked"] is False


def test_decide_next_clarify_rules():
    cfg = load_agents_config()
    brief = {"intent": "lookup", "clarify_question": ASK}
    assert decide_next({"brief": brief, "handoffs": 1}, cfg) == CLARIFY
    assert decide_next({"brief": brief, "handoffs": 1, "may_clarify": False}, cfg) == "coder"
    assert decide_next({"brief": {**brief, "intent": "other"}, "handoffs": 1, "may_clarify": False}, cfg) == "chat"
    assert decide_next({"brief": {"intent": "lookup", "clarify_question": None}, "handoffs": 1}, cfg) == "coder"


def test_clarify_question_is_trimmed_not_rejected():
    b = AnalysisBrief(question="q", clarify_question="  " + "a" * (MAX_CLARIFY_CHARS + 50))
    assert len(b.clarify_question) == MAX_CLARIFY_CHARS + 1 and b.clarify_question.endswith("…")
    assert AnalysisBrief(question="q", clarify_question="").clarify_question is None


def test_trace_marks_clarify_turn():
    from app.agent.trace import TurnTracker, build_trace

    state = {"brief": {"intent": "lookup", "clarify_question": ASK}, "clarify_asked": True}
    t = build_trace(state, TurnTracker())
    assert t.tool_calls == [{"name": "hoi_lai", "args": {"question": ASK}, "error": False}]
    state["clarify_asked"] = False                         # lượt sau: không được hỏi lại -> không ghi
    assert build_trace(state, TurnTracker()).tool_calls == []
