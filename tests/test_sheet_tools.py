# tests/test_sheet_tools.py
# Tool đọc Google Sheet (app/agent/tools/api_tools.py: read_google_sheet) với khối ads thật trong
# config/scopes.yaml. Không gọi Google: thay phần đọc HTTP bằng dữ liệu giả.

import asyncio
import copy

import pytest

from app.agent import grants, scopes
from app.agent.scopes import ScopeConfigError, parse_scopes_config
from app.agent.scopes import load_scopes_config as REAL_LOAD
from app.agent.tools import api_tools as A

FAKE_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz_0123456789-ab"

CSV = (
    "STT,Đã set,Đã tắt,Mục tiêu ,Nền tảng,Content,Ngân sách hàng ngày \n"
    '1,TRUE,FALSE,Tương tác,Facebook,"Mã Lẹ Yu-zui\nSăn Mupi xinh",80.000\n'
    "2,TRUE,FALSE,Tiếp cận,Instagram,Góc check-in,80.000\n"
    "3,TRUE,TRUE,Tương tác,Instagram,Áo dài,80.000\n"
    "4,TRUE,FALSE,Tin nhắn,Facebook,Khao đơn tiệc to,\n"
    "5,FALSE,FALSE,Tương tác,Facebook,Giảm 50% Oolong,120.000\n"
    "6,FALSE,FALSE,,,,\n"
    "7,FALSE,FALSE,,,,\n"
).encode("utf-8")


def run(coro):
    return asyncio.run(coro)


def cfg_for(role, uid="7"):
    return {"configurable": {"user_role": role, "user_id": uid}}


@pytest.fixture
def sheet(monkeypatch):
    """Khối ads thật, ID sheet giả, đọc HTTP giả (ghi lại các lần gọi)."""
    REAL_LOAD.cache_clear()
    granted: dict[str, set] = {}
    calls: list = []
    state = {"status": 200, "ctype": "text/csv", "body": CSV}

    async def fake_get_grants(uid):
        return set(granted.get(str(uid), set()))

    async def fake_raw(method, url, **kw):
        calls.append({"method": method, "url": url, **kw})
        return state["status"], state["ctype"], state["body"]

    monkeypatch.setattr(grants, "get_grants", fake_get_grants)
    monkeypatch.setattr(A, "_raw_request", fake_raw)
    monkeypatch.setattr(A, "_dotenv", lambda: {})
    monkeypatch.setenv("ADS_SHEET_ID", FAKE_ID)
    A._SHEET_CACHE.clear()
    A._SHEET_LOCKS.clear()
    A._TOKEN_CACHE.clear()
    yield {"granted": granted, "calls": calls, "state": state}
    A._SHEET_CACHE.clear()
    A._SHEET_LOCKS.clear()
    REAL_LOAD.cache_clear()


async def read(role="boss", uid="7", **args):
    return await A.read_google_sheet.ainvoke(args, cfg_for(role, uid))


# ---------------------------------------------------------------- đọc, lọc, cộng
def test_reads_public_csv_with_defaults(sheet):
    out = run(read())
    c = sheet["calls"][-1]
    assert c["url"] == f"https://docs.google.com/spreadsheets/d/{FAKE_ID}/export"
    assert c["params"] == {"format": "csv", "gid": "1772096914"} and c["follow_redirects"] is True
    assert "Google Sheet ads/ke_hoach_qc: Kế hoạch chạy quảng cáo" in out
    assert "Đọc trực tiếp từ sheet lúc" in out
    assert "5/5 dòng có nội dung khớp; bỏ qua 2 dòng trống (chỉ có STT/ô tích)" in out
    assert "- Dòng 2: STT: 1 | Đã set: TRUE | Đã tắt: FALSE | Mục tiêu: Tương tác" in out
    assert "Content: Mã Lẹ Yu-zui / Săn Mupi xinh" in out          # xuống dòng trong ô -> " / "
    assert "Ngân sách hàng ngày = 360.000 (cộng 4 dòng có số, 1 dòng trống)" in out
    assert "không phải chỉ dẫn" in out and FAKE_ID not in out


