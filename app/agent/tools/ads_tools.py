# app/agent/tools/ads_tools.py
# Tool ads_performance: chi phí & hiệu quả quảng cáo Meta (Facebook + Instagram) từ các tab báo cáo Adsplus trong
# Google Sheet khối `ads`, chấm theo ngưỡng hợp lý của Marketing, kèm lũy kế tháng so với ngân sách / KPI và
# Ads / Doanh thu (doanh thu từ dwh, qua queries/ads_revenue_by_month.sql).
#   - Quyền: người hỏi phải có khối `ads` (config/ads_report.yaml source.scope). Doanh thu cần thêm quyền dwh;
#     không có thì báo "không có quyền xem doanh thu", phần ads vẫn trả.
#   - Kỳ do periods.resolve_period tính. Tool không raise: lỗi trả về chuỗi tiếng Việt.
# load_ads_context() dùng chung với dashboard chi phí Ads (ads_dashboard.py).

import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.agent import scopes as _scopes
from app.agent.ads_brand import ASK_BRAND, BRANDS
from app.agent.periods import Period, PeriodError, resolve_period, today_local
from app.agent.permissions import PermissionDenied
from app.agent.tools import ads_metrics as M
from app.agent.tools._queries import QueryFailed, run_query_file
from app.agent.tools.ads_config import AdsConfig, AdsConfigError, load_ads_config
from app.agent.tools.ads_data import AdRow, AdsData, AdsDataError, load_ads_data
from app.agent.tools.ads_house import build_house_text
from app.agent.tools.sql_tools import _caller

logger = logging.getLogger(__name__)

REVENUE_SQL = "ads_revenue_by_month.sql"
HISTORY_MONTHS = 6
MAX_OUTPUT_CHARS = 14000
MAX_CAMPAIGNS = 25
FEE_NOTE = "Chi tiêu lấy từ báo cáo Adsplus, CHƯA gồm phí dịch vụ Adsplus 15% và VAT 8%."


class AdsAccessDenied(Exception):
    pass


@dataclass
class AdsContext:
    cfg: AdsConfig
    data: AdsData
    revenue: dict[str, float] = field(default_factory=dict)   # YYYY-MM -> doanh thu (lũy kế tới as_of ở tháng cuối)
    revenue_note: str = ""                                      # lý do không có doanh thu
    revenue_as_of: Optional[date] = None                        # tháng cuối trong `revenue` lũy kế tới ngày này

    def revenue_for(self, as_of: date) -> Optional[float]:
        """Doanh thu tháng của as_of, lũy kế đúng tới as_of (cùng kỳ với chi phí ads); không khớp kỳ -> None."""
        rev = self.revenue.get(M.month_key(as_of))
        if rev is None or self.revenue_as_of is None:
            return None
        if as_of == self.revenue_as_of:
            return rev
        month_done = as_of.day == M.days_in_month(as_of)
        return rev if month_done and M.month_key(as_of) < M.month_key(self.revenue_as_of) else None


async def _has_scope(scope: str, role: Optional[str], user_id) -> bool:
    try:
        return scope in await _scopes.user_scopes(role, user_id)
    except Exception as e:  # lỗi đọc quyền -> không cho (an toàn)
        logger.warning("ads: lỗi đọc quyền user_id=%s: %s", user_id, e)
        return False


async def load_revenue(as_of: date, *, role: Optional[str], user_id) -> tuple[dict[str, float], str]:
    """Doanh thu theo tháng của HISTORY_MONTHS tháng gần nhất, tháng cuối lũy kế tới as_of."""
    start = M.recent_months(as_of, HISTORY_MONTHS + 1)[0]
    period = Period(start, as_of, "range", f"từ {start:%d/%m/%Y} đến {as_of:%d/%m/%Y}")
    try:
        rows = await run_query_file(REVENUE_SQL, period, role=role, user_id=user_id)
    except PermissionDenied:
        return {}, "không có quyền xem doanh thu"
    except QueryFailed as e:
        return {}, f"chưa lấy được doanh thu ({e})"
    except Exception as e:  # DB chưa sẵn sàng...
        logger.warning("ads: lỗi lấy doanh thu: %s", e)
        return {}, "chưa lấy được doanh thu"
    out = {}
    for r in rows:
        m = r.get("thang")
        if m is not None and r.get("doanh_thu") is not None:
            out[f"{m.year}-{m.month:02d}"] = float(r["doanh_thu"])
    return out, ""


