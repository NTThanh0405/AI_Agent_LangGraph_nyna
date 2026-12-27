# app/agent/tools/ads_config.py
# Nạp cấu hình báo cáo + dashboard chi phí Ads Meta, mỗi nhãn một file: config/ads_report.yaml (ads coffee),
# config/ads_ucav.yaml, config/ads_mupi.yaml. Tự nạp lại khi file đổi (mtime).
# File sai: giữ bản đã nạp trước đó (lần đầu sai thì raise AdsConfigError để tool báo rõ). Không bao giờ tự đoán
# KPI / ngân sách / ngưỡng: thiếu = None.

import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml

log = logging.getLogger(__name__)

ADS_CONFIG_PATH = Path(os.environ.get("ADS_REPORT_CONFIG", "config/ads_report.yaml"))
BRAND_PATHS = {"coffee": ADS_CONFIG_PATH, "ucav": Path("config/ads_ucav.yaml"), "mupi": Path("config/ads_mupi.yaml")}
_MONTH_KEY = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
FIELDS = ("ngay", "tong_ngay", "chien_dich", "chi_tieu", "hien_thi", "tiep_can", "click", "tuong_tac", "tin_nhan",
          "luot_ig", "cpc", "link_click", "don", "gia_tri_don", "follow")
REQUIRED_FIELDS = ("ngay", "chien_dich", "chi_tieu")
RESULT_FIELDS = ("tuong_tac", "tin_nhan", "luot_ig", "click")
PLATFORMS = ("Facebook", "Instagram")
THRESHOLD_KEYS = ("cpm", "ctr", "cpc", "cost_per_engagement", "cost_per_message", "cost_per_ig_visit",
                  "cr1")


class AdsConfigError(ValueError):
    """config/ads_report.yaml sai dạng."""


@dataclass(frozen=True)
class AdType:
    code: str
    label: str
    result: str                       # tuong_tac | tin_nhan | luot_ig | click (chấm theo CPC)
    page: str = ""                    # bài loại này thuộc page nào ("" = page của tab)
    group_as: str = ""                # gộp vào loại nào khi thống kê ("" = giữ nguyên)


@dataclass(frozen=True)
class Page:
    name: str
    label: str
    platform: str                     # Facebook | Instagram


@dataclass(frozen=True)
class ContentGroup:
    name: str
    keywords: tuple[str, ...]
    revenue_source: str = ""
    kpi_source: str = ""


@dataclass(frozen=True)
class MonthKpi:
    revenue_kpi: Optional[float]
    ads_to_revenue: Optional[float]   # tỉ lệ (0.0226 = 2,26%)
    ads_budget: Optional[float]       # đã tính sẵn (khai báo, hoặc revenue_kpi × ads_to_revenue)
    status: str = ""
    note: str = ""


Range = tuple[float, float]
OpenRange = tuple[Optional[float], Optional[float]]        # None = giữ cận của kênh


@dataclass(frozen=True)
class Plan:
    """Kế hoạch chi tiêu mỗi ngày theo nền tảng, áp dụng từ tháng `since`."""
    since: str
    daily: dict[str, float]
    notes: dict[str, str] = field(default_factory=dict)
    tiktok: Optional[float] = None

    def for_month(self, month: str) -> dict[str, float]:
        return self.daily if month >= self.since else {}


@dataclass(frozen=True)
class AdsConfig:
    scope: str
    tabs: dict[str, str]                                   # tab -> tên page
    thresholds_tab: str
    thresholds_brand: str
    columns: dict[str, tuple[str, ...]]
    separator: str
    date_part: int
    type_part: int
    post_part: int
    ad_types: dict[str, AdType]
    pages: dict[str, Page]
    groups: tuple[ContentGroup, ...]
    other_group: str
    thresholds: dict[str, dict[str, Range]]               # platform -> chỉ số -> (thấp, cao); dự phòng
    monthly_kpi: dict[str, MonthKpi] = field(default_factory=dict)
    revenue_sources: dict[str, dict[str, float]] = field(default_factory=dict)   # tháng -> nguồn -> KPI
    # Riêng các nhãn NYNA House (UCAV, MupiLand); ads coffee để mặc định.
    brand_name: str = "Coffee"
    source_note: str = ""
    revenue_from_purchases: bool = False
    follow_tab: str = ""
    names: dict[str, str] = field(default_factory=dict)
    group_thresholds: dict[str, dict[str, OpenRange]] = field(default_factory=dict)
    frequency: Optional[Range] = None
    learning_days: int = 0
    plan: Optional[Plan] = None

    def month_kpi(self, month: str) -> Optional[MonthKpi]:
        return self.monthly_kpi.get(month)

    def group(self, name: str) -> Optional[ContentGroup]:
        return next((g for g in self.groups if g.name == name), None)


