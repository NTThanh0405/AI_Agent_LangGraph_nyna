# tests/test_diagnosis.py
# Chẩn đoán biến động (diagnosis.py + tool explain_change): phép tính đúng, văn bản có đủ các phần, lỗi một
# truy vấn không làm hỏng cả tool. Không kết nối DB: run_template_file / collect_kpis được thay bằng dữ liệu giả.

from datetime import date, timedelta

import pytest

from app.agent.periods import Period, resolve_period
from app.agent.permissions import PermissionDenied, can_access
from app.agent.tools import analysis_tools as at
from app.agent.tools import diagnosis as dg
from app.agent.tools._queries import QUERY_DIR, Kpis, QueryFailed, _prepare

TODAY = date(2026, 11, 20)


def period(start: date, end: date, kind="range") -> Period:
    return Period(start, end, kind, f"từ {start:%d/%m/%Y} đến {end:%d/%m/%Y}")


def days(start: date, n: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(n)]


# ----------------------------------------------------------------------------- file SQL

@pytest.mark.parametrize("file", sorted(f.name for f in QUERY_DIR.glob("diag_*.sql")))
def test_diag_sql_passes_guard_and_manager_can_read(file):
    checked = _prepare(file)
    assert checked.tables and all(t.startswith("dwh.") for t in checked.tables)
    assert all(can_access("manager", t) for t in checked.tables)


def test_diag_files_declared_in_tool_exist():
    for file, _ in at.DIAG_FILES.values():
        assert (QUERY_DIR / file).is_file(), file


def test_customer_and_bottom_product_sql_not_swapped():
    # hai file từng bị tráo nội dung cho nhau: báo cáo sáng in danh sách món ở mục khách mới/quay lại
    cust = (QUERY_DIR / "customers_new_vs_returning.sql").read_text(encoding="utf-8")
    bottom = (QUERY_DIR / "bottom_products.sql").read_text(encoding="utf-8")
    assert "AS new_customers" in cust and "AS returning_customers" in cust and "AS product" not in cust
    assert "AS product" in bottom and "new_customers" not in bottom
    assert cust.startswith("-- app/agent/queries/customers_new_vs_returning.sql")
    assert bottom.startswith("-- app/agent/queries/bottom_products.sql")


# ----------------------------------------------------------------------------- hàm thuần

def test_contributions_and_concentration():
    items = dg.contributions({"A": 100, "B": 50, "D": 10}, {"A": 300, "C": 40, "D": 10})
    assert [i["name"] for i in items][:3] == ["A", "B", "C"]
    assert items[0]["delta"] == -200 and items[1]["prev"] is None and items[2]["cur"] is None
    total = sum(i["delta"] for i in items)          # -200 + 50 - 40 = -190
    # 2 mục cùng chiều giảm lớn nhất: A (-200), C (-40) -> 240/190 ≈ 126%
    assert round(dg.concentration(items, total)) == 126
    assert dg.concentration(items, 0) is None


def test_calendar_effect_explains_extra_weekend():
    # kỳ trước: T2..CN (1 cuối tuần mỗi loại); kỳ này 8 ngày có thêm một thứ Bảy
    prev_days = days(date(2026, 11, 2), 7)                 # 02/11 là thứ Hai
    prev = {d: (200.0 if d.weekday() >= 5 else 100.0) for d in prev_days}
    cur_days = days(date(2026, 11, 7), 8)                  # T7 07/11 .. T7 14/11
    cur = {d: (200.0 if d.weekday() >= 5 else 100.0) for d in cur_days}
    cal = dg.calendar_effect(cur, prev)
    assert cal["cur_weekend"] == 3 and cal["prev_weekend"] == 2
    # bán y hệt từng thứ -> toàn bộ chênh lệch là do lịch, phần thực = 0
    assert cal["underlying"] == pytest.approx(0)
    assert cal["calendar"] == pytest.approx(sum(cur.values()) - sum(prev.values()))
    assert dg.calendar_effect(prev, prev) is None          # cùng cơ cấu thứ -> không có yếu tố lịch


def test_anomalous_day_uses_same_weekday_baseline():
    prev = {d: 100.0 for d in days(date(2026, 11, 2), 7)}
    cur = {d: 100.0 for d in days(date(2026, 11, 9), 7)}
    cur[date(2026, 11, 12)] = 40.0
    an = dg.anomalous_days(cur, prev)
    assert len(an) == 1 and an[0]["day"] == date(2026, 11, 12)
    assert an[0]["base_kind"] == "TB cùng thứ kỳ trước"


