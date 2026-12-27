# app/agent/tools/ads_house.py
# Ads của NYNA House (UCAV, MupiLand): dữ liệu nhúng vào dashboard và báo cáo chữ cho tool ads_performance. Hàm thuần.
# Khác ads coffee: mục tiêu là tin nhắn và đơn, nên thêm
#   CR1 = tin nhắn ÷ nhấp liên kết (có thể > 100%) · CR2 = đơn ÷ tin nhắn · chi phí / đơn
# Giá tin nhắn và CR1 chỉ tính trên bài Mess. Đơn và doanh thu tạm lấy từ "Lượt mua" Meta ghi nhận.
# Ngưỡng theo kênh (Facebook / Instagram), nhóm nội dung có thể đổi cận; tổng nhiều kênh thì không chấm.
# Công thức lặp lại trong JS của ads_house_template.py: đổi một bên phải đổi bên kia.

import re
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Optional

from app.agent.tools import ads_metrics as M
from app.agent.tools.ads_config import AdsConfig, Range
from app.agent.tools.ads_data import AdRow, AdsData, fold

HISTORY_MONTHS = 6
MAX_CAMPAIGNS = 25
CHANNELS = {"Facebook": "FB", "Instagram": "IG"}
PURCHASE_NOTE = ("Đơn chốt và doanh thu tạm lấy từ \"Lượt mua\" Meta ghi nhận, chưa đủ đơn và nhiều đơn chưa có giá trị: "
                 "CR2, chi phí / đơn, Ads / Doanh thu chỉ để tham khảo.")


@dataclass(frozen=True)
class Sum:
    spend: float
    impressions: float
    clicks: float
    engagement: float
    messages: float
    purchases: float
    value: float
    mess_spend: float
    mess_messages: float
    mess_links: float

    @staticmethod
    def of(rows: Iterable[AdRow]) -> "Sum":
        rs = list(rows)
        ms = [r for r in rs if r.ad_type == "Mess"]

        def t(xs, k):
            return sum(getattr(r, k) for r in xs)
        return Sum(t(rs, "spend"), t(rs, "impressions"), t(rs, "clicks"), t(rs, "engagement"), t(rs, "messages"),
                   t(rs, "purchases"), t(rs, "purchase_value"), t(ms, "spend"), t(ms, "messages"),
                   t(ms, "link_clicks"))

    @staticmethod
    def _div(a: float, b: float, k: float = 1) -> Optional[float]:
        return a / b * k if b else None

    @property
    def cpr(self): return self._div(self.mess_spend, self.mess_messages)
    @property
    def cpm(self): return self._div(self.spend, self.impressions, 1000)
    @property
    def ctr(self): return self._div(self.clicks, self.impressions, 100)
    @property
    def cr1(self): return self._div(self.mess_messages, self.mess_links, 100)
    @property
    def cr2(self): return self._div(self.purchases, self.messages, 100)
    @property
    def cost_per_order(self): return self._div(self.spend, self.purchases)


# ----------------------------------------------------------------------------- tên, ngày bắt đầu, ngưỡng

def display_name(post: str, cfg: AdsConfig) -> str:
    out = post
    for short, full in cfg.names.items():
        out = re.sub(rf"(?<!\w){re.escape(short)}(?!\w)", full, out)
    return " · ".join(p.strip() for p in out.split(cfg.separator) if p.strip())


def start_date(code: str, first: date) -> date:
    """Ngày lên bài theo mã trong tên ("16.12"), lấy năm gần ngày có số liệu đầu tiên nhất. Mã sai hoặc sau ngày đó
    (gõ nhầm) -> ngày có số liệu đầu tiên."""
    m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})", code or "")
    if not m:
        return first
    options = []
    for y in (first.year, first.year - 1):
        try:
            options.append(date(y, int(m.group(2)), int(m.group(1))))
        except ValueError:
            pass
    options = [d for d in options if d <= first]
    return max(options) if options and (first - max(options)).days <= 60 else first


def threshold(cfg: AdsConfig, th: dict, platform: str, metric: str, group: str = "") -> Optional[Range]:
    base = th.get(platform, {}).get(metric)
    if base is None:
        return None
    lo, hi = cfg.group_thresholds.get(group, {}).get(metric, (None, None))
    return (base[0] if lo is None else lo, base[1] if hi is None else hi)


def platform_of(page: str, cfg: AdsConfig) -> str:
    return cfg.pages[page].platform if page in cfg.pages else "Facebook"


def _campaign_key(r: AdRow) -> tuple:
    return r.page, r.ad_type, r.date_code, r.post