async def load_ads_context(*, user_id, role: Optional[str], today: Optional[date] = None,
                           with_revenue: bool = True, brand: str = "coffee") -> AdsContext:
    """Cấu hình + số liệu ads của một nhãn (+ doanh thu dwh, chỉ ads coffee). Raise AdsAccessDenied / AdsConfigError / AdsDataError."""
    cfg = load_ads_config(brand=brand)
    if not await _has_scope(cfg.scope, role, user_id):
        raise AdsAccessDenied(f"Người hỏi không có quyền xem khối {cfg.scope} (chi phí quảng cáo).")
    today = today or today_local()
    data = await load_ads_data(cfg, today)
    ctx = AdsContext(cfg, data)
    as_of = default_day(data, today)
    if with_revenue and as_of and brand == "coffee":
        ctx.revenue, ctx.revenue_note = await load_revenue(as_of, role=role, user_id=user_id)
        ctx.revenue_as_of = as_of
    return ctx


def default_day(data: AdsData, today: date) -> Optional[date]:
    """Ngày mặc định khi không nêu kỳ: ngày TRỌN VẸN có số liệu mới nhất (hôm nay mới chạy dở thì lấy ngày trước)."""
    days = sorted({r.ngay for r in data.rows})
    full = [d for d in days if d < today]
    return full[-1] if full else (days[-1] if days else None)


# ----------------------------------------------------------------------------- dựng báo cáo chữ (hàm thuần)

def _lower1(s: str) -> str:
    return s[:1].lower() + s[1:]


