# app/agent/nodes/dashboard.py
# Node "dashboard": dựng dashboard từ TRANG CÓ SẴN bằng code (dashboard_presets: bố cục + SQL viết sẵn),
# KHÔNG gọi LLM nên không tốn token cho phần dựng dashboard. Trang lấy từ brief.dashboard_pages, kỳ lấy từ
# brief.period_start/period_end (do periods.py tính từ cụm thời gian người dùng nói); không có kỳ thì dùng
# tuần trọn vẹn gần nhất. SQL vẫn đi qua guard + kiểm tra quyền của người hỏi (build_preset_dashboard).
#
#   - intent "dashboard": node tự viết câu trả lời cuối (link + kỳ) vào messages, supervisor kết thúc lượt
#     (không qua coder, không qua chat).
#   - câu hỏi số liệu có kèm biểu đồ (needs_chart): kết quả để ở dashboard_notes; coder lấy số liệu và
#     node chat đưa link vào câu trả lời.
#   - yêu cầu không khớp trang nào ("custom"): KHÔNG tự thiết kế dashboard, chỉ báo các trang có sẵn.

import logging
from datetime import date
from typing import Optional

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig

from app.agent.tools import dashboard_presets as P
from app.agent.tools import dashboard_tools as T

logger = logging.getLogger(__name__)

CUSTOM = "custom"
# Câu hỏi số liệu xin "kèm biểu đồ" mà Analyst không chọn trang: dùng trang tổng quan doanh thu.
DEFAULT_CHART_PAGES = ("tong_quan",)


def pages_catalog() -> str:
    """'- Doanh thu\n- Cửa hàng\n...' (tiêu đề các trang có sẵn) để gợi ý khi yêu cầu không khớp trang nào."""
    return "\n".join(f"- {P.PRESETS[n].get('title') or n}" for n in P.PAGE_NAMES)


MSG_NO_TEMPLATE = (
    "Hiện mình chỉ dựng được dashboard theo các trang có sẵn:\n{catalog}\n"
    "Bạn chọn một (hoặc vài) trang ở trên kèm khoảng thời gian, ví dụ \"dashboard cửa hàng tháng này\". "
    "Muốn xem số liệu khác thì cứ hỏi trực tiếp, mình trả lời bằng tin nhắn."
)
NOTE_PARTLY_CUSTOM = ("Phần yêu cầu không khớp trang có sẵn nào nên không được dựng; "
                      "bạn có thể hỏi trực tiếp để mình trả lời bằng số liệu.")


def choose_pages(brief: dict) -> tuple[Optional[list[str]], Optional[str]]:
    """(trang cần dựng | None nếu không dựng được, ghi chú thêm). Hàm thuần để test được."""
    requested = [p for p in (brief.get("dashboard_pages") or []) if p]
    pages = [p for p in requested if p != CUSTOM]
    if CUSTOM in requested and not pages:
        return None, None
    if not pages and brief.get("intent") != "dashboard":
        pages = list(DEFAULT_CHART_PAGES)
    return pages, (NOTE_PARTLY_CUSTOM if CUSTOM in requested else None)


def _brief_dates(brief: dict) -> tuple[Optional[date], Optional[date]]:
    try:
        return date.fromisoformat(brief["period_start"]), date.fromisoformat(brief["period_end"])
    except (TypeError, KeyError, ValueError):
        return None, None


def _vn(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def answer_text(r: "T.PresetDashboard", *, default_period: bool, today: date, note: Optional[str] = None) -> str:
    """Câu trả lời gửi người dùng (chữ thuần cho Telegram). Hàm thuần để test được."""
    if not r.ok:
        return r.message
    lines = []
    if default_period:
        lines.append("Bạn không nêu khoảng thời gian nên mình dùng tuần trọn vẹn gần nhất.")
    lines.append(f"Đã tạo dashboard: {', '.join(r.pages)}.")
    lines.append(f"Kỳ: {_vn(r.d_from)}–{_vn(r.d_to)}, so với kỳ trước {_vn(r.p_from)}–{_vn(r.p_to)}.")
    if r.d_to >= today:
        lines.append("Kỳ gồm cả hôm nay nên số liệu hôm nay chưa đủ ngày.")
    lines.append(f"Link xem (hết hạn sau {r.ttl_hours} giờ): {r.url}")
    if note:
        lines.append(note)
    return "\n".join(lines)


async def dashboard_node(state: dict, config: RunnableConfig) -> dict:
    brief = state.get("brief") or {}
    cfg = config.get("configurable") or {}
    user_id = cfg.get("user_id") or state.get("user_id")
    role = cfg.get("user_role") or state.get("user_role")

    pages, note = choose_pages(brief)
    if pages is None:
        text = MSG_NO_TEMPLATE.format(catalog=pages_catalog())
    else:
        start, end = _brief_dates(brief)
        r = await T.build_preset_dashboard(pages, start, end, user_id=user_id, role=role)
        if not r.ok:
            logger.info("Dashboard không dựng được (user_id=%s, pages=%s): %s", user_id, pages, r.message)
        text = answer_text(r, default_period=start is None, today=T.VN_TODAY(), note=note)

    update = {"dashboard_done": True, "dashboard_notes": text}
    if brief.get("intent") == "dashboard":  # yêu cầu chỉ là dashboard: đây là câu trả lời cuối
        update["messages"] = [AIMessage(content=text)]
    return update
