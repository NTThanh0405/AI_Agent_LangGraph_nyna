# tests/test_ads.py
# Chi phí & hiệu quả Meta Ads (khối ads): cấu hình config/ads_report.yaml thật, đọc tab báo cáo Adsplus (các chỗ ghi
# không đều của sheet thật), chỉ số + cảnh báo đối chiếu số mẫu ngày 07/12/2026 trong file Excel của Marketing,
# báo cáo chữ của tool ads_performance, dashboard chi_phi_ads và đường tắt / node dashboard. Không gọi Google / DB.

import asyncio
import json
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path

import pytest
from langchain_core.messages import HumanMessage

from app.agent.contracts import ADS_PAGE, READY_TOOLS, AnalysisBrief
from app.agent.nodes import analyst
from app.agent.nodes import dashboard as N
from app.agent.nodes import router_rules as R
from app.agent.prompts import load_prompt
from app.agent.tools import ads_dashboard as AD
from app.agent.tools import ads_match
from app.agent.tools import ads_metrics as M
from app.agent.tools import ads_tools as AT
from app.agent.tools import dashboard_tools as T
from app.agent.tools.ads_config import AdsConfigError, load_ads_config, parse_ads_config
from app.agent.tools.ads_data import AdRow, AdsData, classify_campaign, content_group, parse_report_tab, parse_thresholds
from app.agent.tools.ads_template import render_ads_html
from app.db.guard import check_template

TODAY = date(2026, 12, 16)


@pytest.fixture(scope="module")
def cfg():
    return load_ads_config(Path("config/ads_report.yaml"))


# ----------------------------------------------------------------------------- cấu hình

def test_real_config_loads(cfg):
    assert set(cfg.tabs) == {"ads_hn", "ads_sg", "ads_ig"} and cfg.thresholds_tab == "ads_nguong"
    assert set(cfg.ad_types) >= {"TT", "Mess", "IG"}
    k = cfg.month_kpi("2026-12")
    assert k.ads_budget == 57_098_900  # KPI doanh thu × 2,26%, khớp file Excel
    assert cfg.thresholds["Facebook"]["cost_per_message"] == (20000.0, 40000.0)


def test_config_errors_are_explicit():
    with pytest.raises(AdsConfigError, match="source.tabs"):
        parse_ads_config({"source": {}})
    base = {"source": {"tabs": {"t": "P"}, "columns": {"ngay": ["Day"], "chien_dich": ["Campaign"],
                                                        "chi_tieu": ["Spend"]}},
            "ad_types": {"TT": {"label": "Tương tác", "result": "tuong_tac"}},
            "pages": [{"name": "P", "platform": "Facebook"}]}
    assert parse_ads_config(base).tabs == {"t": "P"}
    with pytest.raises(AdsConfigError, match="ads_to_revenue"):
        parse_ads_config({**base, "monthly_kpi": {"2026-12": {"ads_to_revenue": 2.26}}})
    with pytest.raises(AdsConfigError, match="platform"):
        parse_ads_config({**base, "pages": [{"name": "P", "platform": "TikTok"}]})


# ----------------------------------------------------------------------------- phân loại

def test_classify_and_group(cfg):
    assert classify_campaign("Adsplus | Fresh Coffee Beans | 0412 | Mess | Workshop - Set ẩn", cfg) == \
        ("Mess", "Workshop - Set ẩn")
    assert classify_campaign("Tên lạ", cfg) == ("", "Tên lạ")
    assert content_group("𝐈𝐭'𝐬 𝐭𝐢𝐦𝐞𝐞𝐞 ✨🎄", cfg) == "Mùa & ưu đãi"   # chữ đậm toán học
    assert content_group("It’s timeee", cfg) == "Mùa & ưu đãi"          # nháy cong
    assert content_group("NYNA NGUYỄN KHẮC CẦN", cfg) == "Chi nhánh"
    assert content_group("Workshop - 📩 Inbox NYNA", cfg) == "Workshop"
    assert content_group("bài gì đó", cfg) == cfg.other_group


# ----------------------------------------------------------------------------- tab báo cáo

HDR_VN = ["Tổng chi tiêu theo ngày", "Ngày", "Tên chiến dịch", "Ngân sách chi tiêu", "Lượt hiển thị", "Tiếp cận",
          "Lượt click", "Lượt tương tác", "Tin nhắn"]
