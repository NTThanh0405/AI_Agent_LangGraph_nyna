# tests/test_turn_trace.py
# Nhật ký đầy đủ mỗi lượt hỏi (app/agent/trace.py + app/audit.py) và nút 👍/👎 (handlers.py).
import os

for k, v in {"ANTHROPIC_API_KEY": "x", "TELEGRAM_BOT_TOKEN": "x", "DB_PASSWORD": "x"}.items():
    os.environ.setdefault(k, v)

import asyncio
import json
import uuid
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from app import audit
from app.agent.graph import build_graph
from app.agent.nodes import _common as C
from app.agent.nodes.analyst import AnalystOutput
from app.agent.state import new_turn_state
from app.agent.tools import ALL_TOOLS
from app.agent.trace import TurnTrace, TurnTracker, build_trace, tool_calls_of
from app.config import Settings
from app.telegram import handlers as h


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------- tracker

def test_tracker_records_tokens_model_and_node():
    t = TurnTracker()
    rid = uuid.uuid4()
    msg = AIMessage(content="x", response_metadata={"model_name": "claude-sonnet-5-5"},
                    usage_metadata={"input_tokens": 1200, "output_tokens": 80, "total_tokens": 1280,
                                    "input_token_details": {"cache_read": 1000, "cache_creation": 50}})
    run(t.on_chat_model_start({}, [[]], run_id=rid, metadata={"langgraph_node": "coder"}))
    run(t.on_llm_end(LLMResult(generations=[[ChatGeneration(message=msg)]]), run_id=rid))
    c = t.llm_calls[0]
    assert (c["node"], c["model"], c["input"], c["output"], c["cache_read"], c["cache_write"]) == \
        ("coder", "claude-sonnet-5-5", 1200, 80, 1000, 50)


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema):
        outer = self

        class _S:
            async def ainvoke(self, msgs):
                return outer.script.pop(0)
        return _S()

    async def ainvoke(self, msgs):
        return self.script.pop(0) if self.script else AIMessage(content="xong")


def test_route_is_recorded_through_real_graph(monkeypatch):
    fakes = {
        "analyst": FakeLLM([AnalystOutput(question="x", intent="lookup", period_text="hôm qua")]),
        "coder": FakeLLM([AIMessage(content="", tool_calls=[{"name": "get_date_range", "args": {"period_text": "hôm qua"},
                                                              "id": "c1", "type": "tool_call"}]),
                          AIMessage(content="ghi chú")]),
        "supervisor": FakeLLM([AIMessage(content="Doanh thu hôm qua ...")]),
    }
    monkeypatch.setattr(C, "get_llm", lambda a: fakes[a])
    monkeypatch.setattr(C, "get_fast_llm", lambda a: fakes[a], raising=False)
    tracker = TurnTracker()
    cfg = {"configurable": {"thread_id": "t", "user_id": "1", "user_role": "boss"},
           "recursion_limit": 60, "callbacks": [tracker]}
    state = run(build_graph(ALL_TOOLS).ainvoke(new_turn_state("1", "boss", HumanMessage(content="doanh thu hôm qua")), cfg))
    trace = build_trace(state, tracker)
    assert trace.route[0] == "supervisor" and "analyst" in trace.route and "coder" in trace.route
    assert trace.route[-1] == "chat" and not trace.smalltalk
    assert trace.intent == "lookup" and trace.period_start and trace.period_end
    assert [c["name"] for c in trace.tool_calls] == ["get_date_range"]


def test_tool_calls_and_sql_are_extracted_with_error_flags():
    loop = [
        AIMessage(content="", tool_calls=[{"name": "run_select_query", "args": {"sql": "SELECT 1"}, "id": "a", "type": "tool_call"},
                                          {"name": "business_snapshot", "args": {"period_text": "tuần này"}, "id": "b", "type": "tool_call"}]),
        ToolMessage(content="Lỗi", tool_call_id="a", status="error"),
        ToolMessage(content="ok", tool_call_id="b"),
    ]
    calls, sql = tool_calls_of(loop)
    assert sql == ["SELECT 1"]
    assert calls == [{"name": "run_select_query", "args": {"sql": "SELECT 1"}, "error": True},
                     {"name": "business_snapshot", "args": {"period_text": "tuần này"}, "error": False}]


def test_dashboard_turn_and_smalltalk():
    t = TurnTracker()
    t.route = ["supervisor", "dashboard", "supervisor"]
    tr = build_trace({"brief": {"intent": "dashboard", "dashboard_pages": ["cua_hang"]}, "dashboard_done": True,
                      "dashboard_notes": "Link xem (hết hạn sau 24 giờ): https://x"}, t)
    assert tr.tool_calls == [{"name": "dashboard", "args": {"pages": ["cua_hang"]}, "error": False}]
    t2 = TurnTracker()
    t2.route = ["supervisor", "chat"]
    assert build_trace(None, t2).smalltalk


def test_long_sql_is_cut():
    calls, sql = tool_calls_of([AIMessage(content="", tool_calls=[
        {"name": "run_select_query", "args": {"sql": "SELECT " + "x" * 9000}, "id": "a", "type": "tool_call"}])])
    assert len(sql[0]) < 4100 and sql[0].endswith("…")


# ---------------------------------------------------------------- audit_log

