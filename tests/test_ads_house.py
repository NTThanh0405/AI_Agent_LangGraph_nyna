# Ads UCAV / MupiLand: nhận nhãn + hỏi lại, cấu hình, payload, báo cáo chữ, JS dashboard chạy bằng node.
import asyncio
import re
import shutil
import subprocess
from datetime import date, timedelta

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent import ads_brand as B
from app.agent.contracts import ADS_PAGE, AnalysisBrief
from app.agent.nodes import analyst, dashboard as N, router_rules as R, supervisor as S
from app.agent.tools import ads_match, ads_tools as AT
from app.agent.tools.ads_config import load_ads_config
from app.agent.tools.ads_data import AdRow, AdsData
from app.agent.tools.ads_house import build_house_payload, build_house_text
from app.agent.tools.ads_house_template import render_house_html

DAY = date(2026, 12, 23)
BOSS = {"configurable": {"user_id": "7", "user_role": "boss"}}
H, A = HumanMessage, AIMessage


# ------------------------------------------------------------------ nhãn và câu hỏi lại

@pytest.mark.parametrize("texts, expected", [
    (["ads ucav hôm qua"], ["ucav"]),
    (["quảng cáo MupiLand tuần này"], ["mupi"]),
    (["so sánh ads coffee với ads ucav"], ["coffee", "ucav"]),
    (["chi phí ads hôm qua"], []),
    (["số liệu ads cả ba bên"], ["coffee", "ucav", "mupi"]),
    (["ads ucav hôm qua", "Chi tiêu ads ucav: 1tr", "còn hôm kia thì sao?"], ["ucav"]),
    (["ads ucav hôm qua", "Chi tiêu ads ucav: 1tr", "ads tháng này thế nào?"], []),   # nhắc ads mà không nêu nhãn
    (["ads tháng này", B.ASK_BRAND, "cả ba"], ["coffee", "ucav", "mupi"]),
])
def test_resolve_brands(texts, expected):
    msgs = [(H if i % 2 == 0 else A)(content=t) for i, t in enumerate(texts)]
    assert B.resolve_brands(texts[-1], msgs) == expected


@pytest.mark.parametrize("text, brands", [
    ("dashboard ads ucav", ["ucav"]), ("cho tôi dashboard ads mupi tháng này", ["mupi"]),
    ("dashboard ads coffee và ucav", ["coffee", "ucav"]), ("xem dashboard quảng cáo mupi land", ["mupi"]),
])
def test_router_takes_brand(text, brands):
    assert R.match_rule(text) == "dashboard"
    brief = R.dashboard_brief(text)
    assert brief["dashboard_pages"] == [ADS_PAGE] and brief["ads_brands"] == brands


def step(messages, scopes=("ads", "coffee"), **state):
    cfg = {"configurable": {**BOSS["configurable"], "user_scopes": list(scopes)}}
    return asyncio.run(S.supervisor_node({"messages": messages, **state}, cfg))


def test_bare_brand_asks_dashboard_or_numbers():
    out = step([H(content="ads ucav")])
    ask = out["messages"][0].content
    assert out["next_agent"] == S.END_MARK and "dashboard hay số liệu" in ask and "ads ucav" in ask
    out = step([H(content="ads ucav"), A(content=ask), H(content="dashboard tháng này")], clarify_asked=True)
    assert out["next_agent"] == "dashboard" and out["brief"]["ads_brands"] == ["ucav"] and out["brief"]["period_start"]
    talk = [H(content="ads ucav"), A(content=ask), H(content="số liệu")]
    assert B.resolve_brands("số liệu", talk) == ["ucav"]
    assert step([H(content="ads ucav")], scopes=["coffee"])["next_agent"] == "analyst"   # không có quyền: không gợi ý


def test_reply_to_brand_question_builds_dashboard():
    for reply, brands in (("ucav", ["ucav"]), ("ads mupi", ["mupi"]), ("cả ba", ["coffee", "ucav", "mupi"])):
        out = step([H(content="dashboard ads tháng này"), A(content=B.ASK_BRAND), H(content=reply)])
        assert out["next_agent"] == "dashboard" and out["brief"]["ads_brands"] == brands and out["brief"]["period_end"]


def test_dashboard_node_asks_when_no_brand():
    async def allowed(*a):
        return True
    state = {"brief": {"intent": "dashboard", "dashboard_pages": [ADS_PAGE]}}
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(N.A, "_has_scope", allowed)
        assert asyncio.run(N.dashboard_node(state, BOSS))["messages"][0].content == B.ASK_BRAND


def test_tool_refuses_without_brand(monkeypatch):
    async def allowed(*a):
        return True

    async def boom(**kw):
        raise AssertionError("không được đọc số liệu khi chưa rõ nhãn")
    monkeypatch.setattr(AT, "_has_scope", allowed)
    monkeypatch.setattr(AT, "load_ads_context", boom)
    assert B.ASK_BRAND in asyncio.run(AT.ads_performance.ainvoke({"period_text": "hôm qua"}, config=BOSS))


