# app/agent/nodes/router_rules.py
# Luật cứng đường tắt, KHÔNG gọi LLM: câu quen thuộc được xử lý ngay.
#   "báo cáo hôm nay/hôm qua/sáng"  -> dựng đúng báo cáo như bản gửi 7h sáng (reports/builder.py)
#   chào hỏi / cảm ơn              -> đi thẳng tới câu trả lời, bỏ qua bước phân tích
#   "dashboard [tổng quan|doanh thu] [tuần/tháng này|trước]" (cả lệnh /dashboard không kèm gì)
#                                   -> dựng trang tong_quan bằng code, bỏ qua cả Analyst (không tốn token)
#   "dashboard ads / chi phí ads / quảng cáo [tuần/tháng này|trước]" -> dashboard chi phí Ads (chi_phi_ads);
#      phải nêu nhãn (ads coffee | ucav | mupi), chưa nêu thì node dashboard hỏi lại
# builder.py được import TRONG hàm để agent không import reports ở cấp module (tránh vòng import).

import logging
import re
import unicodedata
from typing import Optional

from app.agent import ads_brand
from app.agent.contracts import ADS_PAGE, AnalysisBrief
from app.agent.periods import PeriodError, resolve_period

logger = logging.getLogger(__name__)

# Mục dùng khi người hỏi không có cấu hình riêng trong reports.yaml
DEFAULT_REPORT_SECTIONS = ("kpi_summary", "revenue_by_channel", "top_products")

_REPORT_RE = re.compile(
    r"^(cho (minh|toi|em) )?(xem |gui )?bao cao( kinh doanh)?( sang)?( hom (nay|qua))?( di| nhe)?$"
)
_SMALLTALK_RE = re.compile(
    r"^(xin chao|chao|chao ban|chao bot|hello|hi|hey|alo|cam on|cam on ban|thanks|thank you|ok|oke|okie)$"
)

# Câu chỉ xin dashboard tổng quan: "dashboard", "tạo dashboard tổng quan tuần trước", "cho tôi xem dashboard tháng này"
_DASHBOARD_RE = re.compile(
    r"^(tao |xem |gui |lam |mo )?(cho (minh|toi|em) )?(xem |gui )?dashboard"
    r"( tong quan| doanh thu| (?P<ads>(?:chi phi )?(?:ads|quang cao)(?: meta| facebook)?)"
    r"(?P<brand>(?: va)? (?:coffee|cafe|ca phe|ucav|mupi(?: ?land)?))*)?"
    r"(?: (?P<period>(?:tuan|thang) (?:nay|truoc)))?( di| nhe)?$"
)
_PERIOD_TEXT = {"tuan nay": "tuần này", "tuan truoc": "tuần trước", "thang nay": "tháng này", "thang truoc": "tháng trước"}
DASHBOARD_SHORTCUT_PAGES = ["tong_quan"]

MSG_NO_REPORT ="Mình chưa dựng được báo cáo lúc này (có thể bạn chưa có quyền xem các mục báo cáo hoặc dữ liệu đang lỗi). Bạn thử lại sau nhé."


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d")
    t = re.sub(r"[^\w\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def match_rule(text: str) -> Optional[str]:
    """Trả "report" | "smalltalk" | "dashboard" | None. Chỉ khớp khi CẢ câu là câu quen (câu dài có thêm
    yêu cầu thì đi qua agent như bình thường)."""
    t = _normalize(text or "")
    if not t:
        return None
    if _REPORT_RE.match(t):
        return "report"
    if _SMALLTALK_RE.match(t):
        return "smalltalk"
    if _DASHBOARD_RE.match(t):
        return "dashboard"
    return None


def dashboard_brief(text: str) -> dict:
    """Bản tóm tắt cho đường tắt dashboard (thay cho Analyst): trang tổng quan (hoặc chi phí Ads) + kỳ trong câu
    (không nói kỳ = tuần trọn vẹn gần nhất / ngày ads mới nhất, do node dashboard tự chọn)."""
    q = (text or "").strip()[:2000] or "dashboard"
    m = _DASHBOARD_RE.match(_normalize(text or ""))
    start = end = None
    if m and m.group("period"):
        try:
            p = resolve_period(_PERIOD_TEXT[m.group("period")])
            start, end = p.start, p.end
        except PeriodError:
            pass
    pages = [ADS_PAGE] if m and m.group("ads") else DASHBOARD_SHORTCUT_PAGES
    brief = AnalysisBrief(question=q, intent="dashboard", needs_dashboard=True,
                          dashboard_pages=pages, period_start=start, period_end=end,
                          ads_brands=ads_brand.detect_brands(q) if pages == [ADS_PAGE] else [])
    return brief.model_dump(mode="json")


async def build_report_text(user_id: str, role: str) -> str:
    """Dựng báo cáo ngày hôm qua cho người hỏi. Mục lấy từ cấu hình riêng của họ trong reports.yaml,
    không có thì dùng mặc định. builder.build_report kiểm tra quyền từng mục theo role."""
    from app.db.pool import get_data_pool
    from app.reports.builder import ReportError, build_report
    from app.reports.subscriptions import get_store

    sections = DEFAULT_REPORT_SECTIONS
    try:
        cfg = get_store().get()
        mgr = cfg.managers.get(int(user_id)) if cfg else None
        if mgr and mgr.sections:
            sections = tuple(mgr.sections)
    except (ValueError, TypeError):
        pass
    try:
        built = await build_report(get_data_pool(role), role, sections)
    except ReportError:
        logger.warning("Đường tắt báo cáo: không dựng được (user_id=%s, role=%s)", user_id, role)
        return MSG_NO_REPORT
    return built.text
