# tests/test_dashboard_pages.py
# create_dashboard theo trang có sẵn (pages + kỳ) và theo cách tự khai báo (dashboards).
# Dùng pool giả: không cần PostgreSQL, nhưng câu SQL vẫn đi qua guard và kiểm tra quyền thật.

from datetime import date
from types import SimpleNamespace

import pytest

from app.agent.contracts import AnalysisBrief
from app.agent.permissions import can_access
from app.agent.tools import dashboard_presets as P
from app.agent.tools import dashboard_tools as T
from app.db.guard import check_select

MANAGER = {"configurable": {"user_id": "1", "user_role": "manager"}}
STAFF = {"configurable": {"user_id": "2", "user_role": "staff"}}


# ---------------------------------------------------------------- pool giả

def _universal_row() -> tuple[list[str], list]:
    """Một dòng có đủ mọi cột mà các trang cần (cột thừa không sao)."""
    cols: list[str] = []
    for n in P.PAGE_NAMES:
        for c in P.required_columns(n):
            if c not in cols:
                cols.append(c)
    text = {"ky": "nay", "ngay_qd": date(2026, 11, 2), "gio": "08:00", "ca": "Sáng (5–10h)", "thu": "T2",
            "cua_hang": "</script><script>alert(1)</script>", "tuan": "02/11 – 08/11", "loai_dong": "Món chính"}
    row = [text.get(c, 1 if c.endswith("_stt") else (10 if c.startswith(("so_", "doanh", "gmv", "km_", "phut",
                                                                          "giam", "gia_von", "hoa", "gia_tri",
                                                                          "sl_", "tieu_hao", "ton_")) else "x"))
           for c in cols]
    return cols, [row]


class _Cursor:
    def __init__(self, cols, rows):
        self.description = [SimpleNamespace(name=c) for c in cols]
        self._rows = rows

    async def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self, calls):
        self.calls = calls

    async def execute(self, sql):
        self.calls.append(sql)
        if "fact_sales" in sql and "doanh_thu" not in sql:   # SQL tự khai báo tối giản trong test
            return _Cursor(["ngay", "doanh_thu"], [[date(2026, 11, 2), 100]])
        return _Cursor(*_universal_row())


class _Pool:
    def __init__(self):
        self.calls: list[str] = []

    def connection(self):
        pool = self

        class _Ctx:
            async def __aenter__(self):
                return _Conn(pool.calls)

            async def __aexit__(self, *a):
                return False
        return _Ctx()


@pytest.fixture
def env(tmp_path, monkeypatch):
    pool = _Pool()
    settings = SimpleNamespace(dashboard_base_url="https://dash.test", dashboard_dir=str(tmp_path),
                               dashboard_ttl_hours=24, dashboard_max_charts=6, dashboard_logo="")
    monkeypatch.setattr(T, "get_settings", lambda: settings)
    monkeypatch.setattr(T, "get_pool", lambda: pool)
    monkeypatch.setattr(T, "VN_TODAY", lambda: date(2026, 11, 12))
    return SimpleNamespace(pool=pool, dir=tmp_path)


async def _call(args, cfg=MANAGER):
    return await T.create_dashboard.ainvoke(args, config=cfg)


def _html(env) -> str:
    files = list(env.dir.glob("*.html"))
    assert len(files) == 1
    return files[0].read_text(encoding="utf-8")


# ---------------------------------------------------------------- SQL mẫu hợp lệ

@pytest.mark.parametrize("name", P.PAGE_NAMES)
def test_page_sql_passes_guard_and_manager_access(name):
    q = check_select(P.build_dataset_sql(name, "2026-11-02", "2026-11-08"), P.MAX_DATASET_ROWS)
    assert q.tables and all(can_access("manager", t) for t in q.tables)


def test_last_full_week_is_monday_to_sunday_before_today():
    assert P.last_full_week(date(2026, 11, 12)) == (date(2026, 11, 2), date(2026, 11, 8))  # thứ Năm
    assert P.last_full_week(date(2026, 11, 9)) == (date(2026, 11, 2), date(2026, 11, 8))   # thứ Hai
    assert P.last_full_week(date(2026, 11, 15)) == (date(2026, 11, 2), date(2026, 11, 8))  # Chủ nhật: tuần chưa xong


def test_brief_keeps_only_known_pages():
    b = AnalysisBrief(question="x", dashboard_pages=["Tong_Quan", "sai", "san_pham", "tong_quan", "custom"])
    assert b.dashboard_pages == ["tong_quan", "san_pham", "custom"]


# ---------------------------------------------------------------- trang có sẵn

