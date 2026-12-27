# app/agent/tools/ads_dashboard.py
# Dashboard CHI PHÍ ADS (trang "chi_phi_ads"): dựng bằng code, không gọi LLM. Đọc số liệu như tool ads_performance
# (ads_tools.load_ads_context: quyền khối ads + Google Sheet + doanh thu dwh), gói thành JSON gọn rồi nhúng vào
# ads_template.TEMPLATE; ghi file bằng dashboard_tools.save_html (tên ngẫu nhiên, cùng thư mục / hạn / dọn dẹp).
#   - Tháng hiển thị = tháng của ngày cuối kỳ hỏi (không quá ngày có số liệu mới nhất); bỏ trống = ngày trọn vẹn
#     mới nhất (hôm nay đang chạy dở thì không lấy).
#   - Nhúng các dòng ngày × chiến dịch của tháng đó (+ ngày liền trước để so sánh), tổng theo tháng × page của
#     6 tháng gần nhất và doanh thu theo tháng (Ads / Doanh thu).

import logging
from datetime import date, datetime, timedelta
from typing import Optional

from app.agent.ads_brand import ASK_BRAND
from app.agent.tools import ads_metrics as M
from app.agent.tools import dashboard_tools as T
from app.agent.tools.ads_config import AdsConfigError
from app.agent.tools.ads_data import AdsDataError
from app.agent.tools.ads_house import build_house_payload
from app.agent.tools.ads_house_template import render_house_html
from app.agent.tools.ads_template import render_ads_html
from app.agent.tools.ads_tools import (
    FEE_NOTE, HISTORY_MONTHS, AdsAccessDenied, AdsContext, _has_scope, default_day, load_ads_context,
)
from app.config import get_settings

logger = logging.getLogger(__name__)

PAGE_NAME = "chi_phi_ads"
PAGE_TITLE = "Chi phí Ads"
# Các trang bên trong dashboard của từng nhãn, để mô tả trong câu trả lời.
INNER_PAGES = {
    "coffee": "Tổng quan tháng và Hằng ngày (chọn ngày, lọc page / loại ads / nhóm nội dung)",
    "ucav": "Hằng ngày, Theo tuần và Tổng quan tháng (lọc Facebook / Instagram)",
    "mupi": "Hằng ngày, Theo tuần và Tổng quan tháng (lọc Facebook / Instagram)",
}


def _r(x: float) -> float:
    return round(x, 2) if x % 1 else int(x)


def build_payload(ctx: AdsContext, as_of: date, *, generated: str = "", expires: str = "") -> dict:
    """JSON nhúng vào template. Hàm thuần (test được không cần mạng/DB)."""
    cfg, data = ctx.cfg, ctx.data
    cur_rev = ctx.revenue_for(as_of)       # doanh thu tháng này lũy kế đúng tới as_of (lệch kỳ -> None)
    first = as_of.replace(day=1)
    start = first - timedelta(days=1)          # ngày liền trước đầu tháng: để so "hôm trước" của ngày 01
    pages = list(dict.fromkeys(list(cfg.tabs.values()) + [r.page for r in data.rows]))
    page_idx = {p: i for i, p in enumerate(pages)}
    groups = [g.name for g in cfg.groups] + [cfg.other_group]
    groups += sorted({r.group for r in data.rows} - set(groups))
    group_idx = {g: i for i, g in enumerate(groups)}

    days: list[str] = []
    day_idx: dict[date, int] = {}
    rows = []
    for r in data.rows:
        if not (start <= r.ngay <= as_of):
            continue
        if r.spend <= 0 and not (r.engagement or r.messages or r.clicks or r.impressions):
            continue
        if r.ngay not in day_idx:
            day_idx[r.ngay] = -1
        rows.append(r)
    for d in sorted(day_idx):
        day_idx[d] = len(days)
        days.append(d.isoformat())
    packed = [[day_idx[r.ngay], page_idx[r.page], r.ad_type, r.post, group_idx[r.group], _r(r.spend),
               _r(r.impressions), _r(r.reach), _r(r.clicks), _r(r.engagement), _r(r.messages),
               -1 if r.ig_visits is None else _r(r.ig_visits), 1 if r.clicks_estimated else 0, r.date_code] for r in rows]

    months = []
    hist = M.recent_months(as_of, HISTORY_MONTHS)
    by = M.spend_by_month_page(data.rows, hist, as_of)
    for m in hist:
        key = M.month_key(m)
        tot = sum(by[key].values())
        rev = cur_rev if key == M.month_key(as_of) else ctx.revenue.get(key)
        months.append({"key": key, "label": f"T{m.month}", "current": key == M.month_key(as_of),
                       "by_page": {p: round(v) for p, v in by[key].items()},
                       "ads_dt": (tot / rev) if rev and tot else None})

    kpi = cfg.month_kpi(M.month_key(as_of))
    groups_out = []
    src_kpi = cfg.revenue_sources.get(M.month_key(as_of), {})
    for name in groups:
        g = cfg.group(name)
        groups_out.append({"name": name, "rev": g.revenue_source if g else "",
                           "kpi": src_kpi.get(g.kpi_source) if g and g.kpi_source else None})
    return {
        "generated": generated, "expires": expires,
        "read_at": data.read_at.strftime("%H:%M %d/%m/%Y") if data.read_at else "",
        "fee_note": FEE_NOTE,
        "as_of": as_of.isoformat(),
        "month": {"key": M.month_key(as_of), "label": as_of.strftime("%m/%Y"), "short": f"T{as_of.month}",
                  "first": first.isoformat(), "days_in_month": M.days_in_month(as_of)},
        "days": days,
        "pages": [{"name": p, "label": cfg.pages[p].label if p in cfg.pages else p,
                   "platform": cfg.pages[p].platform if p in cfg.pages else "Facebook"} for p in pages],
        "types": [{"code": t.code, "label": t.label, "result": t.result} for t in cfg.ad_types.values()],
        "groups": groups_out,
        "th": {p: {k: list(v) for k, v in m.items()} for p, m in data.thresholds.items()},
        "th_source": data.thresholds_source,
        "kpi": None if kpi is None else {"budget": kpi.ads_budget, "revenue_kpi": kpi.revenue_kpi,
                                         "ratio": kpi.ads_to_revenue, "status": kpi.status},
        "revenue": {k: round(v) for k, v in ctx.revenue.items() if k != M.month_key(as_of)}
                   | ({M.month_key(as_of): round(cur_rev)} if cur_rev else {}),
        "revenue_note": ctx.revenue_note,
        "months": months,
        "rows": packed,
        "warnings": data.warnings[:10],
    }


