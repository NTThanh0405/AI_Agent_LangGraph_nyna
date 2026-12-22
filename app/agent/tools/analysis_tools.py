# app/agent/tools/analysis_tools.py
# Ba tool phân tích dựa trên các file SQL cố định trong app/agent/queries/ (cùng định nghĩa số liệu với
# báo cáo sáng, không để LLM tự viết SQL):
#   compare_periods : so KPI của hai kỳ bất kỳ
#   analyze_trend   : xu hướng doanh thu theo ngày trong một kỳ
#   explain_change  : chẩn đoán vì sao một kỳ tăng/giảm (phép tính trong diagnosis.py, SQL queries/diag_*.sql)
# Tool chỉ đưa DỮ KIỆN. Nguyên nhân chỉ là giả thuyết nếu dữ liệu chưa chứng minh (quy tắc trong business_context.md).

import asyncio
import logging
from datetime import date, timedelta
from typing import Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.agent import knowledge
from app.agent.periods import Period, PeriodError, comparison_periods, resolve_period, today_local
from app.agent.permissions import PermissionDenied
from app.agent.tools._queries import (
    KPI_METRICS,
    METRIC_LABELS,
    PARAM_NAMES,
    Kpis,
    QueryFailed,
    collect_kpis,
    fmt_delta,
    fmt_metric,
    partial_note,
    pct_change,
    run_query_file,
    run_template_file,
    vn_num,
)
from app.agent.tools.diagnosis import PeriodData, build_diagnosis
from app.agent.tools.sql_tools import _caller

logger = logging.getLogger(__name__)

TREND_BAND_PCT = 5.0   # nửa sau so với nửa đầu lệch quá ±5% mới gọi là tăng/giảm, còn lại là đi ngang
MIN_TREND_DAYS = 4
_CUMULATIVE = ("revenue", "orders")  # chỉ số tổng, cần chia theo ngày khi hai kỳ dài khác nhau


# ============================================================================= so sánh hai kỳ

def build_comparison(a: Kpis, b: Kpis) -> str:
    pa, pb = a.period, b.period
    lines = [f"Kỳ A: {pa.label}", f"Kỳ B: {pb.label}"]
    for p, name in ((pa, "A"), (pb, "B")):
        if (n := partial_note(p)):
            lines.append(f"Kỳ {name}: {n}")
    if pa.days != pb.days:
        lines.append(f"Lưu ý: hai kỳ dài khác nhau ({pa.days} ngày so với {pb.days} ngày), nên tổng không so sánh "
                     "công bằng; xem dòng 'trung bình mỗi ngày' bên dưới.")
    for metric in KPI_METRICS:
        va, vb = a.get(metric), b.get(metric)
        lines.append(f"• {METRIC_LABELS[metric]}: A = {fmt_metric(metric, va)} | B = {fmt_metric(metric, vb)} | "
                     f"A so với B: {fmt_delta(pct_change(va, vb))}")
    if pa.days != pb.days:
        for metric in _CUMULATIVE:
            va, vb = a.get(metric), b.get(metric)
            if va is not None and vb is not None:
                da, db = va / pa.days, vb / pb.days
                lines.append(f"• {METRIC_LABELS[metric]} trung bình mỗi ngày: A = {fmt_metric(metric, da)} | "
                             f"B = {fmt_metric(metric, db)} | A so với B: {fmt_delta(pct_change(da, db))}")
    errors = list(dict.fromkeys(a.errors + b.errors))
    if errors:
        lines.append("Lỗi một phần: " + "; ".join(errors) + ". Các chỉ số tương ứng bị thiếu.")
    return "\n".join(lines)


@tool
async def compare_periods(period_a: str, period_b: str, config: RunnableConfig) -> str:
    """So sánh các chỉ số chính (doanh thu, số đơn, giá trị đơn TB, số khách, khách mới, khách quay lại)
    giữa HAI kỳ bất kỳ: kết quả là kỳ A so với kỳ B.

    Dùng khi người dùng tự chọn hai kỳ ("tháng 10 so với tháng 9", "tuần này so với cùng kỳ..."). Nếu chỉ hỏi
    "so với kỳ trước" thì dùng business_snapshot hoặc explain_change. Truyền cụm thời gian nguyên văn, không tự tính ngày.
    """
    user_id, role = _caller(config)
    try:
        pa, pb = resolve_period(period_a), resolve_period(period_b)
    except PeriodError as e:
        return f"Không xác định được khoảng thời gian: {e}"
    try:
        a = await collect_kpis(pa, role=role, user_id=user_id)
        b = await collect_kpis(pb, role=role, user_id=user_id)
    except PermissionDenied as e:
        return f"Không có quyền xem số liệu này: {e}"
    if not any(v is not None for v in (*a.values.values(), *b.values.values())):
        return "Không lấy được số liệu cho hai kỳ này: " + ("; ".join(a.errors + b.errors) or "không có dữ liệu") + "."
    return build_comparison(a, b)