def test_store_events_outage_started_stopped():
    ds = days(date(2026, 11, 1), 10)
    rows = []
    for d in ds:
        rows.append({"store": "A", "day": d, "revenue": 1000})
        if d != date(2026, 11, 5):                         # B nghỉ một ngày
            rows.append({"store": "B", "day": d, "revenue": 500})
        if d >= date(2026, 11, 6):                         # C mới mở
            rows.append({"store": "C", "day": d, "revenue": 300})
        if d <= date(2026, 11, 4):                         # D ngừng
            rows.append({"store": "D", "day": d, "revenue": 300})
    rows.append({"store": dg.UNKNOWN, "day": ds[0], "revenue": 5})   # khoá -1 không xét
    ev = dg.store_events(rows, ds)
    assert [(o["store"], o["day"]) for o in ev["outages"]] == [("B", date(2026, 11, 5))]
    assert ev["outages"][0]["lost"] == 500
    assert [s["store"] for s in ev["started"]] == ["C"]
    assert [s["store"] for s in ev["stopped"]] == ["D"]


def test_basket_lines_and_zero_orders():
    cur = {"orders": 100, "revenue": 5_000_000, "items": 250, "item_amount": 5_500_000, "promo_orders": 40,
           "discount": 300_000}
    prev = {"orders": 100, "revenue": 5_000_000, "items": 200, "item_amount": 5_000_000, "promo_orders": 20,
            "discount": 100_000}
    text = "\n".join(dg.basket_lines(cur, prev))
    assert "2,00 → 2,50" in text and "▲ 25,0%" in text
    assert "20,0% → 40,0%" in text and "+20,0 điểm %" in text
    assert dg.basket_lines({"orders": 0}, prev) == []


def test_decompose_is_exact():
    p = period(date(2026, 11, 2), date(2026, 11, 2))
    line = dg._decompose(Kpis(p, {"revenue": 1200.0, "orders": 40.0}), Kpis(p, {"revenue": 1000.0, "orders": 20.0}))
    # Δđơn = 20 × 50 = +1000; ΔAOV = 40 × (30-50) = -800; tổng = +200
    assert "+200 ₫" in line and "+1.000 ₫" in line and "-800 ₫" in line
    assert dg._decompose(Kpis(p, {"revenue": 1.0, "orders": 1.0}), Kpis(p, {"revenue": 0.0, "orders": 0.0})) is None


# ----------------------------------------------------------------------------- dữ liệu giả cho cả tool

def fake_rows(p: Period, drop: bool) -> dict:
    """Ba cửa hàng × hai kênh. drop=True: Grab của Q1 giảm mạnh, Q2 nghỉ một ngày."""
    sd, sc = [], {}
    for d in days(p.start, p.days):
        for store, base in (("Q1", 1000.0), ("Q2", 600.0), ("Q3", 400.0)):
            grab = base * 0.4 * (0.25 if drop and store == "Q1" else 1)
            counter = base * 0.6
            if drop and store == "Q2" and d == p.start + timedelta(days=3):
                grab = counter = 0
            if grab + counter:
                sd.append({"store": store, "day": d, "revenue": grab + counter, "orders": 10})
            for ch, v in (("Grab", grab), ("Tại quầy", counter)):
                sc[(store, ch)] = sc.get((store, ch), 0) + v
    store_channel = [{"store": s, "channel": c, "revenue": v, "orders": 1} for (s, c), v in sc.items()]
    total = sum(r["revenue"] for r in store_channel)
    return {
        "diag_store_channel.sql": store_channel,
        "diag_store_day.sql": sd,
        "diag_daypart.sql": [{"daypart": "Ngày (10–22h)", "revenue": total, "orders": 1}],
        "diag_item_type.sql": [{"item_type": "Cà phê", "quantity": 10, "revenue": total * 1.1}],
        "diag_products.sql": [{"product": "Bạc xỉu", "quantity": 10, "revenue": total * 0.3}],
        "diag_basket.sql": [{"orders": 100, "revenue": total, "items": 200, "item_amount": total * 1.1,
                             "promo_orders": 10, "discount": 1000}],
        "diag_customer_segment.sql": [{"segment": "Khách quay lại", "revenue": total * 0.7, "orders": 70, "customers": 30},
                                      {"segment": "Khách vãng lai", "revenue": total * 0.3, "orders": 30, "customers": 1}],
    }, total


