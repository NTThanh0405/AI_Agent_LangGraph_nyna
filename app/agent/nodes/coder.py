# app/agent/nodes/coder.py
# Coder: viết và chạy SQL (list_tables, describe_table, run_select_query). Quyền đọc bảng theo role
# do chính các tool kiểm tra (permissions.py + guard.py), node này không tự nới quyền.
# Tài liệu cố định (được cache): thuật ngữ, ví dụ SQL, tri thức kho NVL (nvl_context.md).
from app.agent import knowledge
from app.agent.business_config import load_thresholds
from app.agent.nodes._worker import make_worker_node
from app.agent.tools import TOOLS_BY_AGENT


def nvl_threshold_section(state: dict) -> list:
    """Ngưỡng kho NVL đang đặt (config/thresholds.yaml, tự nạp lại khi file đổi). Nằm ở phần ĐỔI THEO LƯỢT của
    system prompt (không phá cache), để cả SELECT coder tự viết cũng so đúng mức cho phép."""
    allowed = load_thresholds().usage_variance_allowed_pct
    if allowed is None:
        return ["Mức hao hụt NVL cho phép: chưa đặt (chỉ nêu số chênh lệch, không kết luận vượt/thất thoát)."]
    return [f"Mức hao hụt NVL cho phép: dùng lố tối đa {allowed:g}% so với định mức, theo % số lượng của từng NVL "
            "(chỉ chiều dùng lố; người hỏi nói mức khác thì dùng mức của họ)."]


def make_coder_node(tools=None):
    return make_worker_node(
        "coder", TOOLS_BY_AGENT["coder"] if tools is None else tools,
        loop_key="coder_messages", steps_key="coder_steps", done_key="coder_done", notes_key="coder_notes",
        docs=lambda: [knowledge.glossary(), knowledge.sql_examples(), knowledge.nvl_context()],
        extra_sections=nvl_threshold_section,
    )