# ----------------------------------------------------------------------------- đọc / kiểm

def _str(raw, where: str, required: bool = True) -> str:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        if required:
            raise AdsConfigError(f"{where}: thiếu")
        return ""
    if not isinstance(raw, (str, int, float)) or isinstance(raw, bool):
        raise AdsConfigError(f"{where}: phải là chữ")
    return str(raw).strip()


def _num(raw, where: str) -> Optional[float]:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise AdsConfigError(f"{where}: phải là số hoặc null")
    if raw < 0:
        raise AdsConfigError(f"{where}: không được âm")
    return float(raw)


def _range(raw, where: str) -> Range:
    if (not isinstance(raw, (list, tuple)) or len(raw) != 2
            or any(isinstance(x, bool) or not isinstance(x, (int, float)) for x in raw) or raw[0] > raw[1]):
        raise AdsConfigError(f"{where}: phải là [thấp, cao]")
    return float(raw[0]), float(raw[1])


def _open_range(raw, where: str) -> OpenRange:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        raise AdsConfigError(f"{where}: phải là [thấp, cao]")
    lo, hi = _num(raw[0], where), _num(raw[1], where)
    if lo is not None and hi is not None and lo > hi:
        raise AdsConfigError(f"{where}: phải là [thấp, cao]")
    return lo, hi


def _table(raw, where: str) -> dict:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise AdsConfigError(f"{where}: phải là bảng")
    return raw


def _parse_plan(raw) -> Optional[Plan]:
    p = _table(raw, "plan")
    if not p:
        return None
    since = _str(p.get("from"), "plan.from")
    if not _MONTH_KEY.match(since):
        raise AdsConfigError('plan.from: dạng "YYYY-MM"')
    daily = {}
    for platform, v in _table(p.get("daily"), "plan.daily").items():
        if platform not in PLATFORMS:
            raise AdsConfigError(f"plan.daily.{platform}: Facebook hoặc Instagram")
        n = _num(v, f"plan.daily.{platform}")
        if n:
            daily[platform] = n
    notes = {str(k): _str(v, f"plan.notes.{k}") for k, v in _table(p.get("notes"), "plan.notes").items()}
    return Plan(since, daily, notes, _num(p.get("tiktok"), "plan.tiktok"))


