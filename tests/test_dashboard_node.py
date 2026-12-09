# tests/test_dashboard_node.py
# Dashboard dựng bằng CODE từ trang có sẵn (node dashboard), không qua LLM:
#   - yêu cầu chỉ là dashboard: analyst -> dashboard -> END (không coder, không chat)
#   - "/dashboard", "dashboard tháng này": đường tắt, không gọi cả Analyst
#   - câu hỏi số liệu kèm biểu đồ: dashboard -> coder -> chat, link tới được chat
import os

for k, v in {"ANTHROPIC_API_KEY": "x", "TELEGRAM_BOT_TOKEN": "x", "DB_PASSWORD": "x"}.items():
    os.environ.setdefault(k, v)

from datetime import date

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.graph import build_graph
from app.agent.nodes import _common as C
from app.agent.nodes import dashboard as D
from app.agent.nodes import router_rules as R
from app.agent.nodes.analyst import AnalystOutput
from app.agent.nodes.supervisor import END_MARK, decide_next
from app.agent.models import load_agents_config
from app.agent.periods import resolve_period
from app.agent.state import new_turn_state
from app.agent.tools import ALL_TOOLS
from app.agent.tools import dashboard_tools as T
from app.telegram.handlers import PROMPT_DASHBOARD, dashboard_prompt

URL = "https://dash.test/abc.html"


class FakeLLM:
    def __init__(self, script):
        self.script, self.calls = list(script), []

    def bind_tools(self, tools):
        return self

    def with_structured_output(self, schema):
        outer = self

        class _S:
            async def ainvoke(self, msgs):
                return outer._next(msgs)
        return _S()

    def _next(self, msgs):
        self.calls.append(msgs)
        return self.script.pop(0) if self.script else AIMessage(content="(mặc định)")

    async def ainvoke(self, msgs):
        return self._next(msgs)


@pytest.fixture
def env(monkeypatch):
    """LLM giả cho mọi agent + build_preset_dashboard giả (ghi lại tham số, không chạm DB)."""
    calls = []

    async def fake_build(pages, start=None, end=None, *, user_id, role, title=""):
        calls.append({"pages": pages, "start": start, "end": end, "user_id": user_id, "role": role})
        d_from, d_to = start or date(2026, 11, 30), end or date(2026, 12, 6)
        return T.PresetDashboard(True, url=URL, title="t", pages=tuple(pages), d_from=d_from, d_to=d_to,
                                 p_from=date(2026, 11, 23), p_to=date(2026, 11, 29), ttl_hours=24)

    monkeypatch.setattr(T, "build_preset_dashboard", fake_build)
    monkeypatch.setattr(T, "VN_TODAY", lambda: date(2026, 12, 9))
    fakes = {}

    def install(**scripts):
        for agent in ("analyst", "coder", "supervisor"):
            fakes[agent] = FakeLLM(scripts.get(agent, []))
        monkeypatch.setattr(C, "get_llm", lambda agent: fakes[agent])
        monkeypatch.setattr(C, "get_fast_llm", lambda agent: fakes[agent], raising=False)
        return fakes
    install.calls = calls
    return install


async def run(text, role="boss"):
    cfg = {"configurable": {"thread_id": "t", "user_id": "7", "user_role": role}, "recursion_limit": 60}
    return await build_graph(ALL_TOOLS).ainvoke(new_turn_state("7", role, HumanMessage(content=text)), cfg)


# ---------------------------------------------------------------- qua graph

@pytest.mark.asyncio
async def test_dashboard_request_uses_no_llm_after_analyst(env):
    f = env(analyst=[AnalystOutput(question="x", intent="dashboard", needs_dashboard=True,
                                   dashboard_pages=["cua_hang"], period_text="tháng 11/2026")])
    out = await run("tạo dashboard cửa hàng tháng 11")
    assert len(f["analyst"].calls) == 1
    assert not f["coder"].calls and not f["supervisor"].calls       # không Coder, không node chat
    assert env.calls == [{"pages": ["cua_hang"], "start": date(2026, 11, 1), "end": date(2026, 11, 30),
                          "user_id": "7", "role": "boss"}]
    last = out["messages"][-1].content
    assert URL in last and "01/11/2026–30/11/2026" in last and "24 giờ" in last
    assert out["dashboard_done"] and not out["coder_done"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["dashboard", "Cho mình xem dashboard tổng quan nhé"])
async def test_dashboard_shortcut_uses_no_llm_at_all(env, text):
    f = env()
    out = await run(text)
    assert not any(x.calls for x in f.values())
    assert env.calls[0]["pages"] == ["tong_quan"] and env.calls[0]["start"] is None   # tuần trọn vẹn gần nhất
    assert URL in out["messages"][-1].content and "tuần trọn vẹn gần nhất" in out["messages"][-1].content


