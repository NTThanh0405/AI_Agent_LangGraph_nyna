# app/agent/tools/ads_metrics.py
# Chỉ số chi phí Ads (hàm thuần, test không cần mạng/DB). Định nghĩa theo tài liệu Marketing (tab "Chỉ số"):
#   cộng tiền và lượt TRƯỚC, chia SAU; không cộng / lấy trung bình các tỉ lệ có sẵn trong sheet.
#   CPM = chi tiêu ÷ hiển thị × 1.000 · CTR = click ÷ hiển thị · CPC = chi tiêu ÷ click
#   Giá tương tác = chi tiêu ads TT ÷ tương tác ads TT · Giá tin nhắn = chi tiêu ads Mess ÷ tin nhắn ads Mess
#   Chi phí / lượt truy cập trang IG = chi tiêu ads IG ÷ lượt truy cập trang IG
#   Tiếp cận KHÔNG cộng được giữa chiến dịch / ngày -> chỉ dùng ở cấp một dòng (tần suất).
# Chấm theo ngưỡng hợp lý [thấp, cao]: chi phí (CPM, CPC, giá...) cao hơn ngưỡng = xấu, thấp hơn = tốt; CTR ngược lại.

import calendar
import math
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Optional

from app.agent.tools.ads_config import AdsConfig, MonthKpi, Range
from app.agent.tools.ads_data import AdRow

INF = math.inf


@dataclass(frozen=True)
class Agg:
    spend: float = 0.0
    impressions: float = 0.0
    clicks: float = 0.0
    engagement: float = 0.0
    messages: float = 0.0
    ig_visits: float = 0.0
    ig_known: bool = False          # có ít nhất một dòng có cột lượt truy cập trang IG
    clicks_estimated: bool = False
    rows: int = 0

    @staticmethod
    def of(rows: Iterable[AdRow]) -> "Agg":
        s = i = c = e = m = v = 0.0
        known = est = False
        n = 0
        for r in rows:
            s += r.spend
            i += r.impressions
            c += r.clicks
            e += r.engagement
            m += r.messages
            if r.ig_visits is not None:
                v += r.ig_visits
                known = True
            est = est or r.clicks_estimated
            n += 1
        return Agg(s, i, c, e, m, v, known, est, n)

    @property
    def cpm(self) -> Optional[float]:
        return self.spend / self.impressions * 1000 if self.impressions else None

    @property
    def ctr(self) -> Optional[float]:          # %
        return self.clicks / self.impressions * 100 if self.impressions else None

    @property
    def cpc(self) -> Optional[float]:
        return self.spend / self.clicks if self.clicks else None

    @property
    def cost_per_engagement(self) -> Optional[float]:
        return self.spend / self.engagement if self.engagement else None

    @property
    def cost_per_message(self) -> Optional[float]:
        return self.spend / self.messages if self.messages else None

    @property
    def cost_per_ig_visit(self) -> Optional[float]:
        return self.spend / self.ig_visits if self.ig_visits else None


def judge(value: Optional[float], rng: Optional[Range], higher_is_better: bool = False) -> str:
    """'good' | 'ok' | 'bad' | 'na' (không có số / không có ngưỡng)."""
    if rng is None or value is None or (isinstance(value, float) and math.isnan(value)):
        return "na"
    lo, hi = rng
    if value < lo:
        return "bad" if higher_is_better else "good"
    if value > hi:
        return "good" if higher_is_better else "bad"
    return "ok"


JUDGE_TEXT = {"good": "Tốt", "ok": "Đạt", "bad": "Xấu", "na": ""}


# ----------------------------------------------------------------------------- kết quả chính theo loại ads

@dataclass(frozen=True)
class MainResult:
    label: str                      # "Tương tác" | "Tin nhắn" | "Lượt truy cập trang IG" | "Click"
    metric: str                     # tên chỉ số chi phí: "giá tương tác" ...
    count: float
    cost: Optional[float]           # chi phí / kết quả (None nếu 0 kết quả)
    threshold: Optional[Range]


