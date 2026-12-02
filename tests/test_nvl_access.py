# tests/test_nvl_access.py
# Kho NVL (schema nvl): agent đọc được nvl, KHÔNG bao giờ chạm được nvl_raw (kể cả boss, khối cấp riêng,
# DB_SCHEMA đặt nhầm). Quyền theo permissions.ROLE_TABLES + khối "nvl" trong config/scopes.yaml.
# Tool nvl_report chạy đúng file nvl_*.sql với đúng tham số. Không kết nối DB.

import asyncio
import glob
from datetime import date
from types import SimpleNamespace

import pytest

from app.agent import knowledge
from app.agent import permissions as perm
from app.agent import scopes
from app.agent.periods import resolve_period
from app.agent.tools import ALL_TOOLS, TOOLS_BY_AGENT
from app.agent.tools import explore_tools as E
from app.agent.tools import nvl_tools as N
from app.db import guard
from app.db.guard import UnsafeSQLError, check_select, check_template


def run(coro):
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _real_scopes():
    scopes.load_scopes_config.cache_clear()
    yield
    scopes.load_scopes_config.cache_clear()


# ---------- guard.py ----------
@pytest.mark.parametrize("sql", [
    "SELECT * FROM nvl_raw.purchase_detail",
    "SELECT * FROM NVL_RAW.load_batch",
    'SELECT * FROM "nvl_raw"."recipe"',
    "SELECT m.code FROM nvl.dim_material m JOIN nvl_raw.recipe r ON r.material_code = m.code",
    "WITH x AS (SELECT * FROM nvl_raw.issue_detail) SELECT * FROM x",
    "SELECT * FROM nvl.dim_material WHERE code IN (SELECT item_code FROM nvl_raw.receipt_detail)",
    "SELECT code FROM nvl.dim_material UNION SELECT item_code FROM nvl_raw.stock_ledger_detail",
    "SELECT nvl_raw.some_func(1)",
    "SELECT nvl_raw.purchase_detail.item_code FROM nvl.dim_material",
    "WITH a AS (SELECT 1 AS x), b AS (SELECT * FROM nvl_raw.recipe) SELECT * FROM a, b",
])
def test_guard_blocks_nvl_raw(sql):
    with pytest.raises(UnsafeSQLError):
        check_select(sql, 100)


@pytest.mark.parametrize("sql", [
    "SELECT * FROM nvl_raw.purchase_detail WHERE doc_datetime >= %(start)s",
    "SELECT * FROM nvl.dim_material m JOIN nvl_raw.recipe r ON r.material_code = m.code "
    "WHERE r.effective_date = %(start)s",
])
def test_template_blocks_nvl_raw(sql):
    with pytest.raises(UnsafeSQLError):
        check_template(sql, allowed_params={"start"})


def test_blocked_default_schema(monkeypatch):
    monkeypatch.setattr(guard, "get_settings", lambda: SimpleNamespace(db_schema="nvl_raw"))
    with pytest.raises(UnsafeSQLError):
        check_select("SELECT * FROM load_batch", 10)


def test_unqualified_table_goes_to_default_schema():
    q = check_select("SELECT * FROM dim_store", 10)
    assert q.tables == {"dwh.dim_store"} and "dwh.dim_store" in q.sql


def test_guard_allows_nvl_and_join_dwh():
    q = check_select(
        "SELECT w.code, s.pos_id FROM nvl.dim_warehouse w "
        "LEFT JOIN dwh.dim_store s ON s.pos_id = w.fabi_store_id", 100)
    assert q.tables == {"nvl.dim_warehouse", "dwh.dim_store"}


def test_nvl_query_files_pass_check_template():
    files = sorted(glob.glob("app/agent/queries/nvl_*.sql"))
    assert len(files) == 7
    for f in files:
        q = check_template(open(f, encoding="utf-8").read(), allowed_params=N.NVL_PARAMS)
        assert all(t.startswith("nvl.") for t in q.tables), f
        assert "LIMIT" not in q.sql and "%(" in q.sql


def test_every_report_points_to_existing_file():
    files = {f.replace("\\", "/").rsplit("/", 1)[-1] for f in glob.glob("app/agent/queries/nvl_*.sql")}
    assert {file for file, _ in N.REPORTS.values()} == files


# ---------- permissions.py + scopes.yaml ----------
def test_boss_and_manager_read_all_nvl_but_not_raw():
    for role in ("boss", "manager"):
        assert perm.can_access(role, "nvl.fact_valuation")
        assert perm.can_access(role, "nvl.fact_stock_daily")
        assert not perm.can_access(role, "nvl_raw.purchase_detail")


def test_raw_is_denied_even_with_star_pattern():
    assert not perm._match({"*"}, "nvl_raw.recipe")
    assert not perm._match({"nvl_raw.*", "nvl_raw.recipe"}, "nvl_raw.recipe")


