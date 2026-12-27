# app/agent/tools/ads_data.py
# Đọc số liệu Meta Ads từ các tab Google Sheet báo cáo của Adsplus (một tab mỗi page) + tab ngưỡng hợp lý.
#   - Hàm thuần (test không cần mạng): parse_report_tab, parse_thresholds, classify_campaign, content_group.
#   - load_ads_data(): đọc các tab qua api_tools (cùng cơ chế + cache của read_google_sheet).
# Cấu trúc sheet và các chỗ ghi không đều (ngày không năm, ngày gõ trùng, 2 dòng tiêu đề, tab thiếu cột click):
# xem chú thích đầu config/ads_report.yaml.

import asyncio
import logging
import re
import unicodedata
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Optional

from app.agent import scopes as _scopes
from app.agent.tools.ads_config import AdsConfig, Range
from app.agent.tools.api_tools import ApiCallError, _sheet_rows_cached, parse_number

logger = logging.getLogger(__name__)

_DATE_RE = re.compile(r"^\s*(\d{1,2})\s*/\s*(\d{1,2})(?:\s*/\s*(\d{2,4}))?\s*$")


class AdsDataError(Exception):
    """Không đọc được số liệu ads (thông điệp đọc được cho người dùng)."""


@dataclass(frozen=True)
class AdRow:
    """Một chiến dịch trong một ngày."""
    ngay: date
    page: str
    campaign: str                   # tên chiến dịch đầy đủ
    ad_type: str                    # TT | Mess | IG | mã lạ (vd Threads) | "" nếu tên không đúng mẫu
    post: str                       # tên bài (đoạn cuối tên chiến dịch)
    group: str                      # nhóm nội dung
    spend: float = 0.0
    impressions: float = 0.0
    reach: float = 0.0
    clicks: float = 0.0
    engagement: float = 0.0
    messages: float = 0.0
    ig_visits: Optional[float] = None   # None = tab không có cột này
    clicks_estimated: bool = False      # click suy ra từ chi tiêu ÷ CPC (tab không có cột click)
    link_clicks: float = 0.0            # nhấp vào liên kết (mẫu số CR1)
    purchases: float = 0.0              # "Lượt mua" Meta ghi nhận
    purchase_value: float = 0.0
    follows: Optional[float] = None     # None = tab không có cột / ô để trống (chưa nhập)
    date_code: str = ""                 # mã ngày trong tên chiến dịch (vd "30.11"); "" nếu tên không đúng mẫu


@dataclass
class AdsData:
    rows: list[AdRow]
    thresholds: dict[str, dict[str, Range]]
    thresholds_source: str              # "sheet" | "config"
    read_at: Optional[datetime] = None
    warnings: list[str] = field(default_factory=list)
    follows: dict[date, float] = field(default_factory=dict)   # ngày -> follow Instagram mới (chỉ ngày đã nhập)

    @property
    def last_day(self) -> Optional[date]:
        return max((r.ngay for r in self.rows), default=None)


# ----------------------------------------------------------------------------- chuẩn hoá chữ

def fold(text: str) -> str:
    """So khớp không phân biệt hoa thường / dấu / kiểu chữ đặc biệt (𝐈𝐭'𝐬 -> it's) / nháy cong."""
    t = unicodedata.normalize("NFKC", str(text or "")).replace("’", "'").replace("‘", "'")
    t = unicodedata.normalize("NFD", t.casefold())
    t = "".join(c for c in t if unicodedata.category(c) != "Mn").replace("đ", "d")
    return re.sub(r"\s+", " ", t).strip()


def _key(text: str) -> str:
    """Khoá tên cột: như fold, bỏ thêm khoảng trắng."""
    return fold(text).replace(" ", "")


# ----------------------------------------------------------------------------- phân loại

def classify_campaign(name: str, cfg: AdsConfig) -> tuple[str, str]:
    """(loại ads, tên bài) từ tên 'Adsplus | Page | Mã ngày | Loại | Tên bài'. Tên không đúng mẫu -> ("", tên)."""
    parts = [p.strip() for p in str(name).split(cfg.separator)]
    ad_type = parts[cfg.type_part - 1] if len(parts) >= cfg.type_part else ""
    post = f" {cfg.separator} ".join(parts[cfg.post_part - 1:]).strip() if len(parts) >= cfg.post_part else ""
    known = {c.casefold(): c for c in cfg.ad_types}
    ad_type = known.get(ad_type.casefold(), ad_type)
    return ad_type, post or str(name).strip()