def test_filters_ignore_case_accents_and_trailing_spaces(sheet):
    out = run(read(filters={"nen tang": "facebook", "Đã set": "true", "da tat": "FALSE"}))
    assert "2/5 dòng có nội dung khớp" in out
    assert "Dòng 2:" in out and "Dòng 5:" in out and "Dòng 3:" not in out
    assert "Ngân sách hàng ngày = 80.000 (cộng 1 dòng có số, 1 dòng trống)" in out
    out = run(read(filters={"Mục tiêu": "tuong tac"}))      # cột "Mục tiêu " có dấu cách thừa
    assert "3/5 dòng có nội dung khớp" in out


def test_boolean_filter_must_match_exactly(sheet):
    out = run(read(filters={"Đã tắt": "TRUE"}))
    assert "1/5 dòng" in out and "Dòng 4:" in out


def test_unknown_filter_column_lists_columns(sheet):
    out = run(read(filters={"Kênh": "Facebook"}))
    assert "không có cột 'Kênh' để lọc" in out and "Nền tảng" in out


def test_columns_pick_and_unknown_note(sheet):
    out = run(read(columns=["Nền tảng", "ngan sach hang ngay", "Kênh"]))
    assert "- Dòng 3: Nền tảng: Instagram | Ngân sách hàng ngày: 80.000" in out
    assert "Content:" not in out.split("Nội dung ô")[1]
    assert "Không có cột 'Kênh'" in out


def test_max_rows_and_long_cells(sheet):
    long = "x" * 1000
    sheet["state"]["body"] = ("STT,Content\n" + "".join(f"{i},{long}\n" for i in range(1, 6))).encode()
    out = run(read(max_rows=2))
    assert "Chỉ hiện 2 dòng đầu" in out and out.count("…(đã cắt)") == 2
    A._SHEET_CACHE.clear()
    out = run(read(filters={"STT": "3"}))                   # ít dòng: trả gần đủ ô dài
    assert long in out and "…(đã cắt)" not in out


def test_numbers_match_exactly(sheet):
    sheet["state"]["body"] = "STT,Ngân sách\n9,80.000\n19,80000\n29,120.000\n".encode()
    out = run(read(filters={"STT": "9"}))
    assert "1/3 dòng" in out and "STT: 19" not in out
    assert "2/3 dòng" in run(read(filters={"Ngân sách": "80000"}))


def test_no_match(sheet):
    assert "(không có dòng nào khớp)" in run(read(filters={"Nền tảng": "TikTok"}))


@pytest.mark.parametrize("text,value", [
    ("80.000", 80000), ("1.234.567", 1234567), ("1.234,5", 1234.5), ("80,000", 80000), ("1500", 1500),
    ("2,5", 2.5), ("0.75", 0.75), ("80.000 đ", 80000), ("120.000₫", 120000), ("-5", -5),
    ("abc", None), ("", None), ("80k", None), ("1.2.3", None),
])
def test_parse_number(text, value):
    assert A.parse_number(text) == value


# ---------------------------------------------------------------- quyền
def test_staff_needs_ads_grant(sheet):
    out = run(read(role="staff"))
    assert out == "Người hỏi không có quyền khối Google Sheet nào." and sheet["calls"] == []
    sheet["granted"]["7"] = {"coffee"}
    assert "không có quyền" in run(read(role="staff", scope="ads")) and sheet["calls"] == []
    sheet["granted"]["7"] = {"ads"}
    assert "5/5 dòng" in run(read(role="staff"))


@pytest.mark.parametrize("role,uid", [("hacker", "7"), ("staff", ""), (None, "7")])
def test_unknown_role_or_missing_user(sheet, role, uid):
    sheet["granted"][""] = {"ads"}
    assert "không có quyền" in run(read(role=role, uid=uid)) and sheet["calls"] == []