def parse_ads_config(data) -> AdsConfig:
    """dict (từ YAML) -> AdsConfig. Sai -> AdsConfigError nêu rõ chỗ sai."""
    if not isinstance(data, dict):
        raise AdsConfigError("file rỗng hoặc không phải bảng YAML")
    src = data.get("source") or {}
    if not isinstance(src, dict):
        raise AdsConfigError("source: phải là bảng")
    tabs_raw = src.get("tabs") or {}
    if not isinstance(tabs_raw, dict) or not tabs_raw:
        raise AdsConfigError("source.tabs: cần ít nhất một tab (tab: tên page)")

    cols_raw = src.get("columns") or {}
    columns: dict[str, tuple[str, ...]] = {}
    for f in FIELDS:
        v = cols_raw.get(f) or []
        if isinstance(v, str):
            v = [v]
        if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
            raise AdsConfigError(f"source.columns.{f}: phải là danh sách tên cột")
        columns[f] = tuple(x.strip() for x in v)
    for f in REQUIRED_FIELDS:
        if not columns[f]:
            raise AdsConfigError(f"source.columns.{f}: bắt buộc")

    cn = data.get("campaign_name") or {}
    sep = _str(cn.get("separator", "|"), "campaign_name.separator")
    try:
        date_part = int(cn.get("date_part", 3))
        type_part, post_part = int(cn.get("type_part", 4)), int(cn.get("post_part", 5))
    except (TypeError, ValueError):
        raise AdsConfigError("campaign_name.date_part / type_part / post_part: phải là số")
    if date_part < 1 or type_part < 1 or post_part < 1:
        raise AdsConfigError("campaign_name.date_part / type_part / post_part: đếm từ 1")

    ad_types: dict[str, AdType] = {}
    for code, v in (data.get("ad_types") or {}).items():
        w = f"ad_types.{code}"
        if not isinstance(v, dict):
            raise AdsConfigError(f"{w}: phải là bảng")
        result = _str(v.get("result"), f"{w}.result")
        if result not in RESULT_FIELDS:
            raise AdsConfigError(f"{w}.result: một trong {', '.join(RESULT_FIELDS)}")
        ad_types[str(code)] = AdType(str(code), _str(v.get("label"), f"{w}.label"), result,
                                     _str(v.get("page"), f"{w}.page", required=False),
                                     _str(v.get("as"), f"{w}.as", required=False))
    if not ad_types:
        raise AdsConfigError("ad_types: cần ít nhất một loại")

    pages: dict[str, Page] = {}
    for i, p in enumerate(data.get("pages") or []):
        w = f"pages[{i + 1}]"
        if not isinstance(p, dict):
            raise AdsConfigError(f"{w}: phải là bảng")
        name = _str(p.get("name"), f"{w}.name")
        platform = _str(p.get("platform"), f"{w}.platform")
        if platform not in PLATFORMS:
            raise AdsConfigError(f"{w}.platform: Facebook hoặc Instagram")
        pages[name] = Page(name, _str(p.get("label"), f"{w}.label", required=False) or name, platform)
    tabs = {str(t): _str(pg, f"source.tabs.{t}") for t, pg in tabs_raw.items()}
    for t, pg in tabs.items():
        if pg not in pages:
            raise AdsConfigError(f"source.tabs.{t}: page '{pg}' chưa khai báo trong pages")

    for t in ad_types.values():
        if t.page and t.page not in pages:
            raise AdsConfigError(f"ad_types.{t.code}.page: page '{t.page}' chưa khai báo trong pages")
        if t.group_as and t.group_as not in ad_types:
            raise AdsConfigError(f"ad_types.{t.code}.as: loại '{t.group_as}' chưa khai báo")

    groups = []
    for i, g in enumerate(data.get("content_groups") or []):
        w = f"content_groups[{i + 1}]"
        if not isinstance(g, dict):
            raise AdsConfigError(f"{w}: phải là bảng")
        kws = g.get("keywords") or []
        if not isinstance(kws, list) or not all(isinstance(k, str) and k.strip() for k in kws):
            raise AdsConfigError(f"{w}.keywords: danh sách từ khoá")
        groups.append(ContentGroup(_str(g.get("name"), f"{w}.name"), tuple(k.strip() for k in kws),
                                   _str(g.get("revenue_source"), f"{w}.revenue_source", required=False),
                                   _str(g.get("kpi_source"), f"{w}.kpi_source", required=False)))

    thresholds: dict[str, dict[str, Range]] = {}
    for platform, metrics in (data.get("thresholds") or {}).items():
        if platform not in PLATFORMS or not isinstance(metrics, dict):
            raise AdsConfigError(f"thresholds.{platform}: nền tảng Facebook / Instagram, mỗi chỉ số [thấp, cao]")
        thresholds[platform] = {}
        for k, v in metrics.items():
            if k not in THRESHOLD_KEYS:
                raise AdsConfigError(f"thresholds.{platform}.{k}: chỉ số lạ (có: {', '.join(THRESHOLD_KEYS)})")
            thresholds[platform][k] = _range(v, f"thresholds.{platform}.{k}")

    monthly: dict[str, MonthKpi] = {}
    for month, v in (data.get("monthly_kpi") or {}).items():
        month = str(month)
        w = f"monthly_kpi.{month}"
        if not _MONTH_KEY.match(month) or not isinstance(v, dict):
            raise AdsConfigError(f"{w}: khoá dạng \"YYYY-MM\", giá trị là bảng")
        rev = _num(v.get("revenue_kpi"), f"{w}.revenue_kpi")
        ratio = _num(v.get("ads_to_revenue"), f"{w}.ads_to_revenue")
        if ratio is not None and ratio >= 1:
            raise AdsConfigError(f"{w}.ads_to_revenue: viết dạng tỉ lệ (0.0226 = 2,26%)")
        budget = _num(v.get("ads_budget"), f"{w}.ads_budget")
        if budget is None and rev is not None and ratio is not None:
            budget = float(round(rev * ratio))
        monthly[month] = MonthKpi(rev, ratio, budget, _str(v.get("status"), f"{w}.status", required=False),
                                  _str(v.get("note"), f"{w}.note", required=False))

    sources: dict[str, dict[str, float]] = {}
    for month, items in (data.get("revenue_sources") or {}).items():
        month = str(month)
        if not _MONTH_KEY.match(month) or not isinstance(items, list):
            raise AdsConfigError(f"revenue_sources.{month}: khoá \"YYYY-MM\", giá trị là danh sách")
        sources[month] = {}
        for i, it in enumerate(items):
            w = f"revenue_sources.{month}[{i + 1}]"
            if not isinstance(it, dict):
                raise AdsConfigError(f"{w}: phải là bảng")
            kpi = _num(it.get("kpi"), f"{w}.kpi")
            if kpi is not None:
                sources[month][_str(it.get("name"), f"{w}.name")] = kpi

    group_th = {str(g): {str(k): _open_range(v, f"group_thresholds.{g}.{k}")
                         for k, v in _table(m, f"group_thresholds.{g}").items()}
                for g, m in _table(data.get("group_thresholds"), "group_thresholds").items()}
    for g, m in group_th.items():
        if g not in {x.name for x in groups} or any(k not in THRESHOLD_KEYS for k in m):
            raise AdsConfigError(f"group_thresholds.{g}: nhóm hoặc chỉ số chưa khai báo")
    learning = _num(data.get("learning_days"), "learning_days") or 0
    brand = _table(data.get("brand"), "brand")
    freq = data.get("frequency")

    return AdsConfig(
        scope=_str(src.get("scope", "ads"), "source.scope"), tabs=tabs,
        thresholds_tab=_str(src.get("thresholds_tab"), "source.thresholds_tab", required=False),
        thresholds_brand=_str(src.get("thresholds_brand", "COFFEE"), "source.thresholds_brand"),
        columns=columns, separator=sep, date_part=date_part, type_part=type_part, post_part=post_part, ad_types=ad_types, pages=pages,
        groups=tuple(groups), other_group=_str(data.get("other_group", "Khác"), "other_group"),
        thresholds=thresholds, monthly_kpi=monthly, revenue_sources=sources,
        brand_name=_str(brand.get("name", "Coffee"), "brand.name"),
        source_note=_str(brand.get("source_note"), "brand.source_note", required=False),
        revenue_from_purchases=brand.get("revenue_from_purchases") is True,
        follow_tab=_str(src.get("follow_tab"), "source.follow_tab", required=False),
        names={str(k): _str(v, f"names.{k}") for k, v in _table(data.get("names"), "names").items()},
        group_thresholds=group_th, frequency=None if freq is None else _range(freq, "frequency"),
        learning_days=int(learning), plan=_parse_plan(data.get("plan")),
    )