@pytest.mark.asyncio
async def test_dashboard_command_without_args_uses_no_llm(env):
    assert dashboard_prompt("") == PROMPT_DASHBOARD
    f = env()
    out = await run(dashboard_prompt(""))                # "/dashboard" = tổng quan tuần trước
    assert not any(x.calls for x in f.values())
    c = env.calls[0]
    last_week = resolve_period("tuần trước")
    assert c["pages"] == ["tong_quan"] and (c["start"], c["end"]) == (last_week.start, last_week.end)
    assert URL in out["messages"][-1].content


@pytest.mark.asyncio
async def test_dashboard_shortcut_reads_simple_period(env):
    f = env()
    await run("dashboard tháng này")
    assert not any(x.calls for x in f.values())
    c = env.calls[0]
    assert c["start"].day == 1 and c["end"] >= c["start"]


@pytest.mark.asyncio
async def test_chart_with_data_question_goes_dashboard_coder_chat(env):
    f = env(analyst=[AnalystOutput(question="x", intent="lookup", needs_chart=True, period_text="tuần trước")],
            coder=[AIMessage(content="doanh thu=1000")],
            supervisor=[AIMessage(content=f"Doanh thu 1.000 ₫. Biểu đồ: {URL}")])
    out = await run("doanh thu tuần trước, vẽ biểu đồ")
    assert env.calls[0]["pages"] == ["tong_quan"]                    # không chọn trang -> tổng quan
    assert f["coder"].calls and f["supervisor"].calls
    assert URL in C.extract_text(f["supervisor"].calls[0][0].content)  # link tới được node chat
    assert out["dashboard_done"] and out["coder_done"]


@pytest.mark.asyncio
async def test_custom_dashboard_is_not_built(env):
    f = env(analyst=[AnalystOutput(question="x", intent="dashboard", needs_dashboard=True, dashboard_pages=["custom"])])
    out = await run("dashboard tỷ lệ nhân viên nghỉ việc")
    assert not env.calls and not f["coder"].calls and not f["supervisor"].calls
    assert "trang có sẵn" in out["messages"][-1].content and "Kho nguyên vật liệu" in out["messages"][-1].content


# ---------------------------------------------------------------- hàm thuần

def test_choose_pages():
    assert D.choose_pages({"intent": "dashboard", "dashboard_pages": []}) == ([], None)       # 5 trang chính
    assert D.choose_pages({"intent": "lookup", "needs_chart": True}) == (["tong_quan"], None)
    assert D.choose_pages({"intent": "dashboard", "dashboard_pages": ["custom"]}) == (None, None)
    pages, note = D.choose_pages({"intent": "dashboard", "dashboard_pages": ["san_pham", "custom"]})
    assert pages == ["san_pham"] and note == D.NOTE_PARTLY_CUSTOM


def test_answer_text_marks_partial_period_and_errors():
    r = T.PresetDashboard(True, url=URL, pages=("Doanh thu",), d_from=date(2026, 12, 7), d_to=date(2026, 12, 9),
                          p_from=date(2026, 12, 4), p_to=date(2026, 12, 6), ttl_hours=24)
    text = D.answer_text(r, default_period=False, today=date(2026, 12, 9))
    assert "chưa đủ ngày" in text and URL in text
    assert D.answer_text(T.PresetDashboard(False, "Không tạo được dashboard: x"),
                         default_period=True, today=date(2026, 12, 9)) == "Không tạo được dashboard: x"


@pytest.mark.parametrize("text,expected", [
    ("dashboard", "dashboard"), ("Tạo dashboard tổng quan tuần trước.", "dashboard"),
    ("dashboard doanh thu tháng này", "dashboard"),
    ("dashboard cửa hàng", None), ("tạo dashboard giúp", None), ("dashboard doanh thu theo kênh tuần trước", None),
])
def test_dashboard_rule_only_matches_overview(text, expected):
    assert R.match_rule(text) == expected


def test_supervisor_routes_dashboard_before_coder_and_ends():
    cfg = load_agents_config()
    brief = {"intent": "dashboard", "needs_dashboard": True}
    assert decide_next({"brief": brief, "handoffs": 1}, cfg) == "dashboard"
    assert decide_next({"brief": brief, "handoffs": 2, "dashboard_done": True}, cfg) == END_MARK
    chart = {"intent": "lookup", "needs_chart": True}
    assert decide_next({"brief": chart, "handoffs": 2, "dashboard_done": True}, cfg) == "coder"
    assert decide_next({"brief": chart, "handoffs": 3, "dashboard_done": True, "coder_done": True}, cfg) == "chat"
