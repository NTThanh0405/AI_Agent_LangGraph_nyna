# app/agent/graph.py
# Graph v2 (supervisor + analyst + coder + dashboard):
#   START -> supervisor  +-> analyst --------------> supervisor
#                        +-> dashboard -----------> supervisor   (CODE, không LLM: trang có sẵn + SQL viết sẵn)
#                        +-> coder <-> coder_tools -> supervisor
#                        +-> chat -> END         (soạn câu trả lời cuối)
#                                 \-> reviewer -> END  (chỉ khi agents.reviewer.enabled: true)
#                        +-> END                 (đường tắt báo cáo / dashboard đã có sẵn câu trả lời)
# Chống lặp: supervisor giới hạn max_handoffs, coder giới hạn max_steps (config/agents.yaml),
# runner đặt recursion_limit theo models.recursion_limit().

from typing import Optional, Sequence

from langchain_core.tools import BaseTool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.agent.nodes._common import make_tool_node
from app.agent.nodes.analyst import analyst_node
from app.agent.nodes.chat import chat_node
from app.agent.nodes.coder import make_coder_node
from app.agent.nodes.dashboard import dashboard_node
from app.agent.nodes.reviewer import reviewer_node
from app.agent.nodes.supervisor import END_MARK, route_from_supervisor, supervisor_node
from app.agent.models import AgentConfigError, load_agents_config
from app.agent.state import AgentState
from app.agent.scopes import load_scopes_config
from app.agent.tools import TOOLS_BY_AGENT
from app.agent.tools.api_tools import unused_api_tools


def _tools_for(agent: str, allowed: Optional[set[str]]) -> list[BaseTool]:
    # Chỉ gắn tool API cho loại khối đang khai báo (HTTP / Google Sheet): đỡ token, LLM khỏi gọi nhầm
    skip = unused_api_tools(load_scopes_config())
    return [t for t in TOOLS_BY_AGENT.get(agent, [])
            if (allowed is None or t.name in allowed) and t.name not in skip]


def reviewer_enabled() -> bool:
    """Reviewer là tuỳ chọn: thiếu khối reviewer trong agents.yaml cũng coi như tắt."""
    try:
        return load_agents_config().get("reviewer").enabled
    except AgentConfigError:
        return False


def build_graph(tools: Optional[Sequence[BaseTool]] = None, checkpointer: Optional[BaseCheckpointSaver] = None):
    """`tools` (tuỳ chọn, tương thích v1): nếu truyền thì coder chỉ được dùng phần giao của
    danh sách của nó với `tools`. Bỏ trống checkpointer thì dùng MemorySaver (mất khi restart)."""
    allowed = {t.name for t in tools} if tools is not None else None
    coder_tools = _tools_for("coder", allowed)

    g = StateGraph(AgentState)
    g.add_node("supervisor", supervisor_node)
    g.add_node("analyst", analyst_node)
    g.add_node("dashboard", dashboard_node)
    g.add_node("coder", make_coder_node(coder_tools))
    g.add_node("coder_tools", make_tool_node("coder", coder_tools, "coder_messages"))
    g.add_node("chat", chat_node)

    g.add_edge(START, "supervisor")
    g.add_conditional_edges(
        "supervisor", route_from_supervisor,
        {"analyst": "analyst", "dashboard": "dashboard", "coder": "coder", "chat": "chat", END_MARK: END},
    )
    g.add_edge("analyst", "supervisor")
    g.add_edge("dashboard", "supervisor")
    # Coder xong (đã tổng kết) -> về supervisor; chưa -> chạy tool của chính nó
    g.add_conditional_edges(
        "coder", lambda state: "supervisor" if state.get("coder_done") else "coder_tools",
        {"supervisor": "supervisor", "coder_tools": "coder_tools"},
    )
    g.add_edge("coder_tools", "coder")
    if reviewer_enabled():
        g.add_node("reviewer", reviewer_node)
        g.add_edge("chat", "reviewer")
        g.add_edge("reviewer", END)
    else:
        g.add_edge("chat", END)

    return g.compile(checkpointer=checkpointer if checkpointer is not None else MemorySaver())
