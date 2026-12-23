# app/agent/state.py
# State chạy xuyên suốt graph v2 (supervisor + analyst/coder + dashboard + chat).
# `messages` CHỈ chứa hội thoại thật (người dùng và câu trả lời cuối), được checkpoint lưu giữa các lượt.
# Vòng tool của coder nằm riêng trong coder_messages và bị xoá đầu mỗi lượt,
# nên lịch sử không bao giờ có tool_use dở dang. Các trường còn lại là điều phối trong MỘT lượt hỏi
# và được runner đặt lại bằng new_turn_state().

from typing import Annotated, Any, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

RESET = "__reset__"  # giá trị đặc biệt để xoá danh sách tin của vòng tool


def loop_reducer(left, right):
    """Như add_messages, nhưng nhận [RESET] để xoá sạch danh sách (đặt lại đầu mỗi lượt)."""
    if right is None:
        return left or []
    if isinstance(right, list) and right and right[0] == RESET:
        return add_messages([], right[1:]) if len(right) > 1 else []
    return add_messages(left or [], right)


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    user_id: Optional[str]
    user_role: Optional[str]  

    # ---- điều phối trong một lượt ----
    brief: Optional[dict[str, Any]]      # AnalysisBrief.model_dump(mode="json")
    next_agent: Optional[str]            # analyst | coder | dashboard | chat | end
    handoffs: int                        # số lần supervisor đã chạy trong lượt (chống lặp vô hạn)
    coder_done: bool
    coder_steps: int
    coder_notes: Optional[str]           # tổng kết của Coder: SQL đã dùng + số liệu chính
    coder_messages: Annotated[list[AnyMessage], loop_reducer]
    dashboard_done: bool                 # node dashboard (code, không LLM) đã chạy
    dashboard_notes: Optional[str]       # link + kỳ của dashboard, hoặc lý do không dựng được
    deep: bool                           # người dùng hỏi bằng /suyluan: node chat soạn bằng deep_model

    # ---- hỏi lại khi câu hỏi mơ hồ (KHÔNG đặt lại trong new_turn_state: phải nhớ sang lượt sau) ----
    clarify_asked: bool                  # lượt này (sau khi xong: lượt trước) bot đã hỏi lại người dùng
    may_clarify: bool                    # lượt này còn được hỏi lại không (False nếu lượt trước vừa hỏi lại)
    deep_pending: bool                   # câu /suyluan bị hỏi lại: lượt trả lời vẫn suy luận sâu


def new_turn_state(user_id: str, role: str, human_message, deep: bool = False) -> dict:
    """State đầu vào cho một lượt hỏi: tin mới + đặt lại mọi trường điều phối của lượt trước."""
    return {
        "messages": [human_message],
        "user_id": user_id,
        "user_role": role,
        "brief": None,
        "next_agent": None,
        "handoffs": 0,
        "coder_done": False,
        "coder_steps": 0,
        "coder_notes": None,
        "coder_messages": [RESET],
        "dashboard_done": False,
        "dashboard_notes": None,
        "deep": deep,
    }