HDR_EN = ["", "Day", "Campaign Name", "Amount Spent", "Impressions", "Reach", "Clicks (All)", "Post Engagement",
          "Messaging Conversations Started"]


def camp(t, post):
    return f"Adsplus | Fresh Coffee Beans | 0112 | {t} | {post}"


def test_parse_dates_years_and_duplicates(cfg):
    rows = [
        ["Tổng", "", "", "999"],
        HDR_VN, HDR_EN,
        ["1.000", "30/12", camp("TT", "NYNA Minh Khai"), "1.000", "100", "90", "5", "10", "0"],
        ["2.000", "31/12", camp("TT", "NYNA Minh Khai"), "2.000", "100", "90", "5", "10", "0"],
        ["3.000", "31/12", camp("Mess", "Mua cà phê chai"), "3.000", "100", "90", "5", "1", "2"],   # trùng ngày, ô A có số
        ["", "01/01", camp("TT", "NYNA Minh Khai"), "4.000", "100", "90", "5", "10", "0"],
        ["", "01/01", camp("Mess", "Mua cà phê chai"), "5.000", "100", "90", "5", "10", "1"],      # ngày lặp mỗi dòng
        HDR_EN,                                                                                     # tiêu đề giữa sheet
        ["", "02/01", camp("TT", "NYNA Minh Khai"), "6.000", "100", "90", "5", "10", "0"],
    ]
    out, warns = parse_report_tab(rows, page="AVENTURE EVERYDAY", tab="ads_hn", cfg=cfg, today=date(2027, 1, 5))
    days = [(r.ngay, r.spend) for r in out]
    assert days == [(date(2026, 12, 30), 1000), (date(2026, 12, 31), 2000), (date(2027, 1, 1), 3000),
                    (date(2027, 1, 1), 4000), (date(2027, 1, 1), 5000), (date(2027, 1, 2), 6000)]
    assert any("31/12 ghi trùng" in w for w in warns)
    assert out[2].ad_type == "Mess" and out[2].group == "Sản phẩm" and out[2].messages == 2


def test_parse_english_header_wins_and_estimated_clicks(cfg):
    # Tab IG: tiêu đề tiếng Việt lệch cột; tiêu đề tiếng Anh ở dòng dưới mới đúng
    ig = [["Ngày", "Tên chiến dịch", "Ngân sách chi tiêu", "Lượt click"],
          ["Day", "Campaign Name", "Amount Spent", "Impressions", "Clicks (All)", "CPC (All)",
           "Instagram Profile Visits"],
          ["07/12", camp("IG", "Đã tìm ra quán cà phê"), "80.873", "3.490", "31", "2.609", "2"]]
    out, _ = parse_report_tab(ig, page="IG COFFEE", tab="ads_ig", cfg=cfg, today=TODAY)
    assert out[0].clicks == 31 and out[0].ig_visits == 2 and not out[0].clicks_estimated
    # Tab SG: không có cột click, chỉ CPC -> click = chi tiêu ÷ CPC, đánh dấu ước tính
    sg = [["Day", "Campaign Name", "Amount Spent", "Impressions", "CPC (All)"],
          ["07/12", camp("TT", "NYNA x"), "10.000", "500", "500"]]
    out, _ = parse_report_tab(sg, page="SÀI GÒN", tab="ads_sg", cfg=cfg, today=TODAY)
    assert out[0].clicks == 20 and out[0].clicks_estimated and out[0].ig_visits is None


def test_parse_skips_future_and_rows_before_header(cfg):
    rows = [["x", "07/12", camp("TT", "a"), "1"], HDR_EN,
            ["", "17/12", camp("TT", "a"), "1.000"], ["", "16/12", camp("TT", "a"), "2.000"]]
    out, warns = parse_report_tab(rows, page="P", tab="t", cfg=cfg, today=TODAY)
    # dòng trước tiêu đề bị bỏ; 17/12 cùng tháng với ngày cuối (16/12) nên hiểu là 2026 -> sau hôm nay -> bỏ, báo lại
    assert [r.ngay for r in out] == [date(2026, 12, 16)]
    assert any("17/12/2026 ở tương lai" in w for w in warns)