@pytest.mark.asyncio
async def test_one_page_with_period(env):
    out = await _call({"pages": ["tong_quan"], "period_start": "2026-11-02", "period_end": "2026-11-08"})
    assert "https://dash.test/" in out and "02/11/2026–08/11/2026" in out and "26/10/2026–01/11/2026" in out
    html = _html(env)
    assert '"title":"Doanh thu"' in html and "Tổng quan bán hàng toàn chuỗi" in html
    assert "</script><script>alert(1)" not in html          # dữ liệu không phá được thẻ script


@pytest.mark.asyncio
async def test_empty_pages_and_period_build_full_report_last_week(env):
    out = await _call({})
    assert "5 trang" in out and "02/11/2026–08/11/2026" in out
    # cua_hang, hanh_vi dùng chung SQL; tong_quan (Doanh thu) có SQL riêng -> 4 truy vấn cho 5 trang
    assert len(env.pool.calls) == 4


@pytest.mark.asyncio
async def test_unknown_page_is_reported(env):
    out = await _call({"pages": ["tong_quan", "abc"]})
    assert out.startswith("Không tạo được dashboard") and "abc" in out and not env.pool.calls


@pytest.mark.asyncio
async def test_period_too_long_is_reported(env):
    out = await _call({"pages": ["san_pham"], "period_start": "2026-01-01", "period_end": "2026-11-08"})
    assert "tối đa 92 ngày" in out and not env.pool.calls


@pytest.mark.asyncio
async def test_half_period_is_reported(env):
    out = await _call({"pages": ["tong_quan"], "period_start": "2026-11-02"})
    assert "period_end" in out


@pytest.mark.asyncio
async def test_staff_without_scope_is_denied(env):
    out = await _call({"pages": ["tong_quan"]}, STAFF)
    assert "từ chối" in out and not list(env.dir.glob("*.html"))


# ---------------------------------------------------------------- tự khai báo

@pytest.mark.asyncio
async def test_page_preset_through_dashboards_points_to_pages(env):
    out = await _call({"dashboards": [{"name": "X", "preset": "tong_quan", "dataset_sql": "SELECT 1"}]})
    assert "pages=['tong_quan']" in out


@pytest.mark.asyncio
async def test_cannot_mix_pages_and_dashboards(env):
    out = await _call({"pages": ["tong_quan"],
                       "dashboards": [{"name": "X", "dataset_sql": "SELECT 1",
                                       "charts": [{"title": "a", "type": "bar", "x": "a", "y": ["b"]}]}]})
    assert "MỘT cách" in out


@pytest.mark.asyncio
async def test_custom_default_dashboard_still_works(env):
    out = await _call({"title": "Doanh thu theo ngày", "dashboards": [{
        "name": "Ngày", "preset": "default",
        "dataset_sql": "SELECT tran_date AS ngay, SUM(final_amount) AS tien FROM dwh.fact_sales GROUP BY 1",
        "charts": [{"title": "Doanh thu", "type": "line", "x": "ngay", "y": ["doanh_thu"]}],
    }]})
    assert "Doanh thu theo ngày" in out and "https://dash.test/" in out


# ---------------------------------------------------------------- trang Kho NVL

@pytest.mark.asyncio
async def test_kho_nvl_page_for_manager(env):
    out = await _call({"pages": ["kho_nvl"], "period_start": "2026-11-23", "period_end": "2026-11-29"})
    assert "https://dash.test/" in out and "Kho NVL" in out
    assert "Kho nguyên vật liệu" in _html(env)
    sql = env.pool.calls[0]
    assert "nvl.fact_stock_daily" in sql and "nvl.fact_purchase_line" in sql and "nvl_raw" not in sql


@pytest.mark.asyncio
async def test_kho_nvl_denied_for_staff_without_nvl_scope(env):
    out = await _call({"pages": ["kho_nvl"]}, STAFF)
    assert "từ chối" in out and not list(env.dir.glob("*.html"))


def test_kho_nvl_snapshot_rows_kept_by_date_and_supplier_filters():
    # Dòng tồn kho để trống ngay_qd / nha_cung_cap: hai bộ lọc này phải giữ dòng trống, nếu không
    # chọn ngày hoặc nhà cung cấp sẽ làm mất toàn bộ tồn kho.
    f = {x["column"]: x for x in P.PRESETS["kho_nvl"]["filters"]}
    assert f["ngay_qd"].get("keep_empty") and f["nha_cung_cap"].get("keep_empty")
    assert not f["kho"].get("keep_empty") and not f["nhom_nvl"].get("keep_empty")
    sql = P.build_dataset_sql("kho_nvl", "2026-11-23", "2026-11-29")
    assert "NULL::date AS ngay_qd" in sql