def test_analyst_brand_rules():
    ads = AnalysisBrief(question="q", intent="lookup", ready_tool="ads_performance")
    assert analyst.apply_ads_brand(ads, "ads hôm qua", [], ["ads"]).clarify_question == B.ASK_BRAND
    assert analyst.apply_ads_brand(ads, "ads hôm qua", [], ["coffee"]).clarify_question is None
    done = analyst.apply_ads_brand(ads, "ads ucav hôm qua", ["ucav"], ["ads"])
    assert done.ads_brands == ["ucav"] and done.clarify_question is None
    plan = AnalysisBrief(question="q", intent="lookup", ready_tool="read_google_sheet")
    assert analyst.apply_ads_brand(plan, "kế hoạch quảng cáo", [], ["ads"]).clarify_question is None
    assert analyst.apply_ads_brand(plan, "kế hoạch ads ucav", ["ucav"], ["ads"]).ready_tool == "ads_performance"
    dash = AnalysisBrief(question="q", intent="dashboard", dashboard_pages=["tong_quan"])
    assert analyst.apply_ads_brand(dash, "dashboard ucav", ["ucav"], ["ads"]).dashboard_pages == [ADS_PAGE]
    sales = AnalysisBrief(question="q", intent="lookup", ready_tool="business_snapshot")
    assert analyst.apply_ads_brand(sales, "doanh thu hôm nay", [], ["ads"]) == sales


def test_house_campaign_names_do_not_hijack_store_questions(monkeypatch):
    async def ctx(*, brand="coffee", **kw):
        rows = [row(DAY, "Trần Hưng Đạo · Tổng hợp tiện ích")] if brand == "ucav" else []
        return AT.AdsContext(load_ads_config(brand=brand), AdsData(rows, {}, "config"))
    monkeypatch.setattr(ads_match, "load_ads_context", ctx)

    def ask(q):
        return asyncio.run(ads_match.detect_campaigns(q, user_id="7", role="boss"))
    assert ask("số liệu Trần Hưng Đạo tổng hợp tiện ích hôm qua")[0] == []
    names, _, found = ask("chiến dịch quảng cáo Trần Hưng Đạo tổng hợp tiện ích hôm qua")
    assert names and found == ["ucav"]


# ------------------------------------------------------------------ số liệu và dashboard

def row(day, post, spend=100000.0, page=None, **kw):
    base = dict(impressions=1000, clicks=40, engagement=50, messages=5, reach=800, link_clicks=10, purchases=1,
                purchase_value=500000)
    return AdRow(ngay=day, page=page or "NYNA House", campaign=f"Adsplus | P | 1.12 | Mess | {post}",
                 ad_type="Mess", post=post, group="Công tác", spend=spend, date_code="1.12", **{**base, **kw})


def data(brand="ucav"):
    rows = [row(DAY - timedelta(days=i), p) for i in range(40) for p in ("Bài A </script><b>x", "Bài B")]
    return AdsData(rows, load_ads_config(brand=brand).thresholds, "config")


def payload(brand):
    return build_house_payload(load_ads_config(brand=brand), data(brand), DAY, brand=brand, fee_note="Chưa gồm phí",
                               generated="10:00", expires="11:00")


def test_house_text():
    ucav = build_house_text(load_ads_config(brand="ucav"), data(), DAY, DAY, fee_note="Chưa gồm phí", campaign="", today=DAY)
    assert "UCAV" in ucav and "200.000đ" in ucav and "CR1" in ucav and "50,0%" in ucav and "[" in ucav
    mupi = build_house_text(load_ads_config(brand="mupi"), data("mupi"), DAY, DAY, fee_note="", campaign="", today=DAY)
    assert "MupiLand" in mupi and "[Tốt]" not in mupi and "doanh thu tạm" not in mupi


def test_payload_brand_rules():
    u, m = payload("ucav"), payload("mupi")
    assert u["th"] and u["plan"]["daily"] and u["revenue_ok"]
    assert not m["th"] and not m["revenue_ok"]


NODE = shutil.which("node")


@pytest.mark.skipif(not NODE, reason="cần node")
@pytest.mark.parametrize("brand", ["ucav", "mupi"])
def test_house_js_renders_every_page(brand, tmp_path):
    html = render_house_html(payload(brand))
    assert "</script><b>x" not in html      # tên bài không thoát được khỏi khối JSON
    raw = re.search(r'id="data">(.*?)</script>', html, re.S).group(1)
    js = re.search(r'<script>\n(.*?)</script>', html, re.S).group(1)
    (tmp_path / "d.json").write_text(raw, encoding="utf-8")
    (tmp_path / "t.js").write_text("""
const els = {}; const el = id => els[id] = els[id] || {textContent: '', innerHTML: ''};
el('data').textContent = require('fs').readFileSync(__dirname + '/d.json', 'utf8');
global.document = {getElementById: el, querySelectorAll: () => []};
""" + js.replace('"use strict";', "") + """
let n = 0;
for (const tab of ['ngay', 'tuan', 'thang']) for (const k of ['all', 'FB', 'IG', 'TK'])
  for (const w of WEEKS) for (const m of MONTHS) {
    Object.assign(ST, {tab, kenh: k, tuan: w, thang: m}); draw(); n++;
    const h = els.main.innerHTML;
    if (/NaN|undefined|Infinity|<b>x/.test(h)) throw new Error(tab + k + w + m + ': ' + h.match(/.{60}(NaN|undefined|Infinity|<b>x).{20}/)[0]);
  }
Object.assign(ST, {tab: 'ngay', kenh: 'all'}); draw();
console.log(n, els.main.innerHTML);
""", encoding="utf-8")
    r = subprocess.run([NODE, str(tmp_path / "t.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
    assert "200.000đ" in r.stdout and ("chưa có ngưỡng" in r.stdout) == (brand == "mupi")