def test_parse_thresholds():
    rows = [["Ước lượng kết quả tối ưu"], ["", "", "TRAVEL", "COFFEE", "", "UCAV"],
            ["", "Chỉ số", "Facebook", "Facebook", "Instagram", "Facebook"],
            ["", "CPM", "1 - 2", "20.000 - 35.000", "20.000 - 35.000", "x"],
            ["", "CTR", "", "2 - 6%", "1,5 - 3%", ""],
            ["", "Giá Tin nhắn", "", "20.000 - 40.000", "-", ""],
            ["", "Chi phí trên mỗi lượt truy cập trang cá nhân Instagram", "", "-", "800 - 1.500", ""]]
    th = parse_thresholds(rows, "COFFEE")
    assert th == {"Facebook": {"cpm": (20000, 35000), "ctr": (2, 6), "cost_per_message": (20000, 40000)},
                  "Instagram": {"cpm": (20000, 35000), "ctr": (1.5, 3), "cost_per_ig_visit": (800, 1500)}}
    assert parse_thresholds(rows, "KHONGCO") == {}


# ----------------------------------------------------------------------------- chỉ số: số mẫu 07/12 trong Excel

MOCK = [('Workshop - Set ẩn', 'Mess', 210787, 747, 1043, 22, 4, 48),
        ('NYNA Nguyên Hồng', 'TT', 72221, 4276, 4556, 69, 0, 153),
        ('Ưu đãi 139k/chai Pù Luông', 'Mess', 156068, 1071, 1332, 236, 5, 45),
        ('HỌC CÓ HỘI, LÀM CÓ ĐỘI', 'TT', 109931, 2996, 3498, 104, 0, 168),
        ('NYNA Minh Khai', 'TT', 100552, 5808, 6254, 106, 0, 200),
        ('NYNA Nguyễn Khắc Cần', 'TT', 85815, 5006, 5493, 127, 1, 255),
        ('Mùa đông này', 'TT', 96207, 3816, 4434, 103, 0, 171),
        ('Mua cà phê chai', 'Mess', 157590, 2260, 2533, 26, 3, 36),
        ('Đặt phòng private boardgame', 'Mess', 38637, 413, 496, 103, 1, 14),
        ('Mua cà phê chai', 'TT', 54932, 5323, 5725, 549, 0, 650),
        ('Đặt phòng private boardgame', 'TT', 59209, 2057, 2057, 1681, 0, 22),
        ('NYNA Trần Hưng Đạo', 'TT', 109090, 5762, 6209, 114, 0, 184),
        ('HÓA ĐƠN 349K', 'TT', 9006, 378, 382, 7, 0, 11),
        ('Đã tìm ra quán cà phê', 'IG', 80873, 3123, 3490, 159, 0, 31),
        ('Combo SIÊU NHẸ VÍ', 'Mess', 0, 0, 0, 0, 2, 0),
        ('TỔ HỢP CAFE x GIẢI TRÍ', 'TT', 75846, 4496, 4690, 99, 1, 185),
        ('NYNA Nguyễn Trãi', 'TT', 106073, 4472, 5257, 82, 0, 120),
        ('It’s timeee 🎄', 'TT', 97635, 4132, 4352, 136, 0, 219),
        ('Đã tìm ra góc check-in', 'IG', 76980, 2161, 2306, 427, 0, 77),
        ('Workshop - Inbox NYNA', 'Mess', 65233, 285, 396, 70, 1, 17),
        ('Workshop - Inbox NYNA', 'TT', 54783, 2204, 2204, 1759, 0, 18),
        ('NGÀY LÀM - ĐÊM CHƠI', 'TT', 105331, 3335, 3490, 115, 0, 199)]


def mock_rows(cfg, day=date(2026, 12, 7)):
    return [AdRow(day, "IG COFFEE" if t == "IG" else "AVENTURE EVERYDAY", n, t, n, content_group(n, cfg),
                  s, i, r, c, e, m) for n, t, s, r, i, e, m, c in MOCK]


def test_totals_match_excel(cfg):
    a = M.Agg.of(mock_rows(cfg))
    assert a.spend == 1_922_799 and a.impressions == 70_197 and a.clicks == 2_823
    assert round(a.cpm) == 27_391 and round(a.ctr, 2) == 4.02 and round(a.cpc) == 681


