# app/agent/tools/nvl_tools.py
# Tool nvl_report: số liệu KHO NVL (schema nvl) bằng các file SQL viết sẵn app/agent/queries/nvl_*.sql.
# Kỳ do periods.resolve_period tính (LLM chỉ chép cụm thời gian). File SQL đi qua guard.check_template và
# kiểm tra quyền của người hỏi như các tool khác (nvl_raw luôn bị chặn ở guard + permissions).
# Lỗi trả về dạng chữ để LLM tự xử lý, không làm sập lượt chạy.

import logging
from typing import Literal, Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from app.agent.business_config import load_thresholds
from app.agent.periods import Period, PeriodError, resolve_period
from app.agent.permissions import PermissionDenied
from app.agent.tools._queries import QueryFailed, partial_note, run_template_file
from app.agent.tools.sql_tools import _caller, _cell

logger = logging.getLogger(__name__)

# Tham số tên dùng trong các file nvl_*.sql
NVL_PARAMS = frozenset({"as_of", "warehouse_code", "from_date", "to_date", "min_pct"})
MAX_ROWS = 200
_MAX_OUTPUT_CHARS = 20000

# report -> (file SQL, mô tả cho LLM)
REPORTS: dict[str, tuple[str, str]] = {
    "stock_on_hand": ("nvl_stock_on_hand.sql",
                      "Tồn kho NVL tại ngày gần nhất <= ngày cuối kỳ, của từng kho (cột stock_date)"),
    "waste": ("nvl_waste.sql", "NVL xuất hủy trong kỳ theo kho × NVL, giá trị lớn trước"),
    "usage_variance": ("nvl_usage_variance.sql",
                       "Tiêu hao thực tế so với định mức theo KỲ KIỂM KÊ kết thúc trong kỳ (variance dương = dùng lố)"),
    "purchase_price_alerts": ("nvl_purchase_price_alerts.sql",
                              "Lần mua có giá lệch so với lần mua trước từ ngưỡng % trở lên, hoặc giá = 0"),
    "transfer_pending": ("nvl_transfer_pending.sql",
                         "Phiếu điều chuyển (theo ngày xuất) chưa nhận hoặc lệch số lượng"),
    "bom_coverage": ("nvl_bom_coverage.sql", "Độ phủ định mức: tỉ lệ dòng bán đã trừ được NVL, theo kho"),
    "cost_by_store": ("nvl_cost_by_store.sql", "Chi phí NVL theo định mức theo cửa hàng (để so với doanh thu)"),
}

ReportName = Literal["stock_on_hand", "waste", "usage_variance", "purchase_price_alerts",
                     "transfer_pending", "bom_coverage", "cost_by_store"]


def _fmt(d) -> str:
    return d.strftime("%d/%m/%Y")


def build_params(report: str, p: Period, warehouse_code: Optional[str], min_pct: Optional[float]) -> dict:
    """Bộ tham số cho file SQL của `report`. Hàm thuần để test được."""
    if report == "stock_on_hand":
        return {"as_of": p.end, "warehouse_code": (warehouse_code or "").strip() or None}
    params = {"from_date": p.start, "to_date": p.end}
    if report == "purchase_price_alerts":
        params["min_pct"] = min_pct
    return params


OVER = "VƯỢT mức cho phép"
WITHIN = "trong mức cho phép"
NOT_RATED = "không đánh giá được (định mức = 0)"


def mark_usage_variance(rows: list[dict], allowed_pct: float) -> tuple[list[dict], dict[str, int]]:
    """Đánh dấu từng dòng (kho × NVL × kỳ kiểm kê) của usage_variance theo mức hao hụt cho phép.

    Chỉ chiều DÙNG LỐ: variance_pct > allowed_pct là vượt; dùng ít hơn định mức (âm) là trong mức.
    variance_pct NULL (định mức = 0) thì không đánh giá. Dòng vượt đưa lên đầu, giữ thứ tự gốc trong mỗi nhóm.
    Hàm thuần để test được. Trả (các dòng có thêm cột danh_gia, đếm theo từng loại)."""
    out = []
    for r in rows:
        vp = r.get("variance_pct")
        mark = NOT_RATED if vp is None else (OVER if float(vp) > allowed_pct else WITHIN)
        out.append({**r, "danh_gia": mark})
    rank = {OVER: 0, WITHIN: 1, NOT_RATED: 2}
    out.sort(key=lambda r: rank[r["danh_gia"]])
    counts = {m: sum(1 for r in out if r["danh_gia"] == m) for m in rank}
    return out, counts


def _pct_from(given: Optional[float], configured: Optional[float]) -> tuple[Optional[float], str]:
    """Ngưỡng % dùng cho lượt này: người hỏi nói thì dùng (nguồn 'theo câu hỏi'), không thì lấy cấu hình."""
    if given is not None:
        return given, "theo câu hỏi"
    return configured, "theo config/thresholds.yaml"


def format_rows(rows: list[dict], truncated: bool) -> str:
    if not rows:
        return "Không có dòng dữ liệu nào."
    columns = list(rows[0].keys())
    lines = [" | ".join(columns)]
    lines += [" | ".join(_cell(r.get(c)) for c in columns) for r in rows]
    if truncated:
        lines.append(f"(đã cắt, chỉ hiển thị {MAX_ROWS} dòng đầu; hãy thu hẹp kỳ hoặc tự viết SELECT có lọc)")
    text = "\n".join(lines)
    if len(text) > _MAX_OUTPUT_CHARS:
        text = text[:_MAX_OUTPUT_CHARS] + "\n(đã cắt bớt vì kết quả quá dài)"
    return text