def test_real_scopes_config_has_nvl_block():
    cfg = scopes.load_scopes_config()
    assert cfg.tables_for({"nvl"}) == {"nvl.*"}
    assert "nvl" in cfg.for_role("boss") and "nvl" in cfg.for_role("manager")
    assert cfg.for_role("staff") == set()


def test_staff_needs_nvl_grant(monkeypatch):
    async def granted(role, user_id):
        return {"nvl"}
    assert not perm.can_access("staff", "nvl.fact_stock_daily")
    monkeypatch.setattr(perm.scopes, "user_scopes", granted)
    assert run(perm.can_access_user("staff", "9", "nvl.fact_stock_daily"))
    assert not run(perm.can_access_user("staff", "9", "dwh.fact_sales"))   # chỉ cấp nvl
    assert not run(perm.can_access_user("staff", "9", "nvl_raw.recipe"))


def test_filter_tables_hides_raw():
    names = ["nvl.dim_material", "nvl_raw.load_batch", "dwh.dim_store", "public.x"]
    assert perm.filter_tables("boss", names) == ["nvl.dim_material", "dwh.dim_store"]


def test_ensure_access_message():
    with pytest.raises(perm.PermissionDenied, match="nvl_raw.load_batch"):
        perm.ensure_access("boss", ["nvl.dim_material", "nvl_raw.load_batch"])


# ---------- list_tables ----------
class _FakeConn:
    def __init__(self, rows):
        self.rows, self.sql = rows, None

    async def execute(self, sql, params=None):
        self.sql = sql
        rows = self.rows

        class _Cur:
            async def fetchall(self):
                return rows
        return _Cur()


class _FakePool:
    def __init__(self, conn):
        self.conn = conn

    def connection(self):
        conn = self.conn

        class _Ctx:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *a):
                return False
        return _Ctx()


def test_list_tables_shows_nvl_and_hides_raw(monkeypatch):
    conn = _FakeConn([("dwh", "fact_sales"), ("nvl", "fact_stock_daily"), ("nvl_raw", "load_batch"),
                      ("dwh", "dim_item")])
    monkeypatch.setattr(E, "get_pool", lambda: _FakePool(conn))
    out = run(E.list_tables.ainvoke({}, {"configurable": {"user_id": "1", "user_role": "boss"}}))
    assert out.splitlines() == ["dwh.fact_sales", "nvl.fact_stock_daily"]
    assert "information_schema" in conn.sql and "pg\\_%" in conn.sql


# ---------- nvl_report ----------
def test_nvl_report_is_given_to_coder_only():
    assert "nvl_report" in {t.name for t in TOOLS_BY_AGENT["coder"]}
    assert "nvl_report" in {t.name for t in ALL_TOOLS}
    assert "nvl_report" not in {t.name for t in TOOLS_BY_AGENT["designer"]}


def test_build_params():
    p = resolve_period("từ 01/11/2026 đến 15/11/2026", today=date(2026, 11, 20))
    assert N.build_params("stock_on_hand", p, " K01 ", None) == {"as_of": date(2026, 11, 15), "warehouse_code": "K01"}
    assert N.build_params("stock_on_hand", p, "", None)["warehouse_code"] is None
    assert N.build_params("waste", p, "K01", None) == {"from_date": date(2026, 11, 1), "to_date": date(2026, 11, 15)}
    assert N.build_params("purchase_price_alerts", p, None, 20)["min_pct"] == 20


def test_nvl_report_runs_file_with_params(monkeypatch):
    seen = {}

    async def fake_run(file, params, allowed, *, role, user_id, max_rows):
        seen.update(file=file, params=params, allowed=allowed, role=role, user_id=user_id)
        return [{"warehouse_name": "Kho A", "waste_value": 120000.0}], False

    monkeypatch.setattr(N, "run_template_file", fake_run)
    out = run(N.nvl_report.ainvoke({"report": "waste", "period_text": "từ 01/11/2026 đến 15/11/2026"},
                                   {"configurable": {"user_id": "7", "user_role": "manager"}}))
    assert seen["file"] == "nvl_waste.sql" and seen["allowed"] == N.NVL_PARAMS
    assert seen["params"] == {"from_date": date(2026, 11, 1), "to_date": date(2026, 11, 15)}
    assert (seen["role"], seen["user_id"]) == ("manager", "7")
    assert "Kho A | 120000.0" in out and "warehouse_name | waste_value" in out