def test_alert_order_matches_excel(cfg):
    al = M.alerts(mock_rows(cfg), cfg, cfg.thresholds)
    assert [(x.post, x.ad_type) for x in al] == [
        ("Workshop - Inbox NYNA", "Mess"), ("Workshop - Set ẩn", "Mess"), ("Mua cà phê chai", "Mess"),
        ("Đã tìm ra quán cà phê", "IG"), ("NYNA Nguyễn Trãi", "TT"), ("HÓA ĐƠN 349K", "TT")]
    assert al[0].why == "giá tin nhắn 65.233đ" and al[3].why == "CPC 2.609đ"


def test_zero_result_spend_is_alert(cfg):
    r = AdRow(date(2026, 12, 7), "AVENTURE EVERYDAY", "x", "Mess", "Bài A", "Khác", spend=50000, impressions=10)
    al = M.alerts([r], cfg, cfg.thresholds)
    assert al[0].why == "0 tin nhắn" and al[0].ratio == M.INF


def test_judge():
    assert M.judge(50, (20, 40)) == "bad" and M.judge(10, (20, 40)) == "good" and M.judge(30, (20, 40)) == "ok"
    assert M.judge(1, (2, 6), higher_is_better=True) == "bad" and M.judge(None, (1, 2)) == "na"


def test_month_progress_matches_excel(cfg):
    daily = [2161595, 1822842, 1731660, 1667740, 1598599, 2113221, 1922799]
    rows = [AdRow(date(2026, 12, i + 1), "AVENTURE EVERYDAY", "x", "TT", "x", "Khác", spend=v)
            for i, v in enumerate(daily)]
    mp = M.month_progress(rows, date(2026, 12, 7), cfg)
    assert mp.spend == 13_018_456 and round(mp.per_day) == 1_859_779 and mp.plan_per_day == 1_841_900
    assert round(mp.budget_pct * 100, 1) == 22.8 and mp.ads_to_revenue is None


# ----------------------------------------------------------------------------- báo cáo chữ + dashboard

def ctx_for(cfg, revenue=None):
    rows = mock_rows(cfg) + [AdRow(date(2026, 12, 6), "AVENTURE EVERYDAY", "x", "TT", "NYNA Minh Khai", "Chi nhánh",
                                   spend=2_113_221, impressions=80000, clicks=2000, engagement=6700, messages=16)]
    data = AdsData(rows=sorted(rows, key=lambda r: r.ngay), thresholds=cfg.thresholds, thresholds_source="config",
                   read_at=datetime(2026, 12, 8, 7, 0), warnings=["tab ads_sg dòng 287: ngày 20/07 ghi trùng"])
    return AT.AdsContext(cfg, data, revenue or {}, "" if revenue else "không có quyền xem doanh thu",
                         date(2026, 12, 7) if revenue else None)


def test_report_text_day(cfg):
    text = AT.build_report_text(ctx_for(cfg, {"2026-12": 560_000_000}), date(2026, 12, 7), date(2026, 12, 7))
    assert "NGÀY 07/12/2026 (so với 06/12/2026)" in text
    assert "Chi tiêu: 1.922.799đ (▼ 9,0% so với hôm trước)" in text
    assert "CPM 27.391đ (Đạt" in text and "CHƯA gồm phí dịch vụ Adsplus 15% và VAT 8%" in text
    assert "Cảnh báo ngày 07/12/2026 (6 chiến dịch" in text
    assert "Ngân sách ads tháng 57.098.900đ" in text and "Ads / Doanh thu" in text
    assert "Lưu ý dữ liệu sheet" in text


def test_report_text_period_clipped_and_no_revenue(cfg):
    text = AT.build_report_text(ctx_for(cfg), date(2026, 12, 1), date(2026, 12, 31), asked_period="tháng này")
    assert "chỉ tính đến 07/12/2026" in text and "KỲ 01/12/2026–07/12/2026" in text
    assert "không có quyền xem doanh thu" in text
    empty = AT.build_report_text(ctx_for(cfg), date(2027, 1, 1), date(2027, 1, 5))
    assert "Không có số liệu ads trong kỳ hỏi" in empty