@tool
async def nvl_report(
    report: ReportName,
    period_text: str,
    config: RunnableConfig,
    warehouse_code: Optional[str] = None,
    min_pct: Optional[float] = None,
    allowed_pct: Optional[float] = None,
) -> str:
    """Số liệu KHO NGUYÊN VẬT LIỆU (schema nvl) bằng SQL viết sẵn.

    report:
      - stock_on_hand: tồn kho tại ngày gần nhất <= ngày cuối kỳ của từng kho; warehouse_code (tuỳ chọn) lọc một kho.
      - waste: xuất hủy trong kỳ theo kho × NVL.
      - usage_variance: dùng thực tế vs định mức theo kỳ kiểm kê kết thúc trong kỳ. Mỗi dòng được đánh giá theo
        mức hao hụt cho phép (% số lượng của từng NVL, chỉ chiều dùng lố): để trống allowed_pct thì dùng mức chủ
        doanh nghiệp đặt trong config/thresholds.yaml; chỉ truyền allowed_pct khi người hỏi nói mức khác
        ("hao hụt quá 5%" -> 5).
      - purchase_price_alerts: giá mua lệch mạnh so với lần trước (tăng hoặc giảm) hoặc giá 0. min_pct là số
        phần trăm (20 = 20%). Để trống thì dùng ngưỡng chủ doanh nghiệp đặt trong config/thresholds.yaml; chỉ
        truyền min_pct khi người hỏi nói ngưỡng khác ("lệch trên 30%" -> 30).
      - transfer_pending: phiếu điều chuyển chưa nhận / lệch số lượng (theo ngày xuất).
      - bom_coverage: độ phủ định mức theo kho.
      - cost_by_store: chi phí NVL định mức theo cửa hàng.
    period_text giữ nguyên cụm người dùng nói ("tháng 11", "hôm qua", "từ 01/11/2026 đến 15/11/2026");
    không tự tính ngày. "Tồn kho hiện tại" thì dùng "hôm nay".
    """
    user_id, role = _caller(config)
    if report not in REPORTS:
        return f"report không hợp lệ: {report!r}. Có: {', '.join(REPORTS)}."
    pct_source = ""
    if report == "purchase_price_alerts":
        if min_pct is not None and min_pct <= 0:
            return "min_pct phải là số phần trăm lớn hơn 0 (vd 20 = lệch từ 20%)."
        # load_thresholds đọc lại file khi file đổi, nên đổi ngưỡng không cần restart
        min_pct, pct_source = _pct_from(min_pct, load_thresholds().purchase_price_change_pct)
        if min_pct is None:
            return ("Chưa đặt ngưỡng lệch giá mua (nvl.purchase_price_change_pct trong config/thresholds.yaml). "
                    "Gọi lại tool và truyền min_pct (số phần trăm, vd 20), hoặc hỏi người dùng muốn ngưỡng bao nhiêu.")
    allowed_source = ""
    if report == "usage_variance":
        if allowed_pct is not None and allowed_pct <= 0:
            return "allowed_pct phải là số phần trăm lớn hơn 0 (vd 3 = hao hụt cho phép 3%)."
        allowed_pct, allowed_source = _pct_from(allowed_pct, load_thresholds().usage_variance_allowed_pct)
    try:
        p = resolve_period(period_text)
    except PeriodError as e:
        return f"Không xác định được khoảng thời gian: {e}"

    file, title = REPORTS[report]
    try:
        rows, truncated = await run_template_file(
            file, build_params(report, p, warehouse_code, min_pct), NVL_PARAMS,
            role=role, user_id=user_id, max_rows=MAX_ROWS,
        )
    except PermissionDenied as e:
        return f"Không có quyền xem số liệu kho này: {e}"
    except QueryFailed as e:
        return f"Không lấy được số liệu kho: {e}."

    if report == "stock_on_hand":
        head = f"{title}. Ngày cuối kỳ: {_fmt(p.end)}."
    else:
        head = f"{title}. Kỳ: {p.label}."
    lines = [head]
    if report != "stock_on_hand" and (n := partial_note(p)):
        lines.append(n)
    if report == "purchase_price_alerts":
        lines.append(f"Ngưỡng: giá lệch so với lần mua trước từ {min_pct:g}% trở lên ({pct_source}), hoặc giá = 0.")
    if report == "usage_variance" and rows:
        if allowed_pct is None:
            lines.append("Chưa đặt mức hao hụt cho phép (nvl.usage_variance_allowed_pct trong config/thresholds.yaml) "
                         "nên không đánh giá vượt/không vượt; chỉ nêu số chênh lệch, không kết luận thất thoát.")
        else:
            rows, c = mark_usage_variance(rows, allowed_pct)
            lines.append(
                f"Hao hụt cho phép: dùng lố tối đa {allowed_pct:g}% so với định mức ({allowed_source}), "
                "tính theo % số lượng của từng NVL; dùng ít hơn định mức không coi là vượt.")
            lines.append(
                f"Kết quả: {c[OVER]} dòng (kho × NVL) {OVER}, {c[WITHIN]} dòng {WITHIN}, "
                f"{c[NOT_RATED]} dòng {NOT_RATED}."
                + (" Số đếm chỉ tính trên các dòng đã lấy (kết quả bị cắt)." if truncated else ""))
    lines.append(format_rows(rows, truncated))
    return "\n".join(lines)