def test_nvl_report_reports_truncation_and_permission(monkeypatch):
    async def truncated(*a, **k):
        return [{"x": 1}], True

    monkeypatch.setattr(N, "run_template_file", truncated)
    cfg = {"configurable": {"user_id": "1", "user_role": "boss"}}
    out = run(N.nvl_report.ainvoke({"report": "bom_coverage", "period_text": "tháng 10/2026"}, cfg))
    assert "đã cắt" in out

    async def denied(*a, **k):
        raise perm.PermissionDenied("Không có quyền truy cập các bảng: nvl.fact_theoretical_usage")

    monkeypatch.setattr(N, "run_template_file", denied)
    out = run(N.nvl_report.ainvoke({"report": "bom_coverage", "period_text": "tháng 10/2026"}, cfg))
    assert out.startswith("Không có quyền")


def _price_alerts(monkeypatch, config_pct, **args):
    """Chạy purchase_price_alerts với ngưỡng cấu hình `config_pct`; trả (chữ kết quả, min_pct đã truyền vào SQL)."""
    from app.agent.business_config import Thresholds

    seen = {}

    async def fake_run(file, params, allowed, *, role, user_id, max_rows):
        seen.update(params)
        return [{"material_name": "Sữa đặc", "pct_vs_prev": 35.0}], False

    monkeypatch.setattr(N, "run_template_file", fake_run)
    monkeypatch.setattr(N, "load_thresholds", lambda: Thresholds(purchase_price_change_pct=config_pct))
    out = run(N.nvl_report.ainvoke({"report": "purchase_price_alerts", "period_text": "tháng 10/2026", **args},
                                   {"configurable": {"user_id": "1", "user_role": "boss"}}))
    return out, seen.get("min_pct")


def test_price_alerts_use_configured_threshold(monkeypatch):
    out, used = _price_alerts(monkeypatch, 20.0)
    assert used == 20.0
    assert "từ 20% trở lên (theo config/thresholds.yaml)" in out and "Sữa đặc" in out
    out, used = _price_alerts(monkeypatch, 25.0)          # đổi ngưỡng trong file -> lượt sau dùng ngay
    assert used == 25.0 and "từ 25% trở lên" in out


def test_price_alerts_question_overrides_threshold(monkeypatch):
    out, used = _price_alerts(monkeypatch, 20.0, min_pct=30)
    assert used == 30 and "từ 30% trở lên (theo câu hỏi)" in out


def test_price_alerts_without_threshold_asks_for_min_pct(monkeypatch):
    out, used = _price_alerts(monkeypatch, None)
    assert used is None and "Chưa đặt ngưỡng" in out and "min_pct" in out
    out, used = _price_alerts(monkeypatch, 20.0, min_pct=0)
    assert used is None and "lớn hơn 0" in out


def test_real_thresholds_file_sets_price_threshold():
    from app.agent.business_config import load_thresholds

    assert load_thresholds().purchase_price_change_pct == 20
    assert load_thresholds().usage_variance_allowed_pct == 3


def test_mark_usage_variance_only_overuse_counts():
    rows = [
        {"material_name": "Sữa", "variance_pct": 2.5},    # trong mức
        {"material_name": "Cà phê", "variance_pct": 3.0},  # đúng bằng mức: chưa vượt
        {"material_name": "Đường", "variance_pct": 7.1},   # vượt
        {"material_name": "Trà", "variance_pct": -12.0},   # dùng ít hơn định mức: không phải vượt
        {"material_name": "Ly", "variance_pct": None},     # định mức = 0
        {"material_name": "Đá", "variance_pct": 3.4},      # vượt
    ]
    out, c = N.mark_usage_variance(rows, 3)
    assert [r["material_name"] for r in out] == ["Đường", "Đá", "Sữa", "Cà phê", "Trà", "Ly"]
    assert {r["material_name"]: r["danh_gia"] for r in out} == {
        "Đường": N.OVER, "Đá": N.OVER, "Sữa": N.WITHIN, "Cà phê": N.WITHIN, "Trà": N.WITHIN, "Ly": N.NOT_RATED}
    assert c == {N.OVER: 2, N.WITHIN: 3, N.NOT_RATED: 1}
    assert "danh_gia" not in rows[0]                      # không sửa dữ liệu gốc


def _usage_variance(monkeypatch, config_pct, rows=None, truncated=False, **args):
    from app.agent.business_config import Thresholds

    async def fake_run(*a, **k):
        return rows if rows is not None else [{"material_name": "Đường", "variance_pct": 4.0},
                                              {"material_name": "Sữa", "variance_pct": 1.0}], truncated

    monkeypatch.setattr(N, "run_template_file", fake_run)
    monkeypatch.setattr(N, "load_thresholds", lambda: Thresholds(usage_variance_allowed_pct=config_pct))
    return run(N.nvl_report.ainvoke({"report": "usage_variance", "period_text": "tháng 10/2026", **args},
                                    {"configurable": {"user_id": "1", "user_role": "boss"}}))


