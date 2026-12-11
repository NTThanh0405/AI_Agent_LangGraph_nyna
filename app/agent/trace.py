# app/agent/trace.py
# Thu thập "dấu vết" của MỘT lượt hỏi để ghi vào agent_state.audit_log (app/audit.py):
#   - TurnTracker: callback LangChain gắn vào config của graph, tự lan xuống mọi lời gọi LLM trong node.
#     Ghi node nào đã chạy (route) và mỗi lần gọi model: model, token vào/ra, token cache.
#   - build_trace(state, tracker): ghép thêm phần đọc từ state cuối lượt: intent, kỳ, ready_tool,
#     các tool Coder đã gọi (tên + tham số + lỗi hay không) và câu SQL tự viết (run_select_query).
# Mục đích: xem lại câu hỏi hay gặp / tốn token / bị chấm 👎 để biến thành SQL viết sẵn (không tự học).
# Không lưu câu trả lời hay bảng số liệu, chỉ lưu thứ cần để phân tích cách dùng.

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Optional

from langchain_core.callbacks import AsyncCallbackHandler
from langchain_core.messages import AIMessage, ToolMessage

logger = logging.getLogger(__name__)

MAX_ARG_CHARS = 4000    # cắt tham số tool quá dài (SQL rất dài) khi lưu
MAX_TOOL_CALLS = 40     # một lượt hiếm khi quá vài chục lần gọi tool


class TurnTracker(AsyncCallbackHandler):
    """Ghi node LangGraph đã chạy và token của từng lần gọi model trong một lượt."""

    def __init__(self) -> None:
        super().__init__()
        self.route: list[str] = []
        self.llm_calls: list[dict] = []
        self._node: dict = {}
        self._started: dict = {}

    async def on_chain_start(self, serialized, inputs, *, run_id, metadata=None, name=None, **kw):
        node = (metadata or {}).get("langgraph_node")
        # chỉ tính lần chạy của chính node (không tính runnable con bên trong node)
        if node and (name or kw.get("name")) == node and (not self.route or self.route[-1] != node):
            self.route.append(node)

    async def on_chat_model_start(self, serialized, messages, *, run_id, metadata=None, **kw):
        self._node[run_id] = (metadata or {}).get("langgraph_node") or "?"
        self._started[run_id] = time.monotonic()

    async def on_llm_end(self, response, *, run_id, **kw):
        node = self._node.pop(run_id, "?")
        started = self._started.pop(run_id, None)
        for gens in response.generations:
            for g in gens:
                msg = getattr(g, "message", None)
                if msg is None:
                    continue
                um = getattr(msg, "usage_metadata", None) or {}
                det = um.get("input_token_details") or {}
                meta = getattr(msg, "response_metadata", None) or {}
                self.llm_calls.append({
                    "node": node,
                    "model": meta.get("model_name") or meta.get("model") or "?",
                    "input": int(um.get("input_tokens") or 0),   # langchain: đã gồm token đọc/ghi cache
                    "output": int(um.get("output_tokens") or 0),
                    "cache_read": int(det.get("cache_read") or 0),
                    "cache_write": int(det.get("cache_creation") or 0),
                    "ms": int((time.monotonic() - started) * 1000) if started else None,
                })


@dataclass
class TurnTrace:
    """Những gì một lượt hỏi đã làm (để ghi audit_log)."""

    route: list[str] = field(default_factory=list)
    intent: Optional[str] = None
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    ready_tool: Optional[str] = None
    tool_calls: list[dict] = field(default_factory=list)   # [{name, args, error}]
    sql: list[str] = field(default_factory=list)            # SQL Coder tự viết (run_select_query)
    llm_calls: list[dict] = field(default_factory=list)

    @property
    def models(self) -> list[str]:
        return sorted({c["model"] for c in self.llm_calls})

    def total(self, key: str) -> int:
        return sum(int(c.get(key) or 0) for c in self.llm_calls)

    @property
    def smalltalk(self) -> bool:
        """Chào hỏi đi thẳng tới chat: không có gì để chấm điểm."""
        return "chat" in self.route and not ({"analyst", "dashboard", "coder"} & set(self.route))


def _cut(v: Any) -> Any:
    if isinstance(v, str) and len(v) > MAX_ARG_CHARS:
        return v[:MAX_ARG_CHARS] + "…"
    if isinstance(v, dict):
        return {k: _cut(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_cut(x) for x in v]
    return v


def tool_calls_of(loop: list) -> tuple[list[dict], list[str]]:
    """Từ coder_messages: danh sách lần gọi tool (kèm lỗi hay không) và các câu SQL tự viết."""
    errors = {m.tool_call_id for m in loop if isinstance(m, ToolMessage) and getattr(m, "status", "") == "error"}
    calls, sql = [], []
    for m in loop:
        if not isinstance(m, AIMessage):
            continue
        for c in m.tool_calls or []:
            args = c.get("args") or {}
            calls.append({"name": c.get("name"), "args": _cut(args), "error": c.get("id") in errors})
            if c.get("name") == "run_select_query" and isinstance(args.get("sql"), str):
                sql.append(_cut(args["sql"]))
    return calls[:MAX_TOOL_CALLS], sql[:MAX_TOOL_CALLS]


def build_trace(state: Optional[dict], tracker: TurnTracker) -> TurnTrace:
    """Không raise: state lỗi/thiếu thì chỉ còn phần tracker đã ghi được."""
    trace = TurnTrace(route=list(tracker.route), llm_calls=list(tracker.llm_calls))
    if not state:
        return trace
    try:
        brief = state.get("brief") or {}
        trace.intent = brief.get("intent")
        trace.period_start = brief.get("period_start")
        trace.period_end = brief.get("period_end")
        trace.ready_tool = brief.get("ready_tool")
        trace.tool_calls, trace.sql = tool_calls_of(list(state.get("coder_messages") or []))
        if state.get("clarify_asked") and brief.get("clarify_question"):  # lượt này chỉ hỏi lại người dùng
            trace.tool_calls.append({"name": "hoi_lai", "args": {"question": _cut(brief["clarify_question"])},
                                     "error": False})
        if state.get("dashboard_done"):
            trace.tool_calls.append({"name": "dashboard", "args": {"pages": brief.get("dashboard_pages") or []},
                                     "error": "Link xem" not in (state.get("dashboard_notes") or "")})
    except Exception:
        logger.exception("Không đọc được dấu vết lượt hỏi")
    return trace