def test_kho_nvl_not_in_default_report():
    assert "kho_nvl" in P.PAGE_NAMES and "kho_nvl" not in P.REPORT_PAGES
    assert AnalysisBrief(question="x", dashboard_pages=["kho_nvl"]).dashboard_pages == ["kho_nvl"]


@pytest.mark.parametrize("patch, err", [
    ({"kpis": [{"label": "a", "column": "ton_kho", "agg": "ratio_days"}]}, "ratio thiếu denom"),
    ({"charts": [{"title": "a", "type": "bar", "x": "kho", "y": ["ton_kho"], "line_y": ["khac"]}]}, "line_y"),
    ({"kpis": [{"label": "a", "column": "ton_kho", "format": "percent3"}]}, "format sai"),
])
def test_validate_presets_checks_new_options(monkeypatch, patch, err):
    monkeypatch.setitem(P.PRESETS, "kho_nvl", {**P.PRESETS["kho_nvl"], **patch})
    with pytest.raises(ValueError, match=err):
        P.validate_presets()


# ---------------------------------------------------------------- trang Doanh thu / Nền tảng / Khách hàng

def test_revenue_page_sql_has_discount_cancel_and_payment_rows():
    sql = P.build_dataset_sql("tong_quan", "2026-11-23", "2026-11-29")
    assert "amount_org" in sql and "amount_discount_extra" in sql and "dwh.fact_sale_payments" in sql
    assert "FILTER (WHERE k.is_deleted) AS so_hd_huy" in sql          # tỷ lệ hủy đếm cả bill đã xóa
    assert "SUM(k.final_amount) FILTER (WHERE NOT k.is_deleted) AS doanh_thu" in sql
    f = {x["column"]: x for x in P.PRESETS["tong_quan"]["filters"]}
    assert f["kenh_ban"]["type"] == "buttons"


def test_platform_page_keeps_total_rows_when_platform_selected():
    f = {x["column"]: x for x in P.PRESETS["nen_tang"]["filters"]}
    assert f["nen_tang"].get("keep_empty")
    sql = P.build_dataset_sql("nen_tang", "2026-11-23", "2026-11-29")
    assert "'tong'::text" in sql and "commission_amount" in sql
    assert all(c.get("where") == {"loai": "nt"} for c in P.PRESETS["nen_tang"]["charts"])


def test_customer_page_never_selects_phone_or_membership_id():
    sql = P.build_dataset_sql("hoi_vien", "2026-11-23", "2026-11-29")
    assert "customer_name" in sql
    assert "phone" not in sql and "membership_id" not in sql


@pytest.mark.parametrize("patch, err", [
    ({"charts": [{"title": "a", "type": "waterfall"}]}, "waterfall cần steps"),
    ({"charts": [{"title": "a", "type": "bar", "x": "kho", "y": ["a", "b"], "agg": "ratio",
                  "y_denoms": {"a": "c"}}]}, "ratio thiếu denom"),
    ({"filters": [{"label": "a", "column": "kho", "type": "chips"}]}, "type sai"),
    ({"charts": [{"title": "a", "type": "bar", "x": "kho", "y": ["ton_kho"], "y2": ["khac"]}]}, "y2"),
])
def test_validate_presets_checks_layout_options(monkeypatch, patch, err):
    monkeypatch.setitem(P.PRESETS, "kho_nvl", {**P.PRESETS["kho_nvl"], **patch})
    with pytest.raises(ValueError, match=err):
        P.validate_presets()


def test_main_pages_fit_two_framed_rows():
    # Bố cục theo mẫu: mọi khối là khung cố định, mỗi hàng đủ 12 cột lưới
    for name, rows in {"tong_quan": [[8, 4], [5, 4, 3]], "nen_tang": [[5, 4, 3], [7, 5]],
                       "hoi_vien": [[7, 5], [5, 7]], "kho_nvl": [[7, 5], [7, 5]]}.items():
        charts = P.PRESETS[name]["charts"]
        assert all(c.get("frame") for c in charts), name
        assert [c["span"] for c in charts] == [s for r in rows for s in r], name


def test_template_script_is_valid_javascript(tmp_path):
    # Bắt lỗi cú pháp JS (vd. xuống dòng thật trong chuỗi '...') làm trắng cả trang dashboard
    import shutil
    import subprocess
    from app.agent.tools import dashboard_template as TPL
    node = shutil.which("node")
    if not node:
        pytest.skip("không có node")
    js = tmp_path / "t.js"
    js.write_text(TPL.TEMPLATE.split("<script>")[1].split("</script>")[0], encoding="utf-8")
    r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