# ----------------------------------------------------------------------------- dữ liệu dashboard

def _n(x: float):
    return int(x) if float(x).is_integer() else round(x, 2)


def build_house_payload(cfg: AdsConfig, data: AdsData, as_of: date, *, brand: str, fee_note: str = "",
                        generated: str = "", expires: str = "") -> dict:
    """JSON nhúng vào ads_house_template: các dòng ngày × chiến dịch của HISTORY_MONTHS tháng tới as_of."""
    first_seen: dict[tuple, date] = {}
    for r in data.rows:
        k = _campaign_key(r)
        first_seen[k] = min(first_seen.get(k, r.ngay), r.ngay)
    start = M.recent_months(as_of, HISTORY_MONTHS)[0]
    rows = [r for r in data.rows if start <= r.ngay <= as_of
            and (r.spend > 0 or r.messages or r.purchases or r.engagement or r.impressions)]
    camps: dict[tuple, int] = {}
    listed = []
    packed = []
    for r in rows:
        k = _campaign_key(r)
        if k not in camps:
            camps[k] = len(listed)
            listed.append({"n": display_name(r.post, cfg), "st": start_date(r.date_code, first_seen[k]).isoformat(),
                           "c": CHANNELS[platform_of(r.page, cfg)], "t": r.ad_type or "?", "g": r.group,
                           "code": r.date_code})
        packed.append([r.ngay.isoformat(), camps[k], *(_n(x) for x in (
            r.spend, r.reach, r.impressions, r.engagement, r.purchases, r.messages, r.clicks, r.link_clicks,
            r.purchase_value))])
    plan = cfg.plan
    return {
        "brand": brand, "name": cfg.brand_name, "source": cfg.source_note, "as_of": as_of.isoformat(),
        "first": min((r.ngay for r in data.rows), default=as_of).isoformat(),
        "read_at": data.read_at.strftime("%H:%M %d/%m/%Y") if data.read_at else "",
        "generated": generated, "expires": expires, "fee_note": fee_note,
        "purchase_note": PURCHASE_NOTE, "revenue_ok": cfg.revenue_from_purchases,
        "camps": listed, "rows": packed,
        "types": {t.code: t.label for t in cfg.ad_types.values() if not t.group_as},
        "follows": {d.isoformat(): _n(v) for d, v in sorted(data.follows.items()) if start <= d <= as_of},
        "th": {CHANNELS[p]: {k: list(v) for k, v in m.items()} for p, m in data.thresholds.items() if m},
        "group_th": {g: {k: list(v) for k, v in m.items()} for g, m in cfg.group_thresholds.items()},
        "freq": list(cfg.frequency) if cfg.frequency else None, "learning_days": cfg.learning_days,
        "plan": None if plan is None else {
            "since": plan.since, "daily": {CHANNELS[p]: v for p, v in plan.daily.items()},
            "notes": {CHANNELS.get(p, p): v for p, v in plan.notes.items()}, "tiktok": plan.tiktok},
        "warnings": data.warnings[:10],
    }


# ----------------------------------------------------------------------------- báo cáo chữ