class _Cur:
    def __init__(self, row=None, rowcount=1):
        self.row, self.rowcount = row, rowcount

    async def fetchone(self):
        return self.row


class _Pool:
    def __init__(self, row=None, rowcount=1, fail=False):
        self.calls, self.row, self.rowcount, self.fail = [], row, rowcount, fail

    def connection(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def execute(self, sql, params=None):
                if pool.fail:
                    raise RuntimeError("db down")
                pool.calls.append((sql, params))
                return _Cur(pool.row, pool.rowcount)
        return _Ctx()


def test_log_turn_writes_trace_and_returns_id():
    trace = TurnTrace(route=["supervisor", "analyst", "coder", "chat"], intent="lookup",
                      period_start="2026-12-08", period_end="2026-12-08", ready_tool="business_snapshot",
                      tool_calls=[{"name": "business_snapshot", "args": {}, "error": False}], sql=[],
                      llm_calls=[{"model": "claude-haiku-5-5", "input": 100, "output": 10, "cache_read": 80, "cache_write": 0},
                                 {"model": "claude-sonnet-5-5", "input": 300, "output": 30, "cache_read": 0, "cache_write": 20}])
    pool = _Pool(row={"id": 42})
    rid = run(audit.log_turn(pool, user_id="7", role="boss", question="q", status="ok", trace=trace))
    assert rid == 42
    sql, p = pool.calls[0]
    assert "RETURNING id" in sql
    assert p[6:11] == ("lookup", "2026-12-08", "2026-12-08", "business_snapshot", trace.route)
    assert json.loads(p[11]) == trace.tool_calls and p[12] is None          # không có SQL tự viết
    assert p[13] == ["claude-haiku-5-5", "claude-sonnet-5-5"] and p[14:] == (2, 400, 40, 80, 20)


def test_log_turn_without_trace_and_never_raises():
    pool = _Pool(row=(5,))
    assert run(audit.log_turn(pool, user_id="7", role=None, question="q", status="busy")) == 5
    assert pool.calls[0][1][14:] == (None, None, None, None, None)          # không đoán số token
    assert run(audit.log_turn(_Pool(fail=True), user_id="7", role=None, question="q", status="ok")) is None


def test_set_feedback_only_for_own_turn():
    pool = _Pool(rowcount=1)
    assert run(audit.set_feedback(pool, 42, "7", -1)) is True
    sql, p = pool.calls[0]
    assert "user_id = %s" in sql and p == (-1, 42, "7")
    assert run(audit.set_feedback(_Pool(rowcount=0), 42, "8", 1)) is False   # lượt của người khác
    assert run(audit.set_feedback(pool, 42, "7", 5)) is False                # giá trị lạ
    assert run(audit.set_feedback(_Pool(fail=True), 42, "7", 1)) is False


def test_audit_kept_180_days_by_default(monkeypatch):
    monkeypatch.delenv("AUDIT_RETENTION_DAYS", raising=False)
    assert Settings(_env_file=None).audit_retention_days == 180


# ---------------------------------------------------------------- nút 👍/👎

def _result(route, ok=True):
    return SimpleNamespace(ok=ok, trace=TurnTrace(route=route))


def test_feedback_buttons_only_for_data_answers():
    data = _result(["supervisor", "analyst", "coder", "chat"])
    m = h.feedback_markup(42, data)
    assert [b.callback_data for b in m.inline_keyboard[0]] == ["fb:42:1", "fb:42:-1"]
    assert h.feedback_markup(None, data) is None                                  # không ghi được audit
    assert h.feedback_markup(42, _result(["supervisor", "chat"])) is None          # chào hỏi
    assert h.feedback_markup(42, _result(["supervisor", "coder", "chat"], ok=False)) is None
    assert h.feedback_markup(42, SimpleNamespace(ok=True)) is None                  # không có trace: không nút, không lỗi
    assert h.feedback_markup(42, _result(["supervisor"])) is not None               # đường tắt báo cáo


class _CB:
    def __init__(self, data):
        self.data, self.answers, self.edited = data, [], False
        cb = self

        class _Msg:
            async def edit_reply_markup(self, reply_markup=None):
                cb.edited = True
        self.message = _Msg()

    async def answer(self, text=None, show_alert=False):
        self.answers.append((text, show_alert))


def test_feedback_button_saves_and_removes_buttons(monkeypatch):
    saved = []

    async def fake_set(pool, audit_id, uid, value):
        saved.append((audit_id, uid, value))
        return True
    monkeypatch.setattr(h, "set_feedback", fake_set)
    cb = _CB("fb:42:-1")
    run(h.on_feedback_button(cb, SimpleNamespace(telegram_id=7), None))
    assert saved == [(42, "7", -1)] and cb.edited and "👎" in cb.answers[0][0]


def test_feedback_button_bad_data_or_not_found(monkeypatch):
    async def not_found(*a):
        return False
    monkeypatch.setattr(h, "set_feedback", not_found)
    cb = _CB("fb:abc")
    run(h.on_feedback_button(cb, SimpleNamespace(telegram_id=7), None))
    assert cb.answers == [(None, False)] and not cb.edited
    cb = _CB("fb:42:1")
    run(h.on_feedback_button(cb, SimpleNamespace(telegram_id=7), None))
    assert cb.answers[0][1] is True and not cb.edited