# ============================================================================= xu hướng theo ngày

def summarize_trend(period: Period, rows: list[dict], today: Optional[date] = None) -> str:
    """Tóm tắt xu hướng doanh thu theo ngày. Hàm thuần để test được.

    Ngày không có dòng nào trong dữ liệu tính là doanh thu 0 (và được nêu rõ). Kỳ chưa kết thúc thì bỏ
    ngày hôm nay (chưa đủ ngày) để không làm lệch xu hướng.
    """
    today = today or today_local()
    last = period.end
    notes = []
    if period.partial and last >= today:
        last = today - timedelta(days=1)
        notes.append(f"Đã bỏ ngày hôm nay ({today.strftime('%d/%m/%Y')}) vì chưa đủ ngày.")
    if last < period.start:
        return f"Kỳ {period.label} chưa có ngày nào đủ số liệu để phân tích xu hướng."

    by_day = {r["day"]: (float(r.get("revenue") or 0), float(r.get("orders") or 0))
              for r in rows if r.get("day") is not None}
    days = [period.start + timedelta(days=i) for i in range((last - period.start).days + 1)]
    revenue = [by_day.get(d, (0.0, 0.0))[0] for d in days]
    orders = [by_day.get(d, (0.0, 0.0))[1] for d in days]
    missing = [d for d in days if d not in by_day]
    n = len(days)

    lines = [f"Xu hướng doanh thu theo ngày: {period.label} ({n} ngày phân tích)"]
    lines += notes
    total = sum(revenue)
    lines.append(f"• Tổng doanh thu: {vn_num(total)} ₫ | trung bình mỗi ngày: {vn_num(total / n)} ₫ | "
                 f"tổng số đơn: {vn_num(sum(orders))}")
    hi = max(range(n), key=lambda i: revenue[i])
    lo = min(range(n), key=lambda i: revenue[i])
    lines.append(f"• Ngày cao nhất: {days[hi].strftime('%d/%m/%Y')} ({vn_num(revenue[hi])} ₫)")
    lines.append(f"• Ngày thấp nhất: {days[lo].strftime('%d/%m/%Y')} ({vn_num(revenue[lo])} ₫)")
    if missing:
        shown = ", ".join(d.strftime("%d/%m") for d in missing[:5]) + ("..." if len(missing) > 5 else "")
        lines.append(f"• {len(missing)} ngày không có doanh thu trong dữ liệu ({shown}), đã tính là 0. "
                     "Có thể là ngày nghỉ hoặc dữ liệu chưa về, cần kiểm tra trước khi kết luận.")

    if n < MIN_TREND_DAYS:
        lines.append(f"• Chỉ có {n} ngày (< {MIN_TREND_DAYS}) nên chưa đủ để nói về xu hướng.")
    else:
        half = n // 2
        first, second = sum(revenue[:half]) / half, sum(revenue[n - half:]) / half
        pct = pct_change(second, first)
        if pct is None:
            label = "chưa đánh giá được (nửa đầu bằng 0)"
        elif pct > TREND_BAND_PCT:
            label = "xu hướng TĂNG"
        elif pct < -TREND_BAND_PCT:
            label = "xu hướng GIẢM"
        else:
            label = "đi ngang"
        lines.append(f"• Nửa sau so với nửa đầu kỳ (trung bình mỗi ngày): {fmt_delta(pct)} → {label}.")
    return "\n".join(lines)


@tool
async def analyze_trend(period_text: str, config: RunnableConfig) -> str:
    """Xu hướng doanh thu THEO NGÀY trong một kỳ: tổng, trung bình mỗi ngày, ngày cao/thấp nhất, và nửa sau kỳ
    tăng hay giảm so với nửa đầu. Dùng cho câu hỏi "xu hướng", "đang tăng hay giảm", "diễn biến theo ngày".

    Cần kỳ dài từ 4 ngày trở lên (ví dụ "7 ngày qua", "tháng này", "tháng 10/2026").
    """
    user_id, role = _caller(config)
    try:
        p = resolve_period(period_text)
    except PeriodError as e:
        return f"Không xác định được khoảng thời gian: {e}"
    try:
        rows = await run_query_file("revenue_by_day.sql", p, role=role, user_id=user_id)
    except PermissionDenied as e:
        return f"Không có quyền xem số liệu này: {e}"
    except QueryFailed as e:
        return f"Không lấy được số liệu theo ngày: {e}."
    if not rows:
        return f"Không có doanh thu nào trong {p.label}."
    return summarize_trend(p, rows)