_lock = threading.Lock()
_cache: dict[str, dict] = {}


def load_ads_config(path: Optional[Path] = None, *, brand: str = "coffee") -> AdsConfig:
    """Cấu hình hiện hành của một nhãn (nạp lại khi file đổi). Lần đầu đọc lỗi -> AdsConfigError."""
    if path is None and brand not in BRAND_PATHS:
        raise AdsConfigError(f"nhãn ads lạ '{brand}' (có: {', '.join(BRAND_PATHS)})")
    p = Path(path) if path else BRAND_PATHS[brand]
    with _lock:
        hit = _cache.get(brand) if path is None else None
        try:
            mtime = p.stat().st_mtime
        except OSError as e:
            if hit:
                return hit["cfg"]
            raise AdsConfigError(f"không đọc được {p}: {e}") from e
        if hit and hit["mtime"] == mtime:
            return hit["cfg"]
        try:
            cfg = parse_ads_config(yaml.safe_load(p.read_text(encoding="utf-8")))
        except (yaml.YAMLError, AdsConfigError, OSError) as e:
            if hit:
                log.warning("%s lỗi, giữ bản đã nạp trước: %s", p, e)
                return hit["cfg"]
            raise AdsConfigError(f"{p}: {e}") from e
        if path is None:
            _cache[brand] = {"mtime": mtime, "cfg": cfg}
        return cfg
