# app/agent/nodes/_worker.py
# Node "worker" dùng chung cho Coder và Designer: vòng LLM <-> tool riêng của từng agent.
# - Chỉ bind đúng tool của agent (TOOLS_BY_AGENT), vòng tool lưu ở state[loop_key], không lẫn vào messages.
# - Đủ max_steps (config/agents.yaml) mà vẫn đòi tool thì ép tổng kết bằng dữ liệu đã có.
# - Không đưa chữ tổng kết vào messages (tránh tin AI kết thúc hội thoại); lưu ở state[notes_key].
# - fast_route(state) đúng và agent có fast_model (agents.yaml) thì cả vòng dùng model rẻ + fast_docs.
#   Quyết định dựa trên bản tóm tắt (không đổi trong vòng), nên mọi bước của một vòng cùng một model.

import logging

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig

from app.agent.models import has_fast_model, load_agents_config
from app.agent.nodes import _common as C

logger = logging.getLogger(__name__)

FORCE_FINISH = (
    "Đã hết số bước cho phép. Không gọi thêm tool. Hãy tổng kết ngay bằng dữ liệu đã lấy được "
    "và nói rõ phần nào còn thiếu."
)


def make_worker_node(agent: str, tools: list, loop_key: str, steps_key: str, done_key: str, notes_key: str,
                     docs=None, extra_sections=None, fast_route=None, fast_docs=None):
    """docs() -> list[str]: tài liệu nghiệp vụ CỐ ĐỊNH (được cache). extra_sections(state) -> list[str|None]:
    ngữ cảnh đổi theo lượt (ngoài bản tóm tắt). fast_route(state) -> bool: dùng model rẻ của agent;
    fast_docs(state) -> list[str] thay cho docs() khi đi đường rẻ (None = dùng docs())."""

    async def node(state: dict, config: RunnableConfig) -> dict:
        spec = load_agents_config().get(agent)
        steps = state.get(steps_key) or 0
        loop = list(state.get(loop_key) or [])
        forced = steps >= spec.max_steps

        sections = [C.brief_section(state.get("brief"))]
        if extra_sections:
            sections += extra_sections(state)
        fast = bool(fast_route and fast_route(state)) and has_fast_model(agent)
        doc_list = fast_docs(state) if fast and fast_docs else (docs() if docs else ())
        system = C.system_message(agent, config, doc_list, *sections)

        llm = C.get_fast_llm(agent) if fast else C.get_llm(agent)
        if steps == 0:
            logger.info("%s: đường %s", agent, "rẻ (fast_model)" if fast else "thường")
        if tools:
            llm = llm.bind_tools(tools)
        msgs = [system, *C.plain_history(state["messages"]), *loop]
        if forced:
            msgs.append(HumanMessage(content=FORCE_FINISH))
        resp = await llm.ainvoke(msgs)

        if getattr(resp, "tool_calls", None) and not forced:
            return {loop_key: [resp], steps_key: steps + 1}
        notes = C.extract_text(resp.content).strip()
        return {done_key: True, notes_key: notes or "(không có ghi chú)"}

    return node