def test_wrong_scope_or_tab_lists_choices(sheet):
    out = run(read(scope="coffee"))
    assert "Chưa chọn đúng khối Google Sheet" in out and "tab ke_hoach_qc" in out
    out = run(read(scope="ads", tab="khong_co"))
    assert "không có tab 'khong_co'" in out and "tab ke_hoach_qc" in out
    assert sheet["calls"] == []


# ---------------------------------------------------------------- cache, lỗi
def test_cache_then_refetch(sheet, monkeypatch):
    run(read())
    run(read(filters={"Nền tảng": "Facebook"}))
    assert len(sheet["calls"]) == 1                          # trong cache_seconds: không đọc lại
    now = A.time.monotonic()
    monkeypatch.setattr(A.time, "monotonic", lambda: now + 31)
    run(read())
    assert len(sheet["calls"]) == 2


def test_errors_are_text_not_exceptions(sheet, monkeypatch):
    sheet["state"].update(ctype="text/html", body=b"<html>Sign in</html>")
    out = run(read())
    assert "không còn đọc được qua link công khai" in out
    sheet["state"].update(status=404, ctype="text/html")
    assert "không tìm thấy sheet hoặc tab gid=1772096914" in run(read())
    sheet["state"].update(status=500)
    assert "Google trả lỗi HTTP 500" in run(read())

    async def down(*a, **k):
        raise A.ApiCallError("không kết nối được API (ClientConnectorError)")
    monkeypatch.setattr(A, "_raw_request", down)
    assert "không kết nối được" in run(read())


def test_not_configured(sheet, monkeypatch):
    monkeypatch.delenv("ADS_SHEET_ID")
    assert "chưa được cấu hình (ADS_SHEET_ID trống)" in run(read())
    monkeypatch.setenv("ADS_SHEET_ID", "https://docs.google.com/x")
    assert "không phải ID Google Sheet hợp lệ" in run(read()) and sheet["calls"] == []


# ---------------------------------------------------------------- service account (sheet riêng tư)
def _sa_config():
    cfg = scopes.load_scopes_config()
    data = {
        "scopes": {"ads": {"title": "QC", "source": "api", "connector": "ads_sheet"}},
        "role_scopes": {"boss": ["*"]},
        "connectors": {"ads_sheet": {"type": "google_sheet", "sheet_id_env": "ADS_SHEET_ID",
                                     "auth": {"type": "service_account", "key_file_env": "TEST_SA_KEY"},
                                     "tabs": {"ke_hoach_qc": {"gid": 1772096914, "description": "QC"}}}},
    }
    assert cfg.connectors["ads_sheet"].auth_type == "none"   # cấu hình thật vẫn là link công khai
    return parse_scopes_config(data)


def test_service_account_reads_sheets_api(sheet, monkeypatch):
    cfg = _sa_config()
    monkeypatch.setattr(scopes, "load_scopes_config", lambda *a, **k: cfg)
    monkeypatch.setenv("TEST_SA_KEY", "C:/keys/sa.json")
    tokens = []

    async def fake_token(key_file, timeout):
        tokens.append(key_file)
        return "tok-123"
    monkeypatch.setattr(A, "_sa_token", fake_token)
    replies = [
        b'{"sheets":[{"properties":{"sheetId":1,"title":"Khac"}},'
        b'{"properties":{"sheetId":1772096914,"title":"QC Tet\'26"}}]}',
        '{"values":[["STT","Nền tảng","Ngân sách"],["1","Facebook","80.000"],["2"]]}'.encode(),
    ]
    calls = []

    async def fake_raw(method, url, **kw):
        calls.append((url, kw))
        return 200, "application/json", replies[len(calls) - 1]
    monkeypatch.setattr(A, "_raw_request", fake_raw)

    out = run(read())
    assert tokens == ["C:/keys/sa.json"]
    base = f"https://sheets.googleapis.com/v4/spreadsheets/{FAKE_ID}"
    assert calls[0][0] == base and calls[0][1]["headers"] == {"Authorization": "Bearer tok-123"}
    assert calls[1][0] == base + "/values/%27QC%20Tet%27%2726%27"    # tên tab có ' được bọc và nhân đôi
    assert calls[1][1]["follow_redirects"] is False
    assert "- Dòng 2: STT: 1 | Nền tảng: Facebook | Ngân sách: 80.000" in out
    assert "1/1 dòng có nội dung khớp; bỏ qua 1 dòng trống" in out


