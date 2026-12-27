# app/agent/nodes/supervisor.py
# Điều phối: quyết định agent tiếp theo sau mỗi bước. KHÔNG gọi LLM và KHÔNG có tool dữ liệu
# (nhanh, rẻ, đoán được); phần tổng hợp câu trả lời cuối do node `chat` làm.
#
#   chào hỏi / "báo cáo hôm nay" / "dashboard [tổng quan] [tuần này|trước...]" -> đường tắt (router_rules)
#   analyst -> dashboard (code, không LLM) -> END          yêu cầu chỉ là dashboard (intent "dashboard")
#   analyst -> dashboard -> coder -> chat                   câu hỏi số liệu có kèm biểu đồ
#   analyst -> coder -> chat                                câu hỏi số liệu
#   analyst báo intent "other" (không cần dữ liệu) -> chat luôn
#   analyst thấy câu hỏi mơ hồ (brief.clarify_question) -> gửi câu hỏi lại rồi END (không coder, không chat).
#     Mỗi lần chỉ hỏi lại 1 lượt: lượt ngay sau câu hỏi lại thì làm tiếp với cách hiểu hợp lý nhất (notes).
# Quá max_handoffs thì chuyển thẳng sang chat để chốt câu trả lời bằng những gì đã có.

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from app.agent import ads_brand
from app.agent.models import AgentsConfig, load_agents_config
from app.agent.nodes import router_rules
from app.agent.nodes._common import last_human_text

END_MARK = "end"
CLARIFY = "clarify"


def wants_visual(brief: dict) -> bool:
    return bool(brief.get("needs_chart") or brief.get("needs_dashboard") or brief.get("intent") == "dashboard")


def decide_next(state: dict, cfg: AgentsConfig) -> str:
    """Hàm thuần (dễ test): agent tiếp theo dựa trên state hiện tại."""
    if (state.get("handoffs") or 0) >= cfg.max_handoffs:
        return "chat"
    brief = state.get("brief")
    if brief is None:
        return "analyst"
    if brief.get("clarify_question") and state.get("may_clarify", True):
        return CLARIFY
    if brief.get("intent") == "other":
        return "chat"
    if wants_visual(brief) and not state.get("dashboard_done"):
        return "dashboard"
    if brief.get("intent") == "dashboard":  # node dashboard đã viết câu trả lời cuối, không cần LLM nữa
        return END_MARK
    if not state.get("coder_done"):
        return "coder"
    return "chat"


async def supervisor_node(state: dict, config: RunnableConfig) -> dict:
    handoffs = state.get("handoffs") or 0
    update: dict = {"handoffs": handoffs + 1}

    if handoffs == 0:
        # Lượt trước vừa hỏi lại -> lượt này không hỏi lại nữa (tránh hỏi vòng vòng). Mặc định lượt này chưa hỏi.
        update["may_clarify"] = not state.get("clarify_asked")
        update["clarify_asked"] = False
        # câu /suyluan lượt trước bị hỏi lại -> câu trả lời của người dùng vẫn suy luận sâu
        update["deep"] = bool(state.get("deep") or state.get("deep_pending"))
        update["deep_pending"] = False
        state = {**state, **update}
        # đường tắt chỉ xét ở lần đầu của lượt
        text = last_human_text(state["messages"])
        # trả lời câu hỏi lại về nhãn ads ("ucav") -> ghép với câu gốc; ghép ra "dashboard ads ucav" thì dựng ngay
        merged = ads_brand.merge_reply(state["messages"])
        if merged and router_rules.match_rule(merged) == "dashboard":
            return {**update, "next_agent": "dashboard", "brief": router_rules.dashboard_brief(merged)}
        scopes = (config.get("configurable") or {}).get("user_scopes")
        kind = ads_brand.ask_kind(text) if update["may_clarify"] and not merged and (scopes is None or "ads" in scopes) else None
        if kind:  # chỉ gõ "ads ucav": hỏi cần dashboard hay số liệu
            return {**update, "next_agent": END_MARK, "clarify_asked": True, "messages": [AIMessage(content=kind)]}
        rule = router_rules.match_rule(text)
        if rule == "smalltalk":
            return {**update, "next_agent": "chat", "brief": {"question": last_human_text(state["messages"]), "intent": "other"}}
        if rule == "report" and not update["deep"]:  # /suyluan: không dùng báo cáo dựng sẵn
            cfgv = config.get("configurable") or {}
            text = await router_rules.build_report_text(str(cfgv.get("user_id") or state.get("user_id")),
                                                        cfgv.get("user_role") or state.get("user_role") or "")
            return {**update, "next_agent": END_MARK, "messages": [AIMessage(content=text)]}
        if rule == "dashboard":  # dựng ngay bằng code, bỏ qua cả Analyst: lượt này không tốn token
            brief = router_rules.dashboard_brief(last_human_text(state["messages"]))
            return {**update, "next_agent": "dashboard", "brief": brief}

    nxt = decide_next(state, load_agents_config())
    if nxt == CLARIFY:  # câu hỏi lại do Analyst viết là câu trả lời của lượt này: không tốn thêm lần gọi LLM
        question = state["brief"]["clarify_question"]
        return {**update, "next_agent": END_MARK, "clarify_asked": True,
                "deep_pending": bool(state.get("deep")), "messages": [AIMessage(content=question)]}
    return {**update, "next_agent": nxt}


def route_from_supervisor(state: dict) -> str:
    return state.get("next_agent") or "chat"