def test_default_day_skips_partial_today(cfg):
    data = ctx_for(cfg).data
    assert AT.default_day(data, date(2026, 12, 7)) == date(2026, 12, 6)   # 07/12 đang chạy dở
    assert AT.default_day(data, date(2026, 12, 8)) == date(2026, 12, 7)
    text = AT.build_report_text(ctx_for(cfg), date(2026, 12, 7), date(2026, 12, 7), today=date(2026, 12, 7))
    assert "chưa đủ ngày" in text


def test_revenue_only_paired_with_same_period(cfg):
    ctx = ctx_for(cfg, {"2026-11": 2_185_000_000, "2026-12": 560_000_000})   # doanh thu lũy kế tới 07/12
    assert ctx.revenue_for(date(2026, 12, 7)) == 560_000_000
    assert ctx.revenue_for(date(2026, 12, 6)) is None                       # lệch kỳ: không ghép
    assert ctx.revenue_for(date(2026, 11, 30)) == 2_185_000_000             # tháng trước trọn vẹn
    assert ctx.revenue_for(date(2026, 11, 20)) is None
    text = AT.build_report_text(ctx, date(2026, 12, 6), date(2026, 12, 6))
    assert "không ghép với kỳ này" in text


def test_tool_denied_without_scope(monkeypatch):
    async def deny(**kw):
        raise AT.AdsAccessDenied("Người hỏi không có quyền xem khối ads (chi phí quảng cáo).")
    monkeypatch.setattr(AT, "load_ads_context", deny)
    out = asyncio.run(AT.ads_performance.ainvoke({}, {"configurable": {"user_role": "staff", "user_id": "9"}}))
    assert "không có quyền xem khối ads" in out


def test_revenue_sql_passes_guard():
    sql = Path("app/agent/queries/ads_revenue_by_month.sql").read_text(encoding="utf-8")
    checked = check_template(sql, {"start", "end_exclusive"})
    assert "dwh.fact_sales" in checked.tables


def test_payload_and_html_escape(cfg):
    ctx = ctx_for(cfg, {"2026-11": 2_185_000_000, "2026-12": 560_000_000})
    ctx.data.rows.append(AdRow(date(2026, 12, 7), "AVENTURE EVERYDAY", "x", "TT", "</script><b>x", "Khác",
                               spend=1000, impressions=10))
    p = AD.build_payload(ctx, date(2026, 12, 7), generated="g", expires="e")
    assert p["days"] == ["2026-12-06", "2026-12-07"] and p["month"]["days_in_month"] == 31
    assert p["kpi"]["budget"] == 57_098_900 and p["months"][-1]["current"]
    assert {pg["name"] for pg in p["pages"]} >= {"AVENTURE EVERYDAY", "SÀI GÒN", "IG COFFEE"}
    assert not any(r[5] == 0 and r[6] == 0 and r[9] == 0 and r[10] == 0 for r in p["rows"])
    html = render_ads_html(p)
    assert "</script><b>" not in html and html.count("</script>") == 2
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    assert json.loads(data)["as_of"] == "2026-12-07"