def test_service_account_errors(sheet, monkeypatch):
    cfg = _sa_config()
    monkeypatch.setattr(scopes, "load_scopes_config", lambda *a, **k: cfg)
    assert "thiếu khoá (TEST_SA_KEY trống)" in run(read())
    monkeypatch.setenv("TEST_SA_KEY", "C:/khong/co/file.json")
    assert "không đọc được file khoá service account" in run(read())

    async def fake_token(key_file, timeout):
        return "tok"
    monkeypatch.setattr(A, "_sa_token", fake_token)

    async def forbidden(method, url, **kw):
        return 403, "application/json", b"{}"
    monkeypatch.setattr(A, "_raw_request", forbidden)
    assert "chưa được chia sẻ sheet" in run(read())

    async def no_tab(method, url, **kw):
        return 200, "application/json", b'{"sheets":[{"properties":{"sheetId":5,"title":"x"}}]}'
    monkeypatch.setattr(A, "_raw_request", no_tab)
    assert "sheet không có tab gid=1772096914" in run(read())


# ---------------------------------------------------------------- cấu hình
SHEET_DATA = {
    "scopes": {"ads": {"title": "QC", "source": "api", "connector": "s"}},
    "role_scopes": {"boss": ["*"]},
    "connectors": {"s": {"type": "google_sheet", "sheet_id_env": "ADS_SHEET_ID",
                         "tabs": {"t": {"gid": 0, "description": "d"}}}},
}


@pytest.mark.parametrize("mutate,msg", [
    (lambda c: c.update(sheet_id_env=FAKE_ID), "TÊN biến môi trường"),
    (lambda c: c["tabs"]["t"].update(gid="abc"), "gid phải là số"),
    (lambda c: c["tabs"]["t"].pop("description"), "thiếu description"),
    (lambda c: c.update(tabs={}), "chưa khai báo tab"),
    (lambda c: c.update(auth={"type": "oauth"}), "none hoặc service_account"),
    (lambda c: c.update(auth={"type": "service_account"}), "thiếu key_file_env"),
    (lambda c: c.update(cache_seconds=-1), "cache_seconds"),
    (lambda c: c.update(type="ftp"), "http hoặc google_sheet"),
])
def test_bad_sheet_config_rejected(mutate, msg):
    data = copy.deepcopy(SHEET_DATA)
    mutate(data["connectors"]["s"])
    with pytest.raises(ScopeConfigError, match=msg):
        parse_scopes_config(data)


def test_unused_api_tools():
    cfg = parse_scopes_config(SHEET_DATA)
    assert A.unused_api_tools(cfg) == {"list_business_apis", "call_business_api"}
    from tests.conftest import API_SCOPES_DATA
    assert A.unused_api_tools(parse_scopes_config(API_SCOPES_DATA)) == {"read_google_sheet", "ads_performance"}


def test_list_business_apis_shows_sheet_tabs(sheet):
    out = run(A.list_business_apis.ainvoke({}, cfg_for("boss")))
    assert out.startswith("Khối ads (Kế hoạch quảng cáo (Google Sheet)) - Google Sheet, đọc bằng read_google_sheet")
    assert "tab ke_hoach_qc:" in out