# ============================================================================= giải thích biến động
# Phép tính nằm trong diagnosis.py (hàm thuần). Ở đây chỉ chọn kỳ so sánh, chạy các file queries/diag_*.sql
# cho hai kỳ (song song, tối đa DIAG_CONCURRENCY kết nối) và ghép số liệu quảng cáo nếu người hỏi có khối ads.

DIAG_CONCURRENCY = 3    # pool dữ liệu mặc định 5 kết nối (DB_POOL_MAX): chừa chỗ cho người khác
DIAG_FILES = {            # thuộc tính PeriodData -> (file, số dòng tối đa)
    "store_channel": ("diag_store_channel.sql", 3000),
    "store_day": ("diag_store_day.sql", 5000),
    "daypart": ("diag_daypart.sql", 20),
    "item_type": ("diag_item_type.sql", 200),
    "products": ("diag_products.sql", 300),
    "basket": ("diag_basket.sql", 1),
    "segments": ("diag_customer_segment.sql", 10),
}


def choose_comparison(p: Period) -> tuple[str, Period, list[tuple[str, Period]]]:
    """(tên, kỳ so sánh chính, các kỳ phụ chỉ so KPI). Một ngày: so với CÙNG THỨ tuần trước (quán cà phê bán
    theo thứ), ngày hôm trước làm kỳ phụ. Kỳ khác: kỳ liền trước. Luôn thêm cùng kỳ năm trước làm kỳ phụ."""
    comps = comparison_periods(p)
    if p.kind == "day" and len(comps) > 1:
        (name, prev), extras = comps[1], [comps[0]]
    else:
        (name, prev), extras = comps[0], []
    yoy = _same_period_last_year(p)
    if yoy is not None:
        extras.append(("cùng kỳ năm trước", yoy))
    return name, prev, extras


def _same_period_last_year(p: Period) -> Optional[Period]:
    def back(d: date) -> date:
        try:
            return d.replace(year=d.year - 1)
        except ValueError:          # 29/02
            return d.replace(year=d.year - 1, day=28)
    start, end = back(p.start), back(p.end)
    return Period(start, end, "range", f"từ {start:%d/%m/%Y} đến {end:%d/%m/%Y}")


async def _period_data(p: Period, sem, *, role, user_id) -> PeriodData:
    async def one(attr: str, file: str, max_rows: int):
        async with sem:
            try:
                params = {"start": p.start, "end": p.end, "end_exclusive": p.end_exclusive}
                rows, truncated = await run_template_file(file, params, PARAM_NAMES, role=role, user_id=user_id,
                                                          max_rows=max_rows)
                return attr, rows, truncated, None
            except PermissionDenied as e:
                return attr, None, False, f"không có quyền cho {file} ({e})"
            except QueryFailed as e:
                return attr, None, False, str(e)

    async with sem:
        kpis = await collect_kpis(p, role=role, user_id=user_id)   # PermissionDenied ném ra ngoài
    data = PeriodData(p, kpis)
    for attr, rows, truncated, err in await asyncio.gather(*(one(a, f, n) for a, (f, n) in DIAG_FILES.items())):
        if err:
            data.errors.append(err)
            continue
        if attr == "basket":
            data.basket = rows[0] if rows else None
        else:
            setattr(data, attr, rows)
        if attr == "store_day":
            data.store_day_truncated = truncated
    return data


def extra_comparison_line(name: str, other: Kpis, cur: Kpis) -> Optional[str]:
    r, ro = cur.get("revenue"), other.get("revenue")
    if not ro:                      # không có dữ liệu kỳ đó (vd DWH chưa có năm trước) -> bỏ
        return None
    o, oo = cur.get("orders"), other.get("orders")
    line = f"So với {name} ({other.period.label}): doanh thu {fmt_metric('revenue', ro)} ({fmt_delta(pct_change(r, ro))})"
    if oo:
        line += f", số đơn {fmt_metric('orders', oo)} ({fmt_delta(pct_change(o, oo))})"
    return line


