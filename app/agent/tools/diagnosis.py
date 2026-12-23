# app/agent/tools/diagnosis.py
# Chẩn đoán vì sao doanh thu một kỳ tăng/giảm so với kỳ so sánh: TOÀN BỘ phép tính ở đây, bằng code, không LLM.
# Tool explain_change (analysis_tools.py) chạy các file queries/diag_*.sql cho hai kỳ rồi gọi build_diagnosis().
#
# Các phép phân tích (đều là hàm thuần, test không cần DB):
#   - đóng góp theo chiều (cửa hàng, kênh, khung giờ, nhóm khách, nhóm món, món) + mức tập trung
#   - đào sâu 2 cấp: cửa hàng đóng góp lớn nhất -> theo kênh; kênh đóng góp lớn nhất -> theo cửa hàng
#   - yếu tố lịch: kỳ này có số ngày từng thứ khác kỳ trước -> bao nhiêu chênh lệch chỉ do lịch
#   - ngày thường / cuối tuần, ngày bất thường của cả chuỗi
#   - cửa hàng mất doanh thu trong ngày, mới có doanh thu / ngừng có doanh thu giữa kỳ
#   - giỏ hàng: số món mỗi đơn, giá TB mỗi món, tỉ lệ đơn có khuyến mãi, tiền giảm
# Đầu ra là DỮ KIỆN có số; kết luận nguyên nhân do bước soạn câu trả lời viết, phần chưa có bằng chứng là giả thuyết.

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from app.agent.periods import Period, weekday_name
from app.agent.tools._queries import (
    KPI_METRICS,
    METRIC_LABELS,
    Kpis,
    fmt_delta,
    fmt_metric,
    partial_note,
    pct_change,
    vn_num,
)

UNKNOWN = "Không xác định"
TOP_N = 4                    # số mục mỗi chiều
DRILL_N = 3                  # số mục khi đào sâu
ANOMALY_LOW, ANOMALY_HIGH = 0.7, 1.4      # ngày < 70% hoặc > 140% mức thường -> bất thường
OUTAGE_RATIO = 0.3           # ngày cửa hàng < 30% mức trung vị của chính nó -> mất doanh thu
ACTIVE_SHARE = 0.6           # cửa hàng có bán ≥ 60% số ngày trong khoảng nó hoạt động mới xét mất doanh thu
MAX_OUTAGES = 5
MAX_ANOMALIES = 3
SUM_TOLERANCE = 0.005        # tổng theo chiều lệch tổng doanh thu quá 0,5% -> cảnh báo


@dataclass
class PeriodData:
    """Số liệu thô của một kỳ (các dòng từ queries/diag_*.sql). None = truy vấn lỗi / không chạy."""
    period: Period
    kpis: Kpis
    store_channel: Optional[list[dict]] = None
    store_day: Optional[list[dict]] = None
    store_day_truncated: bool = False
    daypart: Optional[list[dict]] = None
    item_type: Optional[list[dict]] = None
    products: Optional[list[dict]] = None
    basket: Optional[dict] = None
    segments: Optional[list[dict]] = None
    errors: list[str] = field(default_factory=list)


# ============================================================================= tiện ích

def money(n: float) -> str:
    return f"{vn_num(n)} ₫"


def signed(n: float) -> str:
    return f"{'+' if n >= 0 else '-'}{vn_num(abs(n))} ₫"