def campaign_date_code(name: str, cfg: AdsConfig) -> str:
    """Mã ngày của chiến dịch ('30.11'), chỉ lấy khi tên đúng mẫu đủ đoạn."""
    parts = [p.strip() for p in str(name).split(cfg.separator)]
    return parts[cfg.date_part - 1] if len(parts) >= max(cfg.post_part, cfg.date_part) else ""


def content_group(post: str, cfg: AdsConfig) -> str:
    t = fold(post)
    for g in cfg.groups:
        if any(fold(k) in t for k in g.keywords):
            return g.name
    return cfg.other_group


# ----------------------------------------------------------------------------- tab báo cáo

def _header_map(row: list[str], cfg: AdsConfig) -> Optional[dict[str, int]]:
    """Cột của từng trường nếu dòng là dòng tiêu đề (có đủ ngày, chiến dịch, chi tiêu), không thì None."""
    idx = {}
    for i, cell in enumerate(row):
        k = _key(cell)
        if k:
            idx.setdefault(k, i)
    out: dict[str, int] = {}
    for f, aliases in cfg.columns.items():
        for a in aliases:
            if _key(a) in idx:
                out[f] = idx[_key(a)]
                break
    if all(f in out for f in ("ngay", "chien_dich", "chi_tieu")):
        return out
    return None


def _cell(row: list[str], i: Optional[int]) -> str:
    return row[i].strip() if i is not None and i < len(row) else ""


def _num(row: list[str], i: Optional[int]) -> float:
    v = parse_number(_cell(row, i)) if i is not None else None
    return float(v) if v is not None else 0.0