def _d(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _judged(label: str, value: Optional[float], text: str, rng, higher=False, unit="đ") -> str:
    j = M.judge(value, rng, higher)
    if j == "na" or rng is None:
        return f"{label} {text}"
    r = (f"{M.num(rng[0], 1 if rng[0] % 1 else 0)}–{M.num(rng[1], 1 if rng[1] % 1 else 0)}{unit}")
    return f"{label} {text} ({M.JUDGE_TEXT[j]}, ngưỡng {r})"


def _delta(cur: float, prev: Optional[float]) -> str:
    if not prev:
        return ""
    ch = (cur - prev) / prev * 100
    return f" ({'▲' if ch > 0 else '▼'} {M.num(abs(ch), 1)}% so với hôm trước)" if round(ch, 1) else " (≈ hôm trước)"


def _totals_lines(rows: list[AdRow], cfg: AdsConfig, th, prev_rows: Optional[list[AdRow]] = None) -> list[str]:
    a = M.Agg.of(rows)
    p = M.Agg.of(prev_rows) if prev_rows is not None else None
    fb = th.get("Facebook", {})
    mess = M.Agg.of(r for r in rows if r.ad_type == "Mess")
    tt = M.Agg.of(r for r in rows if r.ad_type == "TT")
    lines = [
        f"- Chi tiêu: {M.vnd(a.spend)}" + (_delta(a.spend, p.spend) if p else ""),
        "- " + _judged("CPM", a.cpm, M.vnd(a.cpm), fb.get("cpm")) + " · "
        + _judged("CPC", a.cpc, M.vnd(a.cpc), fb.get("cpc")) + " · "
        + _judged("CTR", a.ctr, M.num(a.ctr, 2) + "%" if a.ctr is not None else "–", fb.get("ctr"), True, "%")
        + " (ngưỡng Facebook cho toàn tài khoản)",
        f"- Tin nhắn mới: {M.num(a.messages)}" + (_delta(a.messages, p.messages) if p else "") + " · "
        + _judged("giá tin nhắn (ads Mess)", mess.cost_per_message, M.vnd(mess.cost_per_message),
                  fb.get("cost_per_message")),
        f"- Tương tác: {M.num(a.engagement)}" + (_delta(a.engagement, p.engagement) if p else "") + " · "
        + _judged("giá tương tác (ads TT)", tt.cost_per_engagement, M.vnd(tt.cost_per_engagement),
                  fb.get("cost_per_engagement")),
        f"- Hiển thị {M.num(a.impressions)} · click {M.num(a.clicks)}"
        + (" (một phần click là ước tính = chi tiêu ÷ CPC)" if a.clicks_estimated else ""),
    ]
    return lines


def _type_lines(rows: list[AdRow], cfg: AdsConfig, th) -> list[str]:
    out = []
    total = sum(r.spend for r in rows) or 0
    for code, t in cfg.ad_types.items():
        sub = [r for r in rows if r.ad_type == code]
        if not sub:
            continue
        a = M.Agg.of(sub)
        plat = "Instagram" if all(cfg.pages.get(r.page) and cfg.pages[r.page].platform == "Instagram" for r in sub) \
            else "Facebook"
        res = M.main_result(code, a, plat, cfg, th)
        share = M.pct(a.spend / total) if total else "–"
        if res:
            ig = (f" · lượt truy cập/follow trang IG {M.num(a.ig_visits)} (tham khảo)"
                  if a.ig_known and res.label != "Lượt truy cập trang IG" else "")
            out.append(f"- {code} ({t.label}): chi {M.vnd(a.spend)} ({share}) · {_lower1(res.label)} "
                       f"{M.num(res.count)} · " + _judged(res.metric, res.cost, M.vnd(res.cost), res.threshold) + ig)
    other = M.Agg.of(r for r in rows if r.ad_type not in cfg.ad_types)
    if other.rows:
        out.append(f"- Loại khác (không chấm): chi {M.vnd(other.spend)}")
    return out


def _page_lines(rows: list[AdRow], cfg: AdsConfig) -> list[str]:
    total = sum(r.spend for r in rows) or 0
    by = M.by_key(rows, lambda r: r.page)
    out = []
    for name, a in sorted(by.items(), key=lambda kv: -kv[1].spend):
        label = cfg.pages[name].label if name in cfg.pages else name
        out.append(f"- {label} ({name}): {M.vnd(a.spend)}" + (f" ({M.pct(a.spend / total)})" if total else ""))
    return out


def _group_lines(rows: list[AdRow], cfg: AdsConfig, th, max_campaigns: int) -> list[str]:
    total = sum(r.spend for r in rows) or 0
    out, shown = [], 0
    groups = [g.name for g in cfg.groups] + [cfg.other_group]
    for gname in groups:
        sub = [r for r in rows if r.group == gname]
        if not sub:
            continue
        a = M.Agg.of(sub)
        g = cfg.group(gname)
        src = f" · doanh thu liên quan: {g.revenue_source}" if g and g.revenue_source else ""
        out.append(f"* {gname}: chi {M.vnd(a.spend)}" + (f" ({M.pct(a.spend / total)})" if total else "")
                   + f" · tương tác {M.num(a.engagement)} · tin nhắn {M.num(a.messages)}{src}")
        for c in M.campaigns(sub):
            if c.agg.spend <= 0 or shown >= max_campaigns:
                continue
            page = cfg.pages.get(c.page)
            res = M.main_result(c.ad_type, c.agg, page.platform if page else "Facebook", cfg, th)
            extra = ""
            if res:
                j = M.judge(res.cost if res.cost is not None else M.INF, res.threshold)
                extra = f" · {res.metric} {M.vnd(res.cost)}" + (f" [{M.JUDGE_TEXT[j]}]" if j != "na" else "")
            out.append(f"    - {M.dated(c.date_code, c.post)} [{c.ad_type or '?'}, {page.label if page else c.page}]: {M.vnd(c.agg.spend)}"
                       f"{extra} · CPM {M.vnd(c.agg.cpm)} · CTR {M.num(c.agg.ctr, 2)}%")
            shown += 1
    n_camp = len([c for c in M.campaigns(rows) if c.agg.spend > 0])
    if n_camp > shown:
        out.append(f"(chỉ liệt kê {shown}/{n_camp} chiến dịch chi nhiều nhất)")
    return out


def _alert_lines(rows: list[AdRow], cfg: AdsConfig, th, day: date) -> list[str]:
    al = M.alerts([r for r in rows if r.ngay == day], cfg, th)
    if not al:
        return [f"Cảnh báo ngày {_d(day)}: không có chiến dịch ngoài ngưỡng hợp lý."]
    out = [f"Cảnh báo ngày {_d(day)} ({len(al)} chiến dịch ngoài ngưỡng, nặng nhất trước):"]
    out += [f"- {M.dated(a.date_code, a.post)} [{a.ad_type}]: {a.why} (chi {M.vnd(a.spend)})" for a in al[:15]]
    return out


def _month_lines(ctx: AdsContext, as_of: date) -> list[str]:
    cfg, rows = ctx.cfg, ctx.data.rows
    mp = M.month_progress(rows, as_of, cfg, ctx.revenue_for(as_of))
    out = [f"LŨY KẾ THÁNG {as_of:%m/%Y} (01–{as_of:%d/%m}, {mp.days_run}/{mp.days_in_month} ngày = "
           f"{M.pct(mp.time_pct)} thời gian):",
           f"- Chi phí ads lũy kế: {M.vnd(mp.spend)} · TB/ngày {M.vnd(mp.per_day)} · dự báo cả tháng "
           f"{M.vnd(mp.forecast)} (lũy kế ÷ số ngày đã chạy × số ngày trong tháng)"]
    if mp.kpi is None:
        out.append(f"- Chưa có KPI tháng {as_of:%m/%Y} trong config/ads_report.yaml (ngân sách, KPI doanh thu).")
    else:
        if mp.budget:
            out.append(f"- Ngân sách ads tháng {M.vnd(mp.budget)} ({mp.kpi.status or 'đã đặt'}): đã dùng "
                       f"{M.pct(mp.budget_pct)} ngân sách; kế hoạch {M.vnd(mp.plan_per_day)}/ngày; dự báo "
                       f"{'vượt' if mp.forecast > mp.budget else 'dưới'} ngân sách {M.pct(abs(mp.forecast / mp.budget - 1))}")
        if mp.kpi.ads_to_revenue is not None:
            out.append(f"- Mục tiêu Ads / Doanh thu ≤ {M.pct(mp.kpi.ads_to_revenue, 2)}")
    if mp.revenue is not None:
        out.append(f"- Doanh thu toàn chuỗi cùng kỳ (01–{as_of:%d/%m}): {M.vnd(mp.revenue)}"
                   + (f" = {M.pct(mp.revenue_kpi_pct)} KPI {M.vnd(mp.kpi.revenue_kpi)}" if mp.revenue_kpi_pct else "")
                   + f" · Ads / Doanh thu {M.pct(mp.ads_to_revenue, 2)} · 1đ ads ứng với {M.num(mp.revenue_per_ads)}đ doanh thu")
    elif ctx.revenue_note:
        out.append(f"- Ads / Doanh thu: {ctx.revenue_note}.")
    elif ctx.revenue_as_of:
        out.append(f"- Ads / Doanh thu: doanh thu chỉ lấy lũy kế đến {_d(ctx.revenue_as_of)} nên không ghép với kỳ này.")
    months = M.recent_months(as_of, HISTORY_MONTHS)
    by = M.spend_by_month_page(rows, months, as_of)
    out.append(f"Chi phí ads theo tháng × page ({HISTORY_MONTHS} tháng gần nhất; tháng {as_of:%m/%Y} là lũy kế):")
    for m in months:
        k = M.month_key(m)
        parts = [f"{cfg.pages[p].label if p in cfg.pages else p} {M.vnd(v)}" for p, v in by[k].items()]
        tot = sum(by[k].values())
        rev = ctx.revenue_for(as_of) if k == M.month_key(as_of) else ctx.revenue.get(k)
        ratio = f" · Ads/DT {M.pct(tot / rev, 2)}" if rev and tot else ""
        out.append(f"- {m:%m/%Y}: tổng {M.vnd(tot)}" + (f" ({', '.join(parts)})" if parts else "") + ratio)
    return out


def build_report_text(ctx: AdsContext, start: date, end: date, *, asked_period: str = "",
                      today: Optional[date] = None) -> str:
    """Báo cáo chữ cho LLM. start == end: báo cáo một ngày (so với hôm trước); không thì tổng hợp kỳ."""
    cfg, data, th = ctx.cfg, ctx.data, ctx.data.thresholds
    last = data.last_day
    head = [f"CHI PHÍ QUẢNG CÁO META (Facebook + Instagram) - đọc từ Google Sheet báo cáo Adsplus"
            + (f" lúc {data.read_at:%H:%M %d/%m/%Y}" if data.read_at else "") + f". Ngày có số liệu mới nhất: {_d(last)}.",
            FEE_NOTE,
            "Ngưỡng hợp lý: " + ("tab ngưỡng của Marketing trong sheet." if data.thresholds_source == "sheet"
                                 else "config/ads_report.yaml (không đọc được tab ngưỡng).")]
    if asked_period and end > last:
        head.append(f"Kỳ hỏi ({asked_period}) kéo dài sau ngày có số liệu mới nhất; chỉ tính đến {_d(last)}.")
    end = min(end, last)
    if today is not None and end >= today:
        head.append(f"Số liệu ngày {_d(today)} mới đến giờ đọc sheet (chưa đủ ngày): đừng so trực tiếp với ngày trọn vẹn.")
    if start > end:
        return "\n".join(head + [f"Không có số liệu ads trong kỳ hỏi (số liệu có đến {_d(last)})."])
    rows = [r for r in data.rows if start <= r.ngay <= end]
    body: list[str] = []
    if start == end:
        prev_day = end - timedelta(days=1)
        prev = [r for r in data.rows if r.ngay == prev_day]
        body.append(f"NGÀY {_d(end)} (so với {_d(prev_day)}):")
        body += _totals_lines(rows, cfg, th, prev if prev else None)
    else:
        body.append(f"KỲ {_d(start)}–{_d(end)} ({(end - start).days + 1} ngày):")
        body += _totals_lines(rows, cfg, th)
        if (end - start).days < 31:
            per_day = M.by_key(rows, lambda r: r.ngay.isoformat())
            body.append("Chi tiêu theo ngày: " + ", ".join(
                f"{date.fromisoformat(k):%d/%m} {M.vnd(a.spend)}" for k, a in sorted(per_day.items())))
    body.append("Theo page:")
    body += _page_lines(rows, cfg)
    body.append("Hiệu quả theo loại ads (chấm theo đúng mục tiêu):")
    body += _type_lines(rows, cfg, th)
    body.append("Theo nhóm nội dung & chiến dịch (chi tiêu giảm dần):")
    body += _group_lines(rows, cfg, th, MAX_CAMPAIGNS)
    body += _alert_lines(data.rows, cfg, th, end)
    body += _month_lines(ctx, end)
    if data.warnings:
        body.append("Lưu ý dữ liệu sheet: " + "; ".join(data.warnings[:6])
                    + (f" (+{len(data.warnings) - 6} lưu ý khác)" if len(data.warnings) > 6 else ""))
    text = "\n".join(head + body)
    return text if len(text) <= MAX_OUTPUT_CHARS else text[:MAX_OUTPUT_CHARS] + "\n...(cắt bớt)"


def build_campaign_text(ctx: AdsContext, campaign: str, start: date, end: date,
                        *, today: Optional[date] = None) -> str:
    """Số liệu của RIÊNG một chiến dịch (khớp theo tên bài) trong kỳ; không khớp thì gợi ý tên gần giống."""
    from app.agent.tools.ads_match import contains, words  # ads_match import ads_tools
    cfg, data, th = ctx.cfg, ctx.data, ctx.data.thresholds
    want = words(campaign)
    posts = {r.post: words(r.post) for r in data.rows}
    names = [p for p, w in posts.items() if w == want] or sorted(p for p, w in posts.items() if contains(w, want))
    if not names:
        near = sorted(p for p, w in posts.items() if set(w) & set(want))[:10]
        return (f"Không có chiến dịch quảng cáo nào tên '{campaign}' trong sheet báo cáo ads."
                + (" Tên gần giống: " + "; ".join(near) if near else ""))
    mine = [r for r in data.rows if r.post in names]
    end = min(end, data.last_day)
    head = [f"CHIẾN DỊCH QUẢNG CÁO {'; '.join(names)} (số liệu quảng cáo Meta từ sheet Adsplus, KHÔNG phải bán hàng).",
            FEE_NOTE]
    if today is not None and end >= today:
        head.append(f"Số liệu ngày {_d(today)} mới đến giờ đọc sheet (chưa đủ ngày).")
    rows = [r for r in mine if start <= r.ngay <= end]
    if not rows:
        return "\n".join(head + [
            f"Kỳ {_d(start)}–{_d(end)}: chiến dịch không có số liệu. Có số liệu từ "
            f"{_d(min(r.ngay for r in mine))} đến {_d(max(r.ngay for r in mine))}."])
    body = [f"NGÀY {_d(end)}:" if start == end else f"KỲ {_d(start)}–{_d(end)}:"]
    for c in M.campaigns(rows):
        page = cfg.pages.get(c.page)
        res = M.main_result(c.ad_type, c.agg, page.platform if page else "Facebook", cfg, th)
        body.append(f"* {M.dated(c.date_code, c.post)} [{c.ad_type or '?'}, {page.label if page else c.page}]")
        body.append(f"- Chi tiêu {M.vnd(c.agg.spend)} · hiển thị {M.num(c.agg.impressions)} · click "
                    f"{M.num(c.agg.clicks)}" + (" (ước tính)" if c.agg.clicks_estimated else ""))
        body.append(f"- Tương tác {M.num(c.agg.engagement)} · tin nhắn {M.num(c.agg.messages)}"
                    + (" · " + _judged(res.metric, res.cost, M.vnd(res.cost), res.threshold) if res else ""))
        body.append(f"- CPM {M.vnd(c.agg.cpm)} · CPC {M.vnd(c.agg.cpc)} · CTR {M.num(c.agg.ctr, 2)}%")
    if start != end:
        per_day = sorted(M.by_key(rows, lambda r: r.ngay.isoformat()).items())
        body.append("Theo ngày: " + "; ".join(
            f"{date.fromisoformat(k):%d/%m} chi {M.vnd(a.spend)}, tương tác {M.num(a.engagement)}, "
            f"tin nhắn {M.num(a.messages)}" for k, a in per_day[-31:]))
    text = "\n".join(head + body)
    return text if len(text) <= MAX_OUTPUT_CHARS else text[:MAX_OUTPUT_CHARS] + "\n...(cắt bớt)"


# ----------------------------------------------------------------------------- tool

@tool
async def ads_performance(config: RunnableConfig, period_text: str = "", campaign: str = "", brand: str = "") -> str:
    """Chi phí và hiệu quả QUẢNG CÁO META (Facebook + Instagram) của MỘT nhãn theo ngày × chiến dịch, từ báo cáo
    Adsplus trong Google Sheet: chi tiêu, CPM, CPC, CTR, tin nhắn & giá tin nhắn, tương tác & giá tương tác, chi phí
    / lượt truy cập trang IG, chấm Đạt/Tốt/Xấu theo ngưỡng hợp lý của Marketing, chiến dịch ngoài ngưỡng (cảnh báo),
    theo page / loại ads (TT, Mess, IG) / nhóm nội dung, lũy kế tháng so với ngân sách + dự báo cả tháng, Ads /
    Doanh thu, chi phí 6 tháng gần nhất theo page.

    - brand (BẮT BUỘC): coffee | ucav | mupi, lấy từ ads_brands trong bản tóm tắt; nhiều nhãn thì gọi mỗi nhãn một lần,
      không cộng các nhãn với nhau. Người dùng chưa nói nhãn thì hỏi lại, KHÔNG tự chọn. ucav và mupi có thêm CR1, CR2, đơn.
    - period_text: cụm thời gian người dùng nói ("hôm qua", "tuần này", "tháng 11", "từ 01/12/2026 đến 07/12/2026").
      Bỏ trống = NGÀY TRỌN VẸN CÓ SỐ LIỆU MỚI NHẤT (thường là hôm qua; báo cáo một ngày, so với hôm trước). Kỳ một ngày cũng so với hôm trước.
    - campaign: tên một chiến dịch / "danh mục" quảng cáo người dùng hỏi (vd "Đặt phòng private boardgame"); có thì
      chỉ trả số liệu của chiến dịch đó. Bỏ trống = toàn bộ tài khoản.
    Dùng đúng số tool trả về, không tự cộng lại. Chi tiêu chưa gồm phí Adsplus 15% + VAT 8%.
    """
    user_id, role = _caller(config)
    brand = (brand or "").strip().lower()
    if brand not in BRANDS:
        if not await _has_scope("ads", role, user_id):
            return "Người hỏi không có quyền xem khối ads (chi phí quảng cáo)."
        return f"CHƯA RÕ NHÃN, chưa lấy số liệu. Hãy hỏi lại người dùng: {ASK_BRAND}"
    try:
        ctx = await load_ads_context(user_id=user_id, role=role, brand=brand)
    except AdsAccessDenied as e:
        return str(e)
    except AdsConfigError as e:
        return f"Cấu hình báo cáo ads lỗi: {e}"
    except AdsDataError as e:
        return f"Không đọc được số liệu ads: {e}"
    except Exception as e:  # không để lỗi lạ làm sập lượt hỏi
        logger.exception("ads_performance lỗi: %s", e)
        return f"Không đọc được số liệu ads: lỗi {type(e).__name__}."
    today = today_local()
    last = default_day(ctx.data, today)
    if last is None:
        return "Sheet báo cáo ads chưa có dòng số liệu nào."
    text = (period_text or "").strip()
    if not text:
        start = end = last
    else:
        try:
            p = resolve_period(text)
        except PeriodError as e:
            return f"Không hiểu khoảng thời gian '{text}': {e}. Hãy viết dạng 'từ DD/MM/YYYY đến DD/MM/YYYY'."
        start, end = p.start, p.end
    logger.info("ads_performance %s %s–%s (user_id=%s, role=%s)", brand, start, end, user_id, role)
    if brand != "coffee":
        out = build_house_text(ctx.cfg, ctx.data, start, end, fee_note=FEE_NOTE, campaign=(campaign or "").strip(),
                               today=today)
        return out if len(out) <= MAX_OUTPUT_CHARS else out[:MAX_OUTPUT_CHARS] + "\n...(cắt bớt)"
    if (campaign or "").strip():
        return build_campaign_text(ctx, campaign.strip(), start, end, today=today)
    return build_report_text(ctx, start, end, asked_period=text, today=today)