def main_result(ad_type: str, a: Agg, platform: str, cfg: AdsConfig,
                thresholds: dict[str, dict[str, Range]]) -> Optional[MainResult]:
    """Kết quả chính để chấm một loại ads (theo đúng mục tiêu). Loại không khai báo -> None (không chấm)."""
    t = cfg.ad_types.get(ad_type)
    if t is None:
        return None
    fb, ig = thresholds.get("Facebook", {}), thresholds.get("Instagram", {})
    th = ig if platform == "Instagram" else fb
    if t.result == "tin_nhan":
        return MainResult("Tin nhắn", "giá tin nhắn", a.messages, a.cost_per_message,
                          th.get("cost_per_message") or fb.get("cost_per_message"))
    if t.result == "tuong_tac":
        return MainResult("Tương tác", "giá tương tác", a.engagement, a.cost_per_engagement,
                          th.get("cost_per_engagement") or fb.get("cost_per_engagement"))
    if t.result == "luot_ig" and a.ig_known:
        return MainResult("Lượt truy cập trang IG", "chi phí / lượt truy cập trang IG", a.ig_visits,
                          a.cost_per_ig_visit, ig.get("cost_per_ig_visit"))
    return MainResult("Click", "CPC", a.clicks, a.cpc, th.get("cpc") or ig.get("cpc"))


# ----------------------------------------------------------------------------- theo chiến dịch / nhóm / loại

@dataclass(frozen=True)
class Campaign:
    page: str
    ad_type: str
    post: str
    group: str
    agg: Agg
    reach: float                    # cộng tiếp cận các ngày: chỉ đúng khi xem MỘT ngày (tần suất)
    date_code: str = ""


def campaigns(rows: Iterable[AdRow]) -> list[Campaign]:
    """Gộp theo (page, mã ngày, loại, tên bài), xếp chi tiêu giảm dần: cùng tên bài khác ngày là hai chiến dịch."""
    buckets: dict[tuple, list[AdRow]] = {}
    for r in rows:
        buckets.setdefault((r.page, r.ad_type, r.post, r.group, r.date_code), []).append(r)
    out = [Campaign(p, t, n, g, Agg.of(rs), sum(r.reach for r in rs), d) for (p, t, n, g, d), rs in buckets.items()]
    return sorted(out, key=lambda c: (-c.agg.spend, c.post))


def by_key(rows: Iterable[AdRow], key) -> dict[str, Agg]:
    buckets: dict[str, list[AdRow]] = {}
    for r in rows:
        buckets.setdefault(key(r), []).append(r)
    return {k: Agg.of(v) for k, v in buckets.items()}


@dataclass(frozen=True)
class Alert:
    page: str
    ad_type: str
    post: str
    why: str                        # "giá tin nhắn 65.233đ" | "0 tin nhắn"
    ratio: float                    # giá trị ÷ cận trên (nặng nhất lên đầu); 0 kết quả = vô cùng
    spend: float
    date_code: str = ""


def dated(code: str, post: str) -> str:
    """Tên bài kèm mã ngày: '30.11 | NYNA NGUYỄN TRÃI'."""
    return f"{code} | {post}" if code else post


def vnd(x: Optional[float]) -> str:
    if x is None:
        return "–"
    return f"{round(x):,}".replace(",", ".") + "đ"


def num(x: Optional[float], decimals: int = 0) -> str:
    if x is None:
        return "–"
    s = f"{x:,.{decimals}f}"
    return s.replace(",", "\0").replace(".", ",").replace("\0", ".")


def pct(x: Optional[float], decimals: int = 1) -> str:
    """x là tỉ lệ (0.228) -> '22,8%'."""
    return "–" if x is None else num(x * 100, decimals) + "%"