def _vn(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def parse_report_tab(rows: list[list[str]], *, page: str, tab: str, cfg: AdsConfig,
                     today: date) -> tuple[list[AdRow], list[str]]:
    """Dòng sheet (CSV) của một tab báo cáo -> (AdRow theo ngày × chiến dịch, cảnh báo cho người đọc)."""
    warnings: list[str] = []
    mapping: Optional[dict[str, int]] = None
    # ngày thô của từng nhóm: [d, m, y|None, có ô tổng?, số dòng sheet, các dòng dữ liệu]
    groups: list[list] = []
    skipped_no_date = 0
    header_keys = {_key(a) for a in cfg.columns["chien_dich"]} | {"tong", "total"}

    for n, row in enumerate(rows, start=1):
        hm = _header_map(row, cfg)
        if hm is not None:
            if mapping:  # trường tiêu đề mới bỏ trống ở đúng cột cũ (vd cột A "Tổng chi tiêu theo ngày") -> giữ
                for f, i in mapping.items():
                    if f not in hm and not _cell(row, i):
                        hm[f] = i
            mapping = hm
            continue
        if mapping is None:
            continue
        name = _cell(row, mapping["chien_dich"])
        if not name or _key(name) in header_keys:
            continue
        m = _DATE_RE.match(_cell(row, mapping["ngay"]))
        marker = parse_number(_cell(row, mapping.get("tong_ngay"))) is not None if "tong_ngay" in mapping else False
        if m:
            d, mo = int(m.group(1)), int(m.group(2))
            y = int(m.group(3)) if m.group(3) else None
            if y is not None and y < 100:
                y += 2000
            cur = groups[-1] if groups else None
            if cur is None or (d, mo, y) != (cur[0], cur[1], cur[2]) or marker:
                groups.append([d, mo, y, marker, n, []])
        elif not groups:
            skipped_no_date += 1
            continue
        groups[-1][5].append((n, row, dict(mapping)))
    if skipped_no_date:
        warnings.append(f"tab {tab}: bỏ {skipped_no_date} dòng chiến dịch nằm trước ngày đầu tiên")

    # Năm: đi ngược từ nhóm cuối (gần nhất, không quá hôm nay); tháng tăng khi đi ngược = sang năm trước.
    dates: list[Optional[date]] = [None] * len(groups)
    year = None
    nxt: Optional[tuple[int, int]] = None
    for i in range(len(groups) - 1, -1, -1):
        d, mo, y = groups[i][0], groups[i][1], groups[i][2]
        if y is not None:
            year = y
        elif year is None:
            year = today.year if (mo, d) <= (today.month, today.day) else today.year - 1
        elif nxt is not None and mo > nxt[0]:
            year -= 1
        try:
            dates[i] = date(year, mo, d)
        except ValueError:
            warnings.append(f"tab {tab} dòng {groups[i][4]}: ngày {d:02d}/{mo:02d} không hợp lệ, bỏ qua")
        nxt = (mo, d)

    out: list[AdRow] = []
    prev: Optional[date] = None
    for g, day in zip(groups, dates):
        if day is None:
            continue
        if prev is not None and day <= prev and g[3]:
            fixed = prev + timedelta(days=1)
            warnings.append(f"tab {tab} dòng {g[4]}: ngày {day:%d/%m} ghi trùng/lùi so với ngày trước, "
                            f"đã hiểu là {_vn(fixed)} (nên sửa trong sheet)")
            day = fixed
        if day > today:
            warnings.append(f"tab {tab} dòng {g[4]}: ngày {_vn(day)} ở tương lai, bỏ qua")
            continue
        prev = max(prev, day) if prev else day
        for n, row, mp in g[5]:
            name = _cell(row, mp["chien_dich"])
            ad_type, post = classify_campaign(name, cfg)
            kind = cfg.ad_types.get(ad_type)
            row_page = (kind.page if kind else "") or page
            ad_type = (kind.group_as if kind else "") or ad_type
            spend = _num(row, mp["chi_tieu"])
            clicks, est = _num(row, mp.get("click")), False
            if "click" not in mp:
                cpc = _num(row, mp.get("cpc"))
                clicks, est = (float(round(spend / cpc)) if spend > 0 and cpc > 0 else 0.0), True
            out.append(AdRow(
                ngay=day, page=row_page, campaign=name, ad_type=ad_type, post=post, group=content_group(post, cfg),
                spend=spend, impressions=_num(row, mp.get("hien_thi")), reach=_num(row, mp.get("tiep_can")),
                clicks=clicks, engagement=_num(row, mp.get("tuong_tac")), messages=_num(row, mp.get("tin_nhan")),
                ig_visits=_num(row, mp["luot_ig"]) if "luot_ig" in mp else None, clicks_estimated=est,
                link_clicks=_num(row, mp.get("link_click")), purchases=_num(row, mp.get("don")),
                purchase_value=_num(row, mp.get("gia_tri_don")), follows=parse_number(_cell(row, mp.get("follow"))),
                date_code=campaign_date_code(name, cfg),
            ))
    if mapping is None:
        warnings.append(f"tab {tab}: không tìm thấy dòng tiêu đề (cần cột ngày, tên chiến dịch, chi tiêu)")
    return out, warnings


def follows_by_day(rows: list[AdRow]) -> dict[date, float]:
    out: dict[date, float] = {}
    for r in rows:
        if r.follows is not None:
            out[r.ngay] = out.get(r.ngay, 0.0) + r.follows
    return out


# ----------------------------------------------------------------------------- tab ngưỡng

def _threshold_key(label: str) -> Optional[str]:
    t = fold(label)
    if t.startswith("cpm"):
        return "cpm"
    if t.startswith("ctr"):
        return "ctr"
    if t.startswith("cpc"):
        return "cpc"
    if "truy cap" in t and "instagram" in t:
        return "cost_per_ig_visit"
    if t.startswith("gia tuong tac"):
        return "cost_per_engagement"
    if t.startswith("gia tin nhan"):
        return "cost_per_message"
    return None


def _parse_range(text: str) -> Optional[Range]:
    t = str(text or "").replace("%", "").strip()
    parts = [p for p in re.split(r"\s*[-–]\s*", t) if p.strip()]
    if len(parts) != 2:
        return None
    a, b = parse_number(parts[0]), parse_number(parts[1])
    if a is None or b is None or a > b:
        return None
    return float(a), float(b)


def parse_thresholds(rows: list[list[str]], brand: str) -> dict[str, dict[str, Range]]:
    """Bảng 'Ước lượng kết quả tối ưu': dòng thương hiệu (TRAVEL | COFFEE | UCAV), dòng nền tảng bên dưới, rồi mỗi
    dòng một chỉ số. Trả {Facebook|Instagram: {chỉ số: (thấp, cao)}} cho cột của `brand`; không thấy -> {}."""
    b = fold(brand)
    for r, row in enumerate(rows):
        cols = [i for i, c in enumerate(row) if fold(c) == b]
        if not cols:
            continue
        start = cols[0]
        end = next((i for i in range(start + 1, len(row)) if row[i].strip()), 10 ** 6)
        plat_cols: dict[str, int] = {}
        for prow in rows[r + 1:r + 3]:
            for i in range(start, min(end, len(prow))):
                p = fold(prow[i])
                if p in ("facebook", "instagram"):
                    plat_cols.setdefault(p.capitalize(), i)
            if plat_cols:
                break
        out: dict[str, dict[str, Range]] = {p: {} for p in plat_cols}
        for mrow in rows[r + 1:]:
            key = next((k for k in (_threshold_key(c) for c in mrow[:3]) if k), None)
            if not key:
                continue
            for p, i in plat_cols.items():
                rng = _parse_range(mrow[i]) if i < len(mrow) else None
                if rng:
                    out[p][key] = rng
        return {p: v for p, v in out.items() if v}
    return {}


# ----------------------------------------------------------------------------- đọc sheet

async def load_ads_data(cfg: AdsConfig, today: date) -> AdsData:
    """Đọc các tab báo cáo + tab ngưỡng. Tab lỗi -> ghi cảnh báo, đọc tiếp; mọi tab báo cáo lỗi -> AdsDataError."""
    scfg = _scopes.load_scopes_config()
    scope = scfg.scopes.get(cfg.scope)
    if scope is None or scope.connector not in scfg.connectors:
        raise AdsDataError(f"chưa khai báo khối '{cfg.scope}' (Google Sheet) trong config/scopes.yaml")
    conn = scfg.connectors[scope.connector]
    tabs = getattr(conn, "tabs", None)
    if tabs is None:
        raise AdsDataError(f"khối '{cfg.scope}' không phải Google Sheet")
    names = list(cfg.tabs) + ([t for t in (cfg.thresholds_tab, cfg.follow_tab) if t])
    missing = [t for t in names if t not in tabs]
    if missing:
        raise AdsDataError(f"config/scopes.yaml chưa khai báo tab {', '.join(missing)} của khối '{cfg.scope}'")

    async def read(tab_name):
        try:
            rows, read_at, _ = await _sheet_rows_cached(conn, tabs[tab_name])
            return rows, read_at, None
        except ApiCallError as e:
            return None, None, str(e)
        except Exception as e:  # không để lỗi lạ làm sập lượt hỏi
            logger.exception("ads: đọc tab %s lỗi", tab_name)
            return None, None, f"lỗi {type(e).__name__}"

    results = await asyncio.gather(*(read(t) for t in names))
    by_tab = dict(zip(names, results))
    data = AdsData(rows=[], thresholds={}, thresholds_source="config")
    ok_tabs = 0
    for tab_name, page in cfg.tabs.items():
        rows, read_at, err = by_tab[tab_name]
        if err:
            data.warnings.append(f"không đọc được tab {tab_name} ({page}): {err}")
            continue
        ok_tabs += 1
        data.read_at = max(data.read_at, read_at) if data.read_at else read_at
        parsed, warns = parse_report_tab(rows, page=page, tab=tab_name, cfg=cfg, today=today)
        data.rows.extend(parsed)
        data.warnings.extend(warns)
    if not ok_tabs:
        raise AdsDataError("không đọc được tab báo cáo nào: " + "; ".join(data.warnings))

    if cfg.follow_tab:
        rows, _, err = by_tab[cfg.follow_tab]
        if err:
            data.warnings.append(f"không đọc được tab {cfg.follow_tab} (lượt follow): {err}")
        else:   # chỉ lấy cột follow; dòng của tab này trùng tab báo cáo nên không cộng vào data.rows
            parsed, _ = parse_report_tab(rows, page=next(iter(cfg.tabs.values())), tab=cfg.follow_tab, cfg=cfg,
                                         today=today)
            data.follows = follows_by_day(parsed)
    else:
        data.follows = follows_by_day(data.rows)

    th = {}
    if cfg.thresholds_tab:
        rows, _, err = by_tab[cfg.thresholds_tab]
        if err:
            data.warnings.append(f"không đọc được tab ngưỡng ({err}), dùng ngưỡng trong config/ads_report.yaml")
        else:
            th = parse_thresholds(rows, cfg.thresholds_brand)
            if not th:
                data.warnings.append(f"tab ngưỡng không có cột {cfg.thresholds_brand}, dùng ngưỡng trong cấu hình")
    if th:
        merged = {p: dict(v) for p, v in cfg.thresholds.items()}   # sheet ghi đè, thiếu thì giữ cấu hình
        for p, v in th.items():
            merged.setdefault(p, {}).update(v)
        data.thresholds, data.thresholds_source = merged, "sheet"
    else:
        data.thresholds = {p: dict(v) for p, v in cfg.thresholds.items()}
    data.rows.sort(key=lambda r: (r.ngay, r.page, -r.spend))
    return data


def with_rows(data: AdsData, rows: list[AdRow]) -> AdsData:
    return replace(data, rows=rows)