async def ask_brand(*, user_id, role) -> str:
    """Câu hỏi lại khi người dùng xin dashboard ads mà chưa nói nhãn; không có quyền khối ads thì báo thẳng."""
    if not await _has_scope("ads", role, user_id):
        return "Người hỏi không có quyền xem khối ads (chi phí quảng cáo)."
    return ASK_BRAND


async def build_ads_dashboard(period_end: Optional[date] = None, *, user_id, role,
                              brand: str) -> T.PresetDashboard:
    """Dựng dashboard chi phí Ads của một nhãn (coffee | ucav | mupi); không raise (lỗi -> PresetDashboard(ok=False, message=...))."""
    s = get_settings()
    if not s.dashboard_base_url:
        return T.PresetDashboard(False, "Chưa cấu hình DASHBOARD_BASE_URL nên chưa tạo được dashboard.")
    try:
        today = T.VN_TODAY()
        ctx = await load_ads_context(user_id=user_id, role=role, today=today, brand=brand)
        last = ctx.data.last_day
        if last is None:
            return T.PresetDashboard(False, "Sheet báo cáo ads chưa có dòng số liệu nào nên chưa dựng được dashboard.")
        as_of = min(period_end, last) if period_end else default_day(ctx.data, today)
        if period_end and period_end < min(r.ngay for r in ctx.data.rows):
            return T.PresetDashboard(False, f"Sheet báo cáo ads không có số liệu đến {period_end:%d/%m/%Y}.")
        now = datetime.now(T.VN_TZ)
        stamps = {"generated": now.strftime("%H:%M %d/%m/%Y"),
                  "expires": (now + timedelta(hours=s.dashboard_ttl_hours)).strftime("%H:%M %d/%m/%Y")}
        if brand == "coffee":
            payload = build_payload(ctx, as_of, **stamps)
            html = render_ads_html(payload)
        else:
            payload = build_house_payload(ctx.cfg, ctx.data, as_of, brand=brand, fee_note=FEE_NOTE, **stamps)
            html = render_house_html(payload)
        url = await T.save_html(html)
    except AdsAccessDenied as e:
        return T.PresetDashboard(False, str(e))
    except (AdsConfigError, AdsDataError) as e:
        return T.PresetDashboard(False, f"Không dựng được dashboard chi phí Ads: {e}")
    except T._ChartError as e:
        return T.PresetDashboard(False, f"Không tạo được dashboard: {e}")
    except Exception as e:  # không để lỗi lạ làm sập lượt
        logger.exception("Dashboard chi phí Ads lỗi: %s", e)
        return T.PresetDashboard(False, f"Không dựng được dashboard chi phí Ads (lỗi {type(e).__name__}).")
    title = f"{PAGE_TITLE} {ctx.cfg.brand_name}"
    logger.info("Dashboard chi phí Ads %s %s (user_id=%s, role=%s, tới %s, %d dòng)",
                brand, url.rsplit("/", 1)[-1][:8], user_id, role, as_of, len(payload["rows"]))
    return T.PresetDashboard(True, url=url, title=title, pages=(title,), d_from=as_of.replace(day=1),
                             d_to=as_of, ttl_hours=s.dashboard_ttl_hours)