def alerts(rows: Iterable[AdRow], cfg: AdsConfig, thresholds: dict[str, dict[str, Range]]) -> list[Alert]:
    """Chiến dịch có chi tiêu mà chỉ số chính xấu hơn cận trên ngưỡng, hoặc chi tiền mà 0 kết quả (tab
    'Cách chấm & cảnh báo'). Nên gọi cho các dòng của MỘT ngày."""
    out = []
    for c in campaigns(rows):
        if c.agg.spend <= 0:
            continue
        page = cfg.pages.get(c.page)
        res = main_result(c.ad_type, c.agg, page.platform if page else "Facebook", cfg, thresholds)
        if res is None or res.threshold is None:
            continue
        if res.cost is None:
            out.append(Alert(c.page, c.ad_type, c.post, f"0 {res.label.lower()}", INF, c.agg.spend, c.date_code))
        elif judge(res.cost, res.threshold) == "bad":
            out.append(Alert(c.page, c.ad_type, c.post, f"{res.metric} {vnd(res.cost)}",
                             res.cost / res.threshold[1], c.agg.spend, c.date_code))
    return sorted(out, key=lambda a: (-a.ratio, -a.spend))


# ----------------------------------------------------------------------------- lũy kế tháng

def month_key(d: date) -> str:
    return f"{d.year}-{d.month:02d}"


def days_in_month(d: date) -> int:
    return calendar.monthrange(d.year, d.month)[1]


@dataclass(frozen=True)
class MonthProgress:
    month: str                      # YYYY-MM
    as_of: date
    days_run: int
    days_in_month: int
    spend: float
    daily: list[float]              # chi tiêu từng ngày 1..as_of
    kpi: Optional[MonthKpi]
    revenue: Optional[float]        # doanh thu lũy kế cùng kỳ (None = chưa có / không có quyền)

    @property
    def time_pct(self) -> float:
        return self.days_run / self.days_in_month

    @property
    def per_day(self) -> float:
        return self.spend / self.days_run if self.days_run else 0.0

    @property
    def forecast(self) -> float:
        return self.per_day * self.days_in_month

    @property
    def budget(self) -> Optional[float]:
        return self.kpi.ads_budget if self.kpi else None

    @property
    def budget_pct(self) -> Optional[float]:
        return self.spend / self.budget if self.budget else None

    @property
    def plan_per_day(self) -> Optional[float]:
        return round(self.budget / self.days_in_month) if self.budget else None

    @property
    def ads_to_revenue(self) -> Optional[float]:
        return self.spend / self.revenue if self.revenue else None

    @property
    def revenue_per_ads(self) -> Optional[float]:
        return self.revenue / self.spend if self.revenue and self.spend else None

    @property
    def revenue_kpi_pct(self) -> Optional[float]:
        if self.revenue is None or not self.kpi or not self.kpi.revenue_kpi:
            return None
        return self.revenue / self.kpi.revenue_kpi


def month_progress(rows: list[AdRow], as_of: date, cfg: AdsConfig, revenue: Optional[float] = None) -> MonthProgress:
    start = as_of.replace(day=1)
    daily = [0.0] * as_of.day
    for r in rows:
        if start <= r.ngay <= as_of:
            daily[r.ngay.day - 1] += r.spend
    return MonthProgress(month_key(as_of), as_of, as_of.day, days_in_month(as_of), sum(daily), daily,
                         cfg.month_kpi(month_key(as_of)), revenue)


def recent_months(as_of: date, n: int) -> list[date]:
    """Ngày đầu của n tháng gần nhất (gồm tháng của as_of), cũ trước."""
    out, d = [], as_of.replace(day=1)
    for _ in range(n):
        out.append(d)
        d = (d - timedelta(days=1)).replace(day=1)
    return list(reversed(out))


def spend_by_month_page(rows: Iterable[AdRow], months: list[date], as_of: date) -> dict[str, dict[str, float]]:
    keys = {month_key(m) for m in months}
    out: dict[str, dict[str, float]] = {month_key(m): {} for m in months}
    for r in rows:
        k = month_key(r.ngay)
        if k in keys and r.ngay <= as_of:
            out[k][r.page] = out[k].get(r.page, 0.0) + r.spend
    return out