def ads_change_lines(rows: list, cur_p: Period, prev_p: Period, last_day: Optional[date]) -> list[str]:
    """Chi tiêu + tin nhắn quảng cáo Meta hai kỳ (hàm thuần; rows = AdRow)."""
    def total(p: Period):
        sel = [r for r in rows if p.start <= r.ngay <= p.end]
        return sum(r.spend for r in sel), sum(r.messages for r in sel), len(sel)
    (cs, cm, cn), (ps, pm, pn) = total(cur_p), total(prev_p)
    if not cn and not pn:
        return []
    line = (f"Quảng cáo Meta (Adsplus, chưa gồm phí 15% + VAT 8%): chi tiêu {vn_num(ps)} ₫ → {vn_num(cs)} ₫ "
            f"({fmt_delta(pct_change(cs, ps))}), tin nhắn {vn_num(pm)} → {vn_num(cm)}")
    out = [line]
    if last_day and last_day < cur_p.end:
        out.append(f"  - Số liệu ads mới có tới {last_day:%d/%m/%Y}, kỳ này chưa đủ ngày ads.")
    out.append("  - Chỉ là diễn biến cùng lúc, chưa chứng minh quảng cáo gây ra thay đổi doanh thu.")
    return out


async def _ads_lines(cur_p: Period, prev_p: Period, *, role, user_id) -> list[str]:
    from app.agent.tools.ads_config import AdsConfigError
    from app.agent.tools.ads_data import AdsDataError
    from app.agent.tools.ads_tools import AdsAccessDenied, load_ads_context
    try:
        ctx = await load_ads_context(user_id=user_id, role=role, with_revenue=False)
    except (AdsAccessDenied, AdsConfigError):      # không có khối ads / chưa cấu hình -> không nhắc tới
        return []
    except AdsDataError as e:
        return [f"Quảng cáo Meta: chưa đọc được số liệu ({e})."]
    except Exception as e:  # mạng, sheet... không được làm hỏng phần chẩn đoán doanh thu
        logger.warning("explain_change: lỗi đọc ads: %s", e)
        return []
    return ads_change_lines(ctx.data.rows, cur_p, prev_p, ctx.data.last_day)


@tool
async def explain_change(period_text: str, config: RunnableConfig) -> str:
    """Chẩn đoán vì sao doanh thu của một kỳ tăng hoặc giảm (như một data analyst), bằng SQL viết sẵn.

    So với kỳ liền trước (một ngày thì so với cùng thứ tuần trước) và cùng kỳ năm trước. Trả về: chỉ số chính;
    doanh thu đổi do số đơn hay giá trị đơn (số món mỗi đơn, giá mỗi món, khuyến mãi); phần chênh lệch chỉ do lịch
    (số ngày cuối tuần khác nhau); ngày bất thường; cửa hàng mất doanh thu trong ngày / mới mở / ngừng; đóng góp
    theo cửa hàng, kênh (có đào sâu cửa hàng → kênh, kênh → cửa hàng), khung giờ, nhóm khách, nhóm món, món;
    chi tiêu quảng cáo nếu có quyền; ngày lễ/khuyến mãi. Dùng cho "vì sao tăng/giảm", "do đâu", "phân tích".
    period_text giữ nguyên cụm người dùng nói; không tự tính ngày.
    """
    user_id, role = _caller(config)
    try:
        p = resolve_period(period_text)
        prev_name, prev_p, extras = choose_comparison(p)
    except PeriodError as e:
        return f"Không xác định được khoảng thời gian: {e}"

    sem = asyncio.Semaphore(DIAG_CONCURRENCY)
    try:
        cur, prev = await asyncio.gather(_period_data(p, sem, role=role, user_id=user_id),
                                         _period_data(prev_p, sem, role=role, user_id=user_id))
        extra_kpis = [(name, await collect_kpis(ep, role=role, user_id=user_id)) for name, ep in extras]
    except PermissionDenied as e:
        return f"Không có quyền xem số liệu này: {e}"

    if not any(v is not None for v in cur.kpis.values.values()):
        return f"Không lấy được số liệu cho {p.label}: " + (
            "; ".join(cur.kpis.errors + cur.errors) or "không có dữ liệu") + "."

    ads = await _ads_lines(p, prev_p, role=role, user_id=user_id)
    last_full = today_local() - timedelta(days=1) if p.partial else None
    text = build_diagnosis(cur, prev, prev_name, events=knowledge.events_text(p.start, p.end),
                           ads_lines=ads, last_full_day=last_full)
    extra = [x for name, k in extra_kpis if (x := extra_comparison_line(name, k, cur.kpis))]
    if extra:
        head, _, rest = text.partition("\nChỉ số chính:")
        text = head + "\n" + "\n".join(extra) + "\nChỉ số chính:" + rest
    return text