@pytest.fixture
def fake_db(monkeypatch):
    calls = []

    async def run_template_file(file, params, allowed, *, role, user_id, max_rows=200):
        p = period(params["start"], params["end"])
        drop = p.start >= date(2026, 11, 9)
        if file == "diag_daypart.sql" and drop:
            raise QueryFailed("diag_daypart.sql lỗi khi chạy: giả lập")
        calls.append(file)
        return fake_rows(p, drop)[0][file], False

    async def collect_kpis(p, *, role, user_id):
        if p.start.year == 2025:                           # cùng kỳ năm trước: chưa có dữ liệu
            return Kpis(p, {"revenue": None})
        total = fake_rows(p, p.start >= date(2026, 11, 9))[1]
        return Kpis(p, {"revenue": total, "orders": 100.0, "aov": total / 100, "customers": 30.0,
                        "new_customers": 5.0, "returning_customers": 25.0})

    async def no_ads(*a, **k):
        return []

    monkeypatch.setattr(at, "run_template_file", run_template_file)
    monkeypatch.setattr(at, "collect_kpis", collect_kpis)
    monkeypatch.setattr(at, "_ads_lines", no_ads)
    return calls


@pytest.mark.asyncio
async def test_explain_change_tool_full_text(fake_db):
    out = await at.explain_change.ainvoke({"period_text": "từ 09/11/2026 đến 15/11/2026"},
                                          {"configurable": {"user_id": "1", "user_role": "manager"}})
    assert out.startswith("Chẩn đoán biến động")
    assert "Theo cửa hàng" in out and "Q1" in out
    assert "Đào sâu Q1 — theo kênh" in out                     # Q1 giảm nhiều nhất -> tách theo kênh
    assert "Đào sâu kênh Grab — theo cửa hàng" in out
    assert "Q2" in out and "mức thường" in out                 # Q2 nghỉ một ngày
    assert "Giỏ hàng" in out and "Theo nhóm khách" in out
    assert "Lỗi một phần" in out and "diag_daypart.sql" in out # một truy vấn lỗi không làm hỏng cả tool
    assert "cùng kỳ năm trước" not in out                      # không có dữ liệu năm trước -> không nhắc
    assert len(out) <= 10000                                   # TOOL_TEXT_LIMITS của explain_change
    assert "diag_store_day.sql" in fake_db


@pytest.mark.asyncio
async def test_explain_change_permission_and_bad_period(monkeypatch):
    async def deny(*a, **k):
        raise PermissionDenied("dwh.fact_sales")
    monkeypatch.setattr(at, "collect_kpis", deny)
    out = await at.explain_change.ainvoke({"period_text": "từ 09/11/2026 đến 15/11/2026"},
                                          {"configurable": {"user_id": "1", "user_role": "staff"}})
    assert "Không có quyền" in out
    out = await at.explain_change.ainvoke({"period_text": "blah blah"}, {"configurable": {}})
    assert "Không xác định được khoảng thời gian" in out


def test_choose_comparison_day_uses_same_weekday_last_week():
    p = resolve_period("hôm qua", TODAY)                       # 19/11/2026, thứ Năm
    name, prev, extras = at.choose_comparison(p)
    assert prev.start == date(2026, 11, 12) and "tuần trước" in name
    assert extras[0][1].start == date(2026, 11, 18)           # ngày hôm trước thành kỳ phụ
    assert extras[-1][0] == "cùng kỳ năm trước" and extras[-1][1].start == date(2025, 11, 19)
    w = resolve_period("tuần trước", TODAY)
    name, prev, extras = at.choose_comparison(w)
    assert prev.end == w.start - timedelta(days=1) and len(extras) == 1


def test_ads_change_lines():
    from app.agent.tools.ads_data import AdRow
    cur_p, prev_p = period(date(2026, 11, 9), date(2026, 11, 15)), period(date(2026, 11, 2), date(2026, 11, 8))
    rows = [AdRow(date(2026, 11, 3), "p", "c", "Mess", "b", "g", spend=100, messages=10),
            AdRow(date(2026, 11, 10), "p", "c", "Mess", "b", "g", spend=50, messages=4)]
    text = "\n".join(at.ads_change_lines(rows, cur_p, prev_p, date(2026, 11, 12)))
    assert "100 ₫ → 50 ₫" in text and "10 → 4" in text and "12/11/2026" in text
    assert at.ads_change_lines(rows, period(date(2026, 1, 1), date(2026, 1, 2)),
                               period(date(2025, 12, 1), date(2025, 12, 2)), None) == []