@pytest.mark.skipif(shutil.which("node") is None, reason="máy không có node")
def test_dashboard_js_syntax(cfg, tmp_path):
    html = render_ads_html(AD.build_payload(ctx_for(cfg), date(2026, 12, 7)))
    js = html.split("<script>")[1].split("</script>")[0]
    f = tmp_path / "a.js"
    f.write_text(js, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def test_campaign_date_code_splits_and_labels(cfg):
    rows = [HDR_EN,
            ["", "07/12", "Adsplus | P | 30.11 | TT | NYNA NGUYỄN TRÃI", "90.000", "100", "90", "5", "0", "0"],
            ["", "07/12", "Adsplus | P | 5.12 | TT | NYNA NGUYỄN TRÃI", "80.000", "100", "90", "5", "0", "0"],
            ["", "07/12", "Tên lạ", "1.000", "100", "90", "5", "1", "0"]]
    out, _ = parse_report_tab(rows, page="AVENTURE EVERYDAY", tab="ads_hn", cfg=cfg, today=TODAY)
    assert [r.date_code for r in out] == ["30.11", "5.12", ""]
    al = M.alerts(out[:2], cfg, cfg.thresholds)
    assert [M.dated(a.date_code, a.post) for a in al] == ["30.11 | NYNA NGUYỄN TRÃI", "5.12 | NYNA NGUYỄN TRÃI"]
    ctx = ctx_for(cfg)
    ctx.data.rows.extend(out[:2])
    packed = AD.build_payload(ctx, date(2026, 12, 7))["rows"]
    assert {"30.11", "5.12"} <= {r[13] for r in packed}


_DOM_STUB = """
const EL = {};
const mk = () => ({innerHTML: '', textContent: '', hidden: false, querySelectorAll: () => [], querySelector: () => null});
globalThis.document = {getElementById: id => EL[id] || (EL[id] = Object.assign(mk(), id === 'data' ? {textContent: DATA} : {})),
  querySelectorAll: () => []};
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="máy không có node")
def test_dashboard_js_renders_filter_and_labels(cfg, tmp_path):
    ctx = ctx_for(cfg)
    ctx.data.rows.append(AdRow(date(2026, 12, 7), "AVENTURE EVERYDAY", "x", "TT", "NYNA NGUYỄN TRÃI", "Chi nhánh",
                               spend=90000, impressions=100, date_code="30.11"))
    html = render_ads_html(AD.build_payload(ctx, date(2026, 12, 7)))
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.S).group(1)
    js = html.split("<script>")[1].split("</script>")[0]
    probe = """
const whole = EL.p0.innerHTML, daily = EL.p1.innerHTML;
ST0.from = '2026-12-02'; ST0.to = '2026-12-06'; draw0();
console.log(JSON.stringify({whole, daily, part: EL.p0.innerHTML}));
"""
    f = tmp_path / "r.js"
    f.write_text(f"const DATA = {json.dumps(data)};{_DOM_STUB}{js}{probe}", encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert "30.11 | TT | NYNA NGUYỄN TRÃI" in out["daily"]
    assert "Ngân sách đã chi tiêu" in out["whole"] and "Ngân sách còn lại" in out["whole"]
    assert "Từ ngày" in out["whole"] and "<b>7 ngày</b>" in out["whole"]
    # 02–05/12 không có dòng số liệu nhưng vẫn đếm theo ngày lịch
    assert "<b>5 ngày</b>" in out["part"] and "Chi phí ads trong kỳ" in out["part"]
    assert "Ngân sách còn lại" not in out["part"]


# ----------------------------------------------------------------------------- pipeline

def test_ready_tool_and_page_allowed():
    assert "ads_performance" in READY_TOOLS
    b = AnalysisBrief(question="q", intent="dashboard", dashboard_pages=["chi_phi_ads", "khong_co"])
    assert b.dashboard_pages == [ADS_PAGE]


@pytest.mark.parametrize("text", ["dashboard ads", "Dashboard chi phí ads tháng trước", "xem dashboard quảng cáo",
                                  "dashboard chi phí quảng cáo meta"])
def test_router_shortcut_ads(text):
    assert R.match_rule(text) == "dashboard"
    brief = R.dashboard_brief(text)
    assert brief["dashboard_pages"] == [ADS_PAGE] and brief["ads_brands"] == []   # chưa nói nhãn: node sẽ hỏi lại


def test_router_shortcut_overview_unchanged():
    assert R.dashboard_brief("dashboard tháng này")["dashboard_pages"] == ["tong_quan"]


def test_dashboard_node_builds_ads(monkeypatch):
    seen = {}

    async def fake_ads(end, *, user_id, role, brand):
        seen["ads"] = (end, user_id, role, brand)
        return T.PresetDashboard(True, url="https://x/a.html", title="Chi phí Ads", pages=("Chi phí Ads",),
                                 d_from=date(2026, 12, 1), d_to=date(2026, 12, 7), ttl_hours=24)

    async def fake_preset(pages, start, end, **kw):
        seen["preset"] = pages
        return T.PresetDashboard(True, url="https://x/b.html", pages=("Doanh thu",), d_from=date(2026, 12, 1),
                                 d_to=date(2026, 12, 7), p_from=date(2026, 11, 24), p_to=date(2026, 11, 30),
                                 ttl_hours=24)

    monkeypatch.setattr(N.A, "build_ads_dashboard", fake_ads)
    monkeypatch.setattr(N.T, "build_preset_dashboard", fake_preset)
    monkeypatch.setattr(N.T, "VN_TODAY", lambda: TODAY)
    state = {"brief": {"intent": "dashboard", "dashboard_pages": [ADS_PAGE], "ads_brands": ["coffee"]}}
    out = asyncio.run(N.dashboard_node(state, {"configurable": {"user_id": "7", "user_role": "boss"}}))
    assert seen == {"ads": (None, "7", "boss", "coffee")}
    assert "Chi phí Ads tháng 12/2026" in out["messages"][0].content and "https://x/a.html" in out["dashboard_notes"]

    state = {"brief": {"intent": "dashboard", "dashboard_pages": [ADS_PAGE, "tong_quan"], "ads_brands": ["coffee"],
                       "period_start": "2026-12-01", "period_end": "2026-12-07"}}
    out = asyncio.run(N.dashboard_node(state, {"configurable": {"user_id": "7", "user_role": "boss"}}))
    assert seen["ads"][0] == date(2026, 12, 7) and seen["preset"] == ["tong_quan"]
    assert "https://x/a.html" in out["dashboard_notes"] and "https://x/b.html" in out["dashboard_notes"]


def test_pages_catalog_lists_ads():
    assert "- Chi phí Ads" in N.pages_catalog()


# ----------------------------------------------------------------------------- nhận ra tên chiến dịch trong câu hỏi

def ad_row(day, post, spend):
    return AdRow(ngay=day, page="Fresh Coffee Beans", campaign=f"Adsplus | P | 23.11 | TT | {post}", ad_type="TT",
                 post=post, group="Khác", spend=spend, impressions=1000, clicks=10, engagement=100, date_code="23.11")


NAMES = ["Đặt phòng private boardgame", "Đặt phòng private", "NYNA MINH KHAI", "Đơn lớn khao lớn", "Mùa đông này",
         "Workshop - 📩 Inbox NYNA"]


@pytest.mark.parametrize("question, expected", [
    ('cho tôi dữ liệu danh mục Đặt phòng private boardgame theo ngày 21/12', ["Đặt phòng private boardgame"]),
    ("cho tôi số liệu đặt phòng private boardgame ngày 21/12", ["Đặt phòng private boardgame"]),
    ("bạn cho tôi xem danh mục workshop inbox nyna hôm qua", ["Workshop - 📩 Inbox NYNA"]),
    ("chiến dịch NYNA Minh Khai tuần này", ["NYNA MINH KHAI"]),
    ("doanh thu NYNA Minh Khai tuần này", []),            # hỏi bán hàng
    ("NYNA Minh Khai tuần này thế nào", []),              # tên ngắn, không nói gì tới ads
    ("cho tôi danh mục cà phê ngày 21/12", []),
])
def test_match_campaigns(question, expected):
    assert ads_match.match_campaigns(question, NAMES) == expected


def test_analyst_routes_campaign_question_to_ads(cfg, monkeypatch):
    rows = [ad_row(date(2026, 12, 21), "Đặt phòng private boardgame", 111015)]

    async def fake_context(*, brand="coffee", **kwargs):
        return AT.AdsContext(cfg, AdsData(rows if brand == "coffee" else [], {}, "config"))

    class Llm:
        def with_structured_output(self, schema):
            return self

        async def ainvoke(self, msgs):
            return analyst.AnalystOutput(question="x", intent="lookup", period_text="21/12/2026",
                                         filters={"món": "boardgame"}, clarify_question="Món nào?")

    monkeypatch.setattr(ads_match, "load_ads_context", fake_context)
    monkeypatch.setattr(analyst.C, "get_llm", lambda agent: Llm())
    state = {"messages": [HumanMessage(content="cho tôi dữ liệu danh mục Đặt phòng private boardgame ngày 21/12")]}
    brief = asyncio.run(analyst.analyst_node(state, {"configurable": {"user_role": "boss"}}))["brief"]
    assert brief["ready_tool"] == "ads_performance" and brief["clarify_question"] is None
    assert brief["filters"] == {"chiến dịch": "Đặt phòng private boardgame"} and brief["ads_brands"] == ["coffee"]
    assert brief["period_start"] == "2026-12-21"


def test_campaign_text_only_that_campaign(cfg):
    day = date(2026, 12, 21)
    ctx = AT.AdsContext(cfg, AdsData([ad_row(day, "Đặt phòng private boardgame", 111015),
                                      ad_row(day, "Đặt phòng private", 5000),
                                      ad_row(day, "Bài khác hẳn", 999000)], {}, "config"))
    text = AT.build_campaign_text(ctx, "đặt phòng private boardgame", day, day)
    assert "111.015" in text and "999.000" not in text and "5.000" not in text
    assert "không có số liệu" in AT.build_campaign_text(ctx, "Đặt phòng private boardgame", date(2026, 12, 1),
                                                          date(2026, 12, 1))
    assert "Tên gần giống" in AT.build_campaign_text(ctx, "phòng boardgame vip", day, day)


def test_analyst_prompt_asks_which_area_when_unclear():
    text = load_prompt("analyst")
    assert "thuộc mảng nào" in text and "coffee" in text and "NVL" in text and "ads" in text


ASK_ALL = "Bạn muốn xem ở mảng nào: bán hàng (coffee), kho NVL hay quảng cáo (ads)?"


@pytest.mark.parametrize("scopes, expected", [
    (["ads", "coffee", "nvl"], ASK_ALL),
    (["ads", "coffee"], "Bạn muốn xem ở mảng nào: bán hàng (coffee) hay quảng cáo (ads)?"),
    (["coffee"], None),          # còn một mảng: không hỏi
    ([], None),
    (None, ASK_ALL),             # không rõ quyền (eval / test): giữ nguyên
])
def test_clarify_never_offers_forbidden_area(scopes, expected):
    brief = AnalysisBrief(question="x", clarify_question=ASK_ALL)
    assert analyst.limit_clarify(brief, scopes).clarify_question == expected


def test_unrelated_clarify_question_is_kept():
    brief = AnalysisBrief(question="x", clarify_question="Bạn muốn xem cửa hàng nào?")
    assert analyst.limit_clarify(brief, ["coffee"]).clarify_question == "Bạn muốn xem cửa hàng nào?"


PARTIAL = ["Đặt phòng private boardgame", "Đặt phòng private", "Mua cà phê chai", "Cà phê chai Pù Luông",
           "Tranh thủ cuối tuần", "XÔM TỤ BOARDGAME"]


@pytest.mark.parametrize("question, expected", [
    ("private boardgame", (["Đặt phòng private boardgame"], False)),
    ("cho tôi dữ liệu private boardgame ngày 21/12", (["Đặt phòng private boardgame"], False)),
    ("đặt phòng private hôm qua", (["Đặt phòng private"], False)),          # trùng hẳn tên
    ("cho tôi số liệu cà phê chai", (["Cà phê chai Pù Luông", "Mua cà phê chai"], True)),
    ("boardgame ngày 21/12", ([], False)),                                  # một chữ: quá chung
    ("doanh thu private boardgame", ([], False)),
    ("cuối tuần này thế nào", ([], False)),
])
def test_partial_campaigns(question, expected):
    assert ads_match.partial_campaigns(question, PARTIAL) == expected


def test_analyst_lists_campaigns_when_partial_name_is_ambiguous(cfg, monkeypatch):
    rows = [ad_row(date(2026, 12, 20), "Mua cà phê chai", 1), ad_row(date(2026, 12, 21), "Cà phê chai Pù Luông", 1)]

    async def fake_context(**kwargs):
        return AT.AdsContext(cfg, AdsData(rows, {}, "config"))

    class Llm:
        def with_structured_output(self, schema):
            return self

        async def ainvoke(self, msgs):
            return analyst.AnalystOutput(question="x")

    monkeypatch.setattr(ads_match, "load_ads_context", fake_context)
    monkeypatch.setattr(analyst.C, "get_llm", lambda agent: Llm())
    state = {"messages": [HumanMessage(content="cho tôi số liệu cà phê chai")]}
    brief = asyncio.run(analyst.analyst_node(state, {"configurable": {"user_scopes": ["ads"]}}))["brief"]
    assert "- Cà phê chai Pù Luông\n- Mua cà phê chai" in brief["clarify_question"]
    assert "bán hàng" not in brief["clarify_question"]