def _d(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _p(x: Optional[float], dec: int = 1) -> str:
    return "–" if x is None else M.num(x, dec) + "%"


def _change(cur: Optional[float], prev: Optional[float]) -> str:
    if not prev or cur is None:
        return ""
    ch = (cur / prev - 1) * 100
    return f" ({'▲' if ch >= 0 else '▼'} {M.num(abs(ch), 1)}%)"


def _judged(cfg, th, platform, metric, value, text, group="") -> tuple[str, str]:
    rng = threshold(cfg, th, platform, metric, group)
    j = M.judge(value, rng, metric in ("ctr", "cr1"))
    return (f"{text} [{M.JUDGE_TEXT[j]}]" if j != "na" else text), j


def _metrics(s: Sum, cfg, th, platform: str, group: str = "", judge: bool = True) -> tuple[str, list[str]]:
    """(chữ các chỉ số, danh sách chỉ số Xấu)."""
    items = [("cost_per_message", "giá tin nhắn", s.cpr, M.vnd(s.cpr)), ("cpm", "CPM", s.cpm, M.vnd(s.cpm)),
             ("ctr", "CTR", s.ctr, _p(s.ctr, 2)), ("cr1", "CR1", s.cr1, _p(s.cr1))]
    out, bad = [], []
    for key, label, value, text in items:
        shown, j = _judged(cfg, th, platform, key, value, text, group) if judge else (text, "na")
        out.append(f"{label} {shown}")
        if j == "bad":
            bad.append(f"{label} {text}")
    if judge and th.get(platform) and s.mess_spend > 0 and not s.mess_messages:
        bad.insert(0, "0 tin nhắn")
    return " · ".join(out), bad


def _campaign_groups(rows: list[AdRow]) -> list[list[AdRow]]:
    by: dict[tuple, list[AdRow]] = {}
    for r in rows:
        by.setdefault(_campaign_key(r), []).append(r)
    return sorted(by.values(), key=lambda rs: -sum(r.spend for r in rs))


def _month_lines(cfg: AdsConfig, rows: list[AdRow], as_of: date) -> list[str]:
    first, n = as_of.replace(day=1), M.days_in_month(as_of)
    mine = [r for r in rows if first <= r.ngay <= as_of]
    s = Sum.of(mine)
    out = [f"LŨY KẾ THÁNG {as_of:%m/%Y} (01–{as_of:%d/%m}): chi {M.vnd(s.spend)} · TB/ngày {M.vnd(s.spend / as_of.day)} · "
           f"dự báo cả tháng {M.vnd(s.spend / as_of.day * n)} (theo tốc độ chi hiện tại) · tin nhắn "
           f"{M.num(s.messages)} · giá tin nhắn {M.vnd(s.cpr)} · đơn {M.num(s.purchases)}"]
    daily = cfg.plan.for_month(M.month_key(as_of)) if cfg.plan else {}
    if not daily:
        return out + ["- Kế hoạch chi tiêu tháng này: chưa xác định."]
    for platform, v in [*daily.items(), ("Tổng", sum(daily.values()))]:
        real = sum(r.spend for r in mine if platform in ("Tổng", platform_of(r.page, cfg)))
        out.append(f"- {platform}: kế hoạch {M.vnd(v)}/ngày, lũy kế {M.vnd(v * as_of.day)}, thực tế {M.vnd(real)} "
                   f"= {M.pct(real / (v * as_of.day))} kế hoạch")
    return out


def build_house_text(cfg: AdsConfig, data: AdsData, start: date, end: date, *, fee_note: str = "",
                     campaign: str = "", today: Optional[date] = None) -> str:
    """Báo cáo chữ một kỳ, so với kỳ liền trước cùng số ngày. campaign: chỉ các bài có tên chứa cụm này."""
    th, last = data.thresholds, data.last_day
    head = [f"CHI PHÍ QUẢNG CÁO {cfg.brand_name} (Meta: Facebook + Instagram; {cfg.source_note}). Đây KHÔNG phải ads coffee. "
            f"Ngày có số liệu mới nhất: {_d(last)}.", fee_note,
            PURCHASE_NOTE if cfg.revenue_from_purchases else
            "Đơn chốt là \"Lượt mua\" Meta ghi nhận; chưa có dữ liệu doanh thu (chờ Pancake/sale)."]
    if not any(th.values()):
        head.append(f"Marketing chưa chốt ngưỡng cho {cfg.brand_name}: không chấm Tốt / Đạt / Xấu, không tự đặt ngưỡng.")
    if end > last:
        head.append(f"Kỳ hỏi kéo dài sau ngày có số liệu mới nhất; chỉ tính đến {_d(last)}.")
        end = last
    if today is not None and end >= today:
        head.append(f"Số liệu ngày {_d(today)} chưa đủ ngày: đừng so trực tiếp với ngày trọn vẹn.")
    if start > end:
        return "\n".join(head + [f"Không có số liệu trong kỳ hỏi (số liệu có đến {_d(last)})."])
    source = data.rows
    if campaign:
        want = fold(campaign)
        source = [r for r in data.rows if want in fold(r.post) or want in fold(display_name(r.post, cfg))]
        if not source:
            return "\n".join(head + [f"Không có chiến dịch nào tên '{campaign}' trong ads {cfg.brand_name}."])
        head.append(f"CHỈ TÍNH chiến dịch: {'; '.join(sorted({display_name(r.post, cfg) for r in source})[:10])}.")
    n = (end - start).days + 1
    p_from, p_to = start - timedelta(days=n), start - timedelta(days=1)
    rows = [r for r in source if start <= r.ngay <= end]
    prev = Sum.of(r for r in source if p_from <= r.ngay <= p_to)
    if not rows:
        return "\n".join(head + [f"Kỳ {_d(start)}–{_d(end)}: không có số liệu. Có số liệu từ "
                                 f"{_d(min(r.ngay for r in source))} đến {_d(max(r.ngay for r in source))}."])
    s = Sum.of(rows)
    span = f"NGÀY {_d(end)}" if n == 1 else f"KỲ {_d(start)}–{_d(end)} ({n} ngày)"
    before = _d(p_to) if n == 1 else f"{_d(p_from)}–{_d(p_to)}"
    body = [f"{span}, trong ngoặc là thay đổi so với {before}:",
            f"- Chi tiêu {M.vnd(s.spend)}{_change(s.spend, prev.spend)} · tin nhắn {M.num(s.messages)}"
            f"{_change(s.messages, prev.messages)} · giá tin nhắn (bài Mess) {M.vnd(s.cpr)}{_change(s.cpr, prev.cpr)}",
            f"- CPM {M.vnd(s.cpm)} · CTR {_p(s.ctr, 2)} · CR1 (tin nhắn ÷ nhấp liên kết) {_p(s.cr1)} · tương tác "
            f"{M.num(s.engagement)}",
            f"- Đơn chốt (tạm) {M.num(s.purchases)} · CR2 (đơn ÷ tin nhắn) {_p(s.cr2)} · chi phí / đơn "
            f"{M.vnd(s.cost_per_order)}"
            + (f" · doanh thu tạm {M.vnd(s.value)} · Ads / Doanh thu {M.pct(s.spend / s.value)}"
               if cfg.revenue_from_purchases and s.value else "")]
    body.append("Theo kênh (chấm theo ngưỡng của kênh):" if th else "Theo kênh:")
    for platform in CHANNELS:
        mine = [r for r in rows if platform_of(r.page, cfg) == platform]
        if mine:
            a = Sum.of(mine)
            body.append(f"- {platform}: chi {M.vnd(a.spend)} ({M.pct(a.spend / s.spend) if s.spend else '–'}) · tin nhắn "
                        f"{M.num(a.messages)} · {_metrics(a, cfg, th, platform)[0]}")
    groups = M.by_key(rows, lambda r: r.group)
    if len(groups) > 1:
        body.append("Theo nhóm nội dung:")
        for g, _ in sorted(groups.items(), key=lambda kv: -kv[1].spend):
            a = Sum.of(r for r in rows if r.group == g)
            body.append(f"- {g}: chi {M.vnd(a.spend)} · tin nhắn {M.num(a.messages)} · giá tin nhắn {M.vnd(a.cpr)} · CR1 "
                        f"{_p(a.cr1)} · đơn {M.num(a.purchases)}")
    if n > 1 and n <= 31:
        body.append("Theo ngày: " + ", ".join(
            f"{date.fromisoformat(k):%d/%m} chi {M.vnd(a.spend)} / {M.num(a.messages)} tin nhắn"
            for k, a in sorted(M.by_key(rows, lambda r: r.ngay.isoformat()).items())))
    camps = [c for c in _campaign_groups(rows) if sum(r.spend for r in c) > 0]
    body.append(f"Chiến dịch ({len(camps)}, chi nhiều nhất trước):")
    first_seen = {}
    for r in data.rows:
        first_seen[_campaign_key(r)] = min(first_seen.get(_campaign_key(r), r.ngay), r.ngay)
    flagged = []
    for i, c in enumerate(camps):
        r0, a = c[0], Sum.of(c)
        platform = platform_of(r0.page, cfg)
        learning = (end - start_date(r0.date_code, first_seen[_campaign_key(r0)])).days + 1 < cfg.learning_days
        text, bad = _metrics(a, cfg, th, platform, r0.group, judge=r0.ad_type == "Mess" and not learning)
        name = M.dated(r0.date_code, display_name(r0.post, cfg))
        if bad:
            flagged.append(f"- {name} [{CHANNELS[platform]}]: {', '.join(bad)} (chi {M.vnd(a.spend)})")
        if i < MAX_CAMPAIGNS:
            body.append(f"- {name} [{CHANNELS[platform]}, {r0.ad_type}, {r0.group}{', máy đang học' if learning else ''}]: chi "
                        f"{M.vnd(a.spend)} · tin nhắn {M.num(a.messages)} · {text} · đơn {M.num(a.purchases)}")
    if any(th.values()):
        body.append("Chiến dịch có chỉ số Xấu trong kỳ:" if flagged else "Không có chiến dịch ngoài ngưỡng trong kỳ.")
        body += flagged[:15]
    if not campaign:
        body += _month_lines(cfg, data.rows, end)
    if data.warnings:
        body.append("Lưu ý dữ liệu sheet: " + "; ".join(data.warnings[:6]))
    return "\n".join(x for x in head + body if x)