def _f(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def sum_by(rows: Optional[list[dict]], key: str, value: str = "revenue",
           where: Optional[tuple[str, str]] = None) -> Optional[dict[str, float]]:
    """Cộng `value` theo `key` (tuỳ chọn lọc where=(cột, giá trị)). rows None -> None."""
    if rows is None:
        return None
    out: dict[str, float] = defaultdict(float)
    for r in rows:
        if where and str(r.get(where[0]) or UNKNOWN) != where[1]:
            continue
        out[str(r.get(key) or UNKNOWN)] += _f(r.get(value))
    return dict(out)


def contributions(cur: dict[str, float], prev: dict[str, float]) -> list[dict]:
    """Gộp hai kỳ theo tên, sắp theo |chênh lệch| giảm dần. cur/prev = None khi không xuất hiện ở kỳ đó."""
    out = []
    for name in cur.keys() | prev.keys():
        c, p = cur.get(name), prev.get(name)
        out.append({"name": name, "cur": c, "prev": p, "delta": (c or 0.0) - (p or 0.0)})
    out.sort(key=lambda x: (-abs(x["delta"]), x["name"]))
    return out


def concentration(items: list[dict], total_delta: Optional[float], n: int = 2) -> Optional[float]:
    """% tổng chênh lệch nằm ở n mục cùng chiều lớn nhất (vd "2 cửa hàng chiếm 85% mức giảm").
    Có thể > 100% khi các mục khác đi ngược chiều. None nếu tổng ≈ 0."""
    if not total_delta:
        return None
    same = [i for i in items if i["delta"] * total_delta > 0][:n]
    if not same:
        return None
    return sum(i["delta"] for i in same) / total_delta * 100


def _share(delta: float, total_delta: Optional[float], label: str = "tổng chênh lệch") -> str:
    if not total_delta:
        return ""
    pct = delta / total_delta * 100
    if round(pct) == 0:
        return ""
    return f" (≈ {vn_num(pct, 0)}% {label})"


def contrib_lines(items: list[dict], total_delta: Optional[float], top: int,
                  absent: str = "không có", indent: str = "  - ", show_share: bool = True,
                  share_label: str = "tổng chênh lệch") -> list[str]:
    lines = []
    for it in items[:top]:
        c = money(it["cur"]) if it["cur"] is not None else absent
        p = money(it["prev"]) if it["prev"] is not None else absent
        pct = pct_change(it["cur"], it["prev"]) if it["cur"] is not None and it["prev"] is not None else None
        pct_txt = f", {fmt_delta(pct)}" if pct is not None else ""
        share = _share(it["delta"], total_delta, share_label) if show_share else ""
        lines.append(f"{indent}{it['name']}: {p} → {c} | {signed(it['delta'])}{pct_txt}{share}")
    return lines


def period_days(p: Period, last_full: Optional[date] = None) -> list[date]:
    """Các ngày của kỳ; last_full = ngày cuối được tính (bỏ hôm nay khi kỳ chưa đủ ngày)."""
    end = min(p.end, last_full) if last_full else p.end
    return [p.start + timedelta(days=i) for i in range((end - p.start).days + 1)]


def daily_totals(store_day: list[dict], days: list[date]) -> dict[date, float]:
    """Doanh thu cả chuỗi từng ngày (ngày không có dòng = 0)."""
    tot = {d: 0.0 for d in days}
    for r in store_day:
        d = r.get("day")
        if d in tot:
            tot[d] += _f(r.get("revenue"))
    return tot


def _is_weekend(d: date) -> bool:
    return d.weekday() >= 5


# ============================================================================= yếu tố lịch

def weekday_avgs(daily: dict[date, float]) -> dict[int, float]:
    groups: dict[int, list[float]] = defaultdict(list)
    for d, v in daily.items():
        groups[d.weekday()].append(v)
    return {wd: sum(vs) / len(vs) for wd, vs in groups.items()}


def calendar_effect(cur_daily: dict[date, float], prev_daily: dict[date, float]) -> Optional[dict]:
    """Bao nhiêu chênh lệch chỉ do kỳ này có số ngày từng thứ (và số ngày) khác kỳ trước.

    expected = Σ (doanh thu TB của đúng thứ đó ở kỳ trước) cho từng ngày của kỳ này. Thứ nào kỳ trước không có
    thì dùng TB mỗi ngày của kỳ trước. calendar = expected − tổng kỳ trước; còn lại = tổng kỳ này − expected.
    None khi hai kỳ có đúng cùng số ngày mỗi thứ (lịch không giải thích được gì) hoặc thiếu dữ liệu.
    """
    if not cur_daily or not prev_daily:
        return None
    cur_mix = Counter(d.weekday() for d in cur_daily)
    prev_mix = Counter(d.weekday() for d in prev_daily)
    if cur_mix == prev_mix:
        return None
    avgs = weekday_avgs(prev_daily)
    overall = sum(prev_daily.values()) / len(prev_daily)
    expected = sum(avgs.get(d.weekday(), overall) for d in cur_daily)
    prev_total, cur_total = sum(prev_daily.values()), sum(cur_daily.values())
    return {
        "expected": expected,
        "calendar": expected - prev_total,
        "underlying": cur_total - expected,
        "cur_weekend": sum(1 for d in cur_daily if _is_weekend(d)),
        "prev_weekend": sum(1 for d in prev_daily if _is_weekend(d)),
        "cur_days": len(cur_daily),
        "prev_days": len(prev_daily),
    }


def weekday_weekend(cur_daily: dict[date, float], prev_daily: dict[date, float]) -> Optional[dict]:
    """Doanh thu TB mỗi ngày thường (T2–T6) và mỗi ngày cuối tuần (T7, CN), kỳ này so với kỳ trước."""
    def split(daily):
        wk = [v for d, v in daily.items() if not _is_weekend(d)]
        we = [v for d, v in daily.items() if _is_weekend(d)]
        return (sum(wk) / len(wk) if wk else None), (sum(we) / len(we) if we else None)
    if len(cur_daily) < 7 or len(prev_daily) < 7:
        return None
    (cwk, cwe), (pwk, pwe) = split(cur_daily), split(prev_daily)
    return {"cur_weekday": cwk, "prev_weekday": pwk, "cur_weekend": cwe, "prev_weekend": pwe}


def anomalous_days(cur_daily: dict[date, float], prev_daily: dict[date, float]) -> list[dict]:
    """Ngày của kỳ này lệch mạnh so với mức thường: TB cùng thứ ở kỳ trước (không có thì trung vị kỳ này)."""
    if len(cur_daily) < 2:
        return []
    avgs = weekday_avgs(prev_daily) if prev_daily else {}
    median = statistics.median(cur_daily.values())
    out = []
    for d, v in cur_daily.items():
        base = avgs.get(d.weekday()) or median
        if not base:
            continue
        ratio = v / base
        if ratio < ANOMALY_LOW or ratio > ANOMALY_HIGH:
            out.append({"day": d, "revenue": v, "base": base, "ratio": ratio,
                        "base_kind": "TB cùng thứ kỳ trước" if d.weekday() in avgs else "trung vị kỳ này"})
    out.sort(key=lambda x: -abs(x["revenue"] - x["base"]))
    return out[:MAX_ANOMALIES]


# ============================================================================= cửa hàng theo ngày

def store_series(store_day: list[dict], days: list[date]) -> dict[str, dict[date, float]]:
    day_set = set(days)
    out: dict[str, dict[date, float]] = defaultdict(dict)
    for r in store_day:
        name, d = str(r.get("store") or UNKNOWN), r.get("day")
        if name == UNKNOWN or d not in day_set:
            continue
        out[name][d] = out[name].get(d, 0.0) + _f(r.get("revenue"))
    return dict(out)


def store_events(store_day: list[dict], days: list[date]) -> dict[str, list[dict]]:
    """Trong kỳ: ngày cửa hàng mất doanh thu, cửa hàng bắt đầu có / ngừng có doanh thu giữa kỳ.

    - started : ngày đầu có bill muộn hơn ngày đầu kỳ ≥ 2 ngày (mới mở, hoặc dữ liệu mới về)
    - stopped : ngày cuối có bill sớm hơn ngày cuối kỳ ≥ 2 ngày (đóng cửa / dữ liệu chưa về)
    - outages : trong khoảng cửa hàng có hoạt động, ngày không có bill hoặc < 30% trung vị của chính nó.
                Chỉ xét cửa hàng bán ≥ 60% số ngày trong khoảng đó (cửa hàng bán lác đác thì bỏ).
    """
    started, stopped, outages = [], [], []
    if not days:
        return {"started": [], "stopped": [], "outages": []}
    first_day, last_day = days[0], days[-1]
    for name, series in store_series(store_day, days).items():
        sold = sorted(d for d, v in series.items() if v > 0)
        if not sold:
            continue
        a, b = sold[0], sold[-1]
        if (a - first_day).days >= 2:
            started.append({"store": name, "day": a})
        if (last_day - b).days >= 2:
            stopped.append({"store": name, "day": b})
        active = [d for d in days if a <= d <= b]
        if len(active) < 3 or len(sold) / len(active) < ACTIVE_SHARE:
            continue
        med = statistics.median(series[d] for d in sold)
        for d in active:
            v = series.get(d, 0.0)
            if v < med * OUTAGE_RATIO:
                outages.append({"store": name, "day": d, "revenue": v, "median": med, "lost": med - v})
    outages.sort(key=lambda x: -x["lost"])
    started.sort(key=lambda x: x["day"])
    stopped.sort(key=lambda x: x["day"])
    return {"started": started, "stopped": stopped, "outages": outages}


# ============================================================================= giỏ hàng

def basket_metrics(b: Optional[dict]) -> Optional[dict]:
    if not b or not _f(b.get("orders")):
        return None
    orders, items = _f(b.get("orders")), _f(b.get("items"))
    revenue = _f(b.get("revenue"))
    return {
        "items_per_order": items / orders,
        "price_per_item": _f(b.get("item_amount")) / items if items else None,
        "promo_share": _f(b.get("promo_orders")) / orders * 100,
        "discount": _f(b.get("discount")),
        "discount_per_revenue": _f(b.get("discount")) / revenue * 100 if revenue else None,
    }


def _pp(cur: Optional[float], prev: Optional[float]) -> str:
    """Chênh lệch điểm phần trăm."""
    if cur is None or prev is None:
        return "không so được"
    d = cur - prev
    if round(d, 1) == 0:
        return "≈ 0 điểm %"
    return f"{'+' if d > 0 else '-'}{vn_num(abs(d), 1)} điểm %"


def basket_lines(cur: Optional[dict], prev: Optional[dict]) -> list[str]:
    c, p = basket_metrics(cur), basket_metrics(prev)
    if not c or not p:
        return []
    lines = ["Giỏ hàng (giá trị đơn TB = số món mỗi đơn × giá TB mỗi món, tính trên thành tiền cấp món):",
             f"  - Số món mỗi đơn: {vn_num(p['items_per_order'], 2)} → {vn_num(c['items_per_order'], 2)} "
             f"({fmt_delta(pct_change(c['items_per_order'], p['items_per_order']))})"]
    if c["price_per_item"] is not None and p["price_per_item"] is not None:
        lines.append(f"  - Giá TB mỗi món: {money(p['price_per_item'])} → {money(c['price_per_item'])} "
                     f"({fmt_delta(pct_change(c['price_per_item'], p['price_per_item']))})")
    lines.append(f"  - Đơn có khuyến mãi: {vn_num(p['promo_share'], 1)}% → {vn_num(c['promo_share'], 1)}% số đơn "
                 f"({_pp(c['promo_share'], p['promo_share'])})")
    if c["discount_per_revenue"] is not None and p["discount_per_revenue"] is not None:
        lines.append(f"  - Tiền giảm (cột amount_discount_price, chưa chắc là tổng tiền giảm): {money(p['discount'])} → "
                     f"{money(c['discount'])}, bằng {vn_num(p['discount_per_revenue'], 1)}% → "
                     f"{vn_num(c['discount_per_revenue'], 1)}% doanh thu")
    return lines


# ============================================================================= ghép văn bản

def _decompose(cur: Kpis, prev: Kpis) -> Optional[str]:
    """Doanh thu = số đơn × giá trị đơn TB; Δ = Δđơn × AOV kỳ trước + đơn kỳ này × ΔAOV (chính xác)."""
    r1, r0, o1, o0 = cur.get("revenue"), prev.get("revenue"), cur.get("orders"), prev.get("orders")
    if None in (r1, r0, o1, o0) or not o0 or not o1:
        return None
    a1, a0 = r1 / o1, r0 / o0
    return (f"Doanh thu {signed(r1 - r0)} = do số đơn {signed((o1 - o0) * a0)} ({vn_num(o0)} → {vn_num(o1)} đơn) "
            f"+ do giá trị đơn TB {signed(o1 * (a1 - a0))} ({money(a0)} → {money(a1)})")


def _dimension(title: str, cur_map, prev_map, total_delta, top=TOP_N, note="",
               show_share=True, conc_label: Optional[str] = None) -> tuple[list[str], list[dict]]:
    if cur_map is None or prev_map is None:
        return [], []
    items = contributions(cur_map, prev_map)
    if not items:
        return [], []
    head = f"{title}{(' — ' + note) if note else ''}:"
    lines = [head] + contrib_lines(items, total_delta if show_share else None, top)
    if conc_label and total_delta and len(items) > 2:
        c = concentration(items, total_delta)
        if c is not None:
            lines.append(f"  → 2 {conc_label} đầu (cùng chiều) chiếm ≈ {vn_num(c, 0)}% tổng chênh lệch")
    return lines, items


def _sum_check(name: str, m: Optional[dict[str, float]], kpis: Kpis) -> Optional[str]:
    total = kpis.get("revenue")
    if m is None or not total:
        return None
    s = sum(m.values())
    if abs(s - total) / abs(total) > SUM_TOLERANCE:
        return f"{name}: tổng các dòng {money(s)} lệch tổng doanh thu {money(total)}"
    return None


def build_diagnosis(cur: PeriodData, prev: PeriodData, prev_name: str, *, events: Optional[str] = None,
                    ads_lines: Optional[list[str]] = None, last_full_day: Optional[date] = None) -> str:
    """Văn bản chẩn đoán cho bước soạn câu trả lời. last_full_day: ngày đủ số liệu cuối cùng (bỏ hôm nay)."""
    p = cur.period
    L = [f"Chẩn đoán biến động: {p.label} so với {prev_name} ({prev.period.label})"]
    if (n := partial_note(p)):
        L.append(n + " Chưa nên kết luận tăng/giảm khi kỳ chưa đủ ngày.")

    L.append("Chỉ số chính:")
    for metric in KPI_METRICS:
        v, pv = cur.kpis.get(metric), prev.kpis.get(metric)
        L.append(f"• {METRIC_LABELS[metric]}: {fmt_metric(metric, v)} (kỳ trước {fmt_metric(metric, pv)}, "
                 f"{fmt_delta(pct_change(v, pv))})")
    if (d := _decompose(cur.kpis, prev.kpis)):
        L.append(d)
    L += basket_lines(cur.basket, prev.basket)

    total_delta = None
    if cur.kpis.get("revenue") is not None and prev.kpis.get("revenue") is not None:
        total_delta = cur.kpis.get("revenue") - prev.kpis.get("revenue")

    # ---- lịch, ngày thường/cuối tuần, ngày bất thường (cần doanh thu từng ngày)
    if cur.store_day is not None and prev.store_day is not None:
        cur_days = period_days(p, last_full_day)
        prev_days = period_days(prev.period)
        if p.partial and len(cur_days) < p.days:
            # so công bằng: bỏ đúng số ngày tương ứng ở cuối kỳ trước
            prev_days = prev_days[:len(cur_days)] if len(prev_days) >= len(cur_days) else prev_days
        cur_daily, prev_daily = daily_totals(cur.store_day, cur_days), daily_totals(prev.store_day, prev_days)
        if (cal := calendar_effect(cur_daily, prev_daily)):
            L.append(f"Yếu tố lịch (tính trên ngày đủ số liệu): kỳ này {cal['cur_days']} ngày, {cal['cur_weekend']} ngày "
                     f"cuối tuần; kỳ trước {cal['prev_days']} ngày, {cal['prev_weekend']} ngày cuối tuần.")
            L.append(f"  - Nếu mỗi thứ bán như kỳ trước, kỳ này dự kiến {money(cal['expected'])} → riêng lịch "
                     f"giải thích {signed(cal['calendar'])}; phần do bán thực sự tốt/kém hơn: {signed(cal['underlying'])}")
        if (ww := weekday_weekend(cur_daily, prev_daily)):
            parts = []
            for label, c, pv in (("ngày thường", ww["cur_weekday"], ww["prev_weekday"]),
                                 ("cuối tuần", ww["cur_weekend"], ww["prev_weekend"])):
                if c is not None and pv is not None:
                    parts.append(f"{label} {money(pv)} → {money(c)} ({fmt_delta(pct_change(c, pv))})")
            if parts:
                L.append("Doanh thu TB mỗi ngày: " + "; ".join(parts))
        if (an := anomalous_days(cur_daily, prev_daily)):
            L.append(f"Ngày bất thường của cả chuỗi (< {int(ANOMALY_LOW * 100)}% hoặc > {int(ANOMALY_HIGH * 100)}% mức thường):")
            for a in an:
                L.append(f"  - {weekday_name(a['day'])} {a['day']:%d/%m}: {money(a['revenue'])} so với mức thường "
                         f"{money(a['base'])} ({a['base_kind']}), {fmt_delta((a['ratio'] - 1) * 100)}")
        ev = store_events(cur.store_day, cur_days)
        ev_lines = []
        for o in ev["outages"][:MAX_OUTAGES]:
            ev_lines.append(f"  - {o['store']} {weekday_name(o['day'])} {o['day']:%d/%m}: {money(o['revenue'])} "
                            f"(mức thường {money(o['median'])}, hụt ≈ {money(o['lost'])})")
        if len(ev["outages"]) > MAX_OUTAGES:
            rest = sum(o["lost"] for o in ev["outages"][MAX_OUTAGES:])
            ev_lines.append(f"  - còn {len(ev['outages']) - MAX_OUTAGES} ngày-cửa hàng khác, hụt thêm ≈ {money(rest)}")
        for s in ev["started"]:
            ev_lines.append(f"  - {s['store']}: chỉ có doanh thu từ {s['day']:%d/%m} (mới mở hoặc dữ liệu về muộn)")
        for s in ev["stopped"]:
            ev_lines.append(f"  - {s['store']}: không có doanh thu sau {s['day']:%d/%m} (đóng cửa hoặc dữ liệu chưa về)")
        if ev_lines:
            L.append("Cửa hàng mất doanh thu trong ngày / mở / ngừng giữa kỳ (cần hỏi vận hành: đóng cửa, sự cố, "
                     "mất điện, lỗi máy POS?):")
            L += ev_lines
        if cur.store_day_truncated or prev.store_day_truncated:
            L.append("Lưu ý: dữ liệu cửa hàng × ngày bị cắt bớt (kỳ dài), các phân tích theo ngày có thể thiếu.")

    # ---- theo cửa hàng, đào sâu kênh trong cửa hàng
    cs, ps = sum_by(cur.store_channel, "store"), sum_by(prev.store_channel, "store")
    store_lines, store_items = _dimension("Theo cửa hàng", cs, ps, total_delta, conc_label="cửa hàng")
    L += store_lines
    if store_items and total_delta:
        only_one = [i for i in store_items if i["cur"] is None or i["prev"] is None]
        if only_one:
            same = sum(i["delta"] for i in store_items if i["cur"] is not None and i["prev"] is not None)
            L.append(f"  → Cửa hàng có ở cả hai kỳ: {signed(same)}; cửa hàng chỉ có ở một kỳ "
                     f"({', '.join(i['name'] for i in only_one[:3])}): {signed(total_delta - same)}")
        top = next((i for i in store_items if i["delta"] * total_delta > 0 and i["name"] != UNKNOWN), None)
        if top:
            inner = contributions(sum_by(cur.store_channel, "channel", where=("store", top["name"])) or {},
                                  sum_by(prev.store_channel, "channel", where=("store", top["name"])) or {})
            if len(inner) > 1:
                L.append(f"  Đào sâu {top['name']} — theo kênh:")
                L += contrib_lines(inner, top["delta"], DRILL_N, indent="    · ",
                                   share_label=f"mức thay đổi của {top['name']}")

    # ---- theo kênh, đào sâu cửa hàng trong kênh
    cc, pc = sum_by(cur.store_channel, "channel"), sum_by(prev.store_channel, "channel")
    ch_lines, ch_items = _dimension("Theo kênh bán", cc, pc, total_delta, conc_label="kênh")
    L += ch_lines
    if ch_items and total_delta:
        top = next((i for i in ch_items if i["delta"] * total_delta > 0 and i["name"] != UNKNOWN), None)
        if top:
            inner = contributions(sum_by(cur.store_channel, "store", where=("channel", top["name"])) or {},
                                  sum_by(prev.store_channel, "store", where=("channel", top["name"])) or {})
            if len(inner) > 1:
                L.append(f"  Đào sâu kênh {top['name']} — theo cửa hàng:")
                L += contrib_lines(inner, top["delta"], DRILL_N, indent="    · ",
                                   share_label=f"mức thay đổi của kênh {top['name']}")

    # ---- khung giờ, nhóm khách
    L += _dimension("Theo khung giờ", sum_by(cur.daypart, "daypart"), sum_by(prev.daypart, "daypart"),
                    total_delta, top=4)[0]
    seg_lines, _ = _dimension("Theo nhóm khách", sum_by(cur.segments, "segment"), sum_by(prev.segments, "segment"),
                              total_delta, top=3)
    if seg_lines:
        co, po = sum_by(cur.segments, "segment", "orders") or {}, sum_by(prev.segments, "segment", "orders") or {}
        orders_txt = "; ".join(f"{k} {vn_num(po.get(k, 0))} → {vn_num(co.get(k, 0))} đơn"
                               for k in ("Khách quay lại", "Khách mới", "Khách vãng lai") if k in co or k in po)
        if orders_txt:
            seg_lines.append(f"  → Số đơn: {orders_txt}")
    L += seg_lines

    # ---- nhóm món, món (doanh thu cấp món, không cộng với doanh thu bill nên không tính % tổng chênh lệch)
    L += _dimension("Theo nhóm món", sum_by(cur.item_type, "item_type"), sum_by(prev.item_type, "item_type"),
                    None, top=TOP_N, note="thành tiền cấp món, khác doanh thu bill", show_share=False)[0]
    L += _dimension("Theo món", sum_by(cur.products, "product"), sum_by(prev.products, "product"),
                    None, top=5, note="thành tiền cấp món, chỉ xét 300 món doanh thu cao nhất mỗi kỳ",
                    show_share=False)[0]

    if ads_lines:
        L += ads_lines
    L.append(events or "Lịch sự kiện: không có ngày lễ/khuyến mãi nào được ghi cho kỳ này và kỳ so sánh "
                       "(lịch có thể chưa đầy đủ).")

    checks = [c for c in (_sum_check("Theo cửa hàng", cs, cur.kpis), _sum_check("Theo khung giờ",
              sum_by(cur.daypart, "daypart"), cur.kpis)) if c]
    if checks:
        L.append("Kiểm tra số: " + "; ".join(checks) + " (có thể dữ liệu thay đổi giữa các truy vấn).")
    errors = list(dict.fromkeys(cur.kpis.errors + prev.kpis.errors + cur.errors + prev.errors))
    if errors:
        L.append("Lỗi một phần: " + "; ".join(errors) + ". Phần tương ứng bị thiếu.")
    L.append("Khi trả lời: nêu kết luận trước; xếp nguyên nhân theo mức đóng góp (số tiền, % tổng chênh lệch); tách "
             "phần do lịch khỏi phần do bán thực sự; chỉ khẳng định điều có số ở trên, còn lại nói là giả thuyết "
             "và nêu cần kiểm tra gì.")
    return "\n".join(L)