def test_usage_variance_uses_configured_allowed_pct(monkeypatch):
    out = _usage_variance(monkeypatch, 3.0)
    assert "dùng lố tối đa 3% so với định mức (theo config/thresholds.yaml)" in out
    assert f"1 dòng (kho × NVL) {N.OVER}, 1 dòng {N.WITHIN}" in out
    assert f"Đường | 4.0 | {N.OVER}" in out and f"Sữa | 1.0 | {N.WITHIN}" in out
    out = _usage_variance(monkeypatch, 5.0)               # đổi mức trong file -> lượt sau dùng ngay
    assert "tối đa 5%" in out and f"0 dòng (kho × NVL) {N.OVER}" in out


def test_usage_variance_question_overrides_allowed_pct(monkeypatch):
    out = _usage_variance(monkeypatch, 3.0, allowed_pct=0.5)
    assert "tối đa 0.5% so với định mức (theo câu hỏi)" in out and f"2 dòng (kho × NVL) {N.OVER}" in out
    assert "lớn hơn 0" in _usage_variance(monkeypatch, 3.0, allowed_pct=0)


def test_usage_variance_without_allowed_pct_still_returns_data(monkeypatch):
    out = _usage_variance(monkeypatch, None)
    assert "Chưa đặt mức hao hụt cho phép" in out and "Đường | 4.0" in out and N.OVER not in out
    out = _usage_variance(monkeypatch, 3.0, truncated=True)
    assert "chỉ tính trên các dòng đã lấy" in out
    assert "Không có dòng dữ liệu" in _usage_variance(monkeypatch, 3.0, rows=[])


def test_coder_prompt_shows_allowed_pct(monkeypatch):
    from app.agent.business_config import Thresholds
    from app.agent.nodes import coder as coder_mod

    monkeypatch.setattr(coder_mod, "load_thresholds", lambda: Thresholds(usage_variance_allowed_pct=3.0))
    assert "dùng lố tối đa 3% so với định mức" in coder_mod.nvl_threshold_section({})[0]
    monkeypatch.setattr(coder_mod, "load_thresholds", lambda: Thresholds())
    assert "chưa đặt" in coder_mod.nvl_threshold_section({})[0]


def test_nvl_report_rejects_bad_period(monkeypatch):
    async def never(*a, **k):
        raise AssertionError("không được chạy SQL")

    monkeypatch.setattr(N, "run_template_file", never)
    cfg = {"configurable": {"user_id": "1", "user_role": "boss"}}
    out = run(N.nvl_report.ainvoke({"report": "waste", "period_text": "blah blah"}, cfg))
    assert out.startswith("Không xác định được khoảng thời gian")


def test_nvl_report_real_staff_without_grant_is_denied(monkeypatch):
    """Đi qua run_template_file thật: staff chưa được cấp khối nvl bị chặn trước khi chạm DB."""
    from app.agent.tools import _queries as Q

    async def no_grants(role, user_id):
        return set()

    monkeypatch.setattr(perm.scopes, "user_scopes", no_grants)
    monkeypatch.setattr(Q, "get_pool", lambda: (_ for _ in ()).throw(AssertionError("không được chạm DB")))
    out = run(N.nvl_report.ainvoke({"report": "waste", "period_text": "tháng 10/2026"},
                                   {"configurable": {"user_id": "9", "user_role": "staff"}}))
    assert out.startswith("Không có quyền") and "nvl.fact_stock_daily" in out


# ---------- tri thức ----------
def test_coder_receives_nvl_context(monkeypatch):
    from langchain_core.messages import AIMessage, HumanMessage

    from app.agent.nodes import _common as C
    from app.agent.nodes.coder import make_coder_node

    seen = []

    class _LLM:
        async def ainvoke(self, msgs):
            seen.append(msgs)
            return AIMessage(content="xong")

    monkeypatch.setattr(C, "get_llm", lambda agent: _LLM())
    out = run(make_coder_node([])({"messages": [HumanMessage(content="tồn kho sữa")], "brief": None},
                                  {"configurable": {"user_role": "boss"}}))
    assert out["coder_done"]
    fixed = seen[0][0].content[0]["text"]   # khối system prompt cố định (được cache)
    assert knowledge.nvl_context() in fixed and "Quy tắc BẮT BUỘC" in fixed
    assert "nvl_report" in fixed            # prompt coder.md nhắc tool mới
    changing = seen[0][0].content[1]["text"]  # khối đổi theo lượt: có mức hao hụt cho phép đang đặt
    assert "Mức hao hụt NVL cho phép: dùng lố tối đa 3%" in changing
    assert "dùng lố tối đa 3%" not in fixed   # con số đổi được nên không nằm trong khối được cache
