# app/agent/tools/dashboard_presets.py
# Bố cục mẫu (preset) và bảng màu (theme) của dashboard.
#
# Báo cáo NYNA gồm 5 trang theo mẫu (REPORT_PAGES):
#   tong_quan  - Tổng quan doanh thu NYNA      cua_hang - Cửa hàng
#   nen_tang   - Nền tảng                         san_pham - Sản phẩm
#   hanh_vi    - Hành vi khách hàng
# Thêm 3 trang bổ sung: hoi_vien (khách hàng & hội viên), don_online (đơn online & đối tác),
#   kho_nvl (kho nguyên vật liệu: tồn kho, nhập mua, tiêu hao định mức, hủy; schema nvl).
#
# Cách dùng (tool gọi; LLM chỉ chọn trang + khoảng ngày):
#     payload = build_report("2026-11-02", "2026-11-08", run_query,
#                            logo=dashboard_template.logo_data_uri("nyna.png"),
#                            generated=..., expires=...)
#     html = dashboard_template.render_html(payload)
# run_query(sql) -> (columns, rows). Các trang dùng chung SQL chỉ truy vấn một lần.
# Một trang lẻ: build_dataset_sql(name, d_from, d_to) + build_dashboard(name, cols, rows).
#
# Quy ước dataset: mỗi dòng ở mức chi tiết, số đo phải CỘNG ĐƯỢC.
#  - `ky`     : 'nay' (kỳ này) | 'truoc' (kỳ trước, cùng độ dài, liền trước) | 'cu' (lịch sử cũ hơn,
#               chỉ dùng cho khối scope='all', vd. biểu đồ theo tuần);
#  - `ngay_qd`: ngày đã quy đổi về kỳ này (kỳ trước dịch tới n ngày) -> lọc ngày và trục ngày
#               tự khớp kỳ này / kỳ trước theo từng ngày;
#  - chỉ số không cộng được (AOV, số món/đơn, tỉ lệ...) khai báo agg="ratio" + denom.
# Trình duyệt tự lọc và cộng gộp theo bộ lọc, không gọi lại server.

from __future__ import annotations

import copy
import math
from datetime import date, datetime, timedelta

MAX_PERIOD_DAYS = 92          # kỳ dài nhất (kỳ trước cũng dài bằng)
MAX_DATASET_ROWS = 60_000     # số dòng tối đa của một dataset trang mẫu (create_dashboard cũng dùng);
                              # trang Sản phẩm (ngày × cửa hàng × nền tảng × món) cả tháng đã quá 20.000
CUSTOM_DATASET_ROWS = 10_000  # số dòng tối đa của dataset_sql tự viết (một tab)
HISTORY_WEEKS = 4             # biểu đồ "theo tuần" lấy ít nhất 4 tuần gần nhất

HOURS = [f"{h:02d}:00" for h in range(24)]
CA_LIST = ["Sáng (5–10h)", "Ngày (10–22h)", "Đêm (22–5h)"]
CA_HOURS = {"Sáng": 5, "Ngày": 12, "Đêm": 7}   # số giờ của mỗi khung, để tính "trung bình mỗi giờ"

# Màu: [sáng, tối]. number_style: 'en' -> 24.74M, 7,712,054 ; 'vi' -> 24,74 tr, 7.712.054
THEMES = {
    "default": {
        "brand": ["#1F6F6B", "#4FB3AC"],
        "prev": ["#A6A6A6", "#7D8A84"],
        "title": None,
        "heat": None,
        "number_style": "vi",
        "series_colors": {},
    },
    "nyna": {
        "brand": ["#C8202B", "#E5535C"],
        "prev": ["#F0A3A8", "#9C5A5E"],
        "title": None,
        "heat": ["#C8202B", "#E5535C"],
        "number_style": "en",
        # Khớp theo tiền tố của giá trị cột color_by
        "series_colors": {
            "Sáng": ["#E8A33D", "#F0B95C"],
            "Ngày": ["#5B8DB8", "#7FAAD0"],
            "Đêm": ["#1F3A5F", "#6C8FC4"],
            "Grab": ["#00B14F", "#3DD17F"],
            "GRAB": ["#00B14F", "#3DD17F"],
            "XANH": ["#0F9BA8", "#3CC3CF"],
            "Shopee": ["#EE4D2D", "#F57A60"],
            "Xanh": ["#0F9BA8", "#3CC3CF"],
            "Be": ["#F5B800", "#FFD24D"],
            "Mới": ["#1B7F3B", "#5CC27E"],
            "Quay lại": ["#C8202B", "#E5535C"],
            "Vãng lai": ["#A6A6A6", "#7D8A84"],
        },
    },
}

COLUMN_LABELS = {
    "ngay_qd": "Ngày", "thu": "Thứ", "gio": "Giờ", "ca": "Khung giờ", "tuan": "Tuần",
    "cua_hang": "Cửa hàng", "nen_tang": "Nền tảng", "khu_vuc": "Khu vực",
    "doanh_thu": "Doanh thu Net", "so_don": "Số đơn", "so_mon": "Số món",
    "mon": "Món", "nhom_mon": "Nhóm món", "so_luong": "Số lượng", "giam_gia": "Giảm giá", "gia_von": "Giá vốn",
    "nhom_khach": "Nhóm khách", "hang_the": "Hạng thẻ", "tan_suat": "Tần suất mua",
    "so_khach": "Số khách HV", "so_khach_moi": "Khách mới", "so_don_hv": "Đơn hội viên",
    "doanh_thu_hv": "Doanh thu hội viên",
    "so_don_huy": "Đơn hủy", "gmv": "GMV", "km_quan": "KM quán chịu", "km_doi_tac": "KM đối tác chịu",
    "phut_xac_nhan": "Tổng phút xác nhận",
    "so_don_co_xac_nhan": "Đơn có giờ xác nhận",
    "kho": "Kho", "nhom_nvl": "Nhóm NVL", "nha_cung_cap": "Nhà cung cấp", "nvl": "Nguyên vật liệu",
    "gia_tri_nhap": "Nhập mua", "sl_nhap": "SL nhập (ĐV chính)", "tieu_hao_dm": "Tiêu hao định mức",
    "gia_tri_huy": "Giá trị hủy", "ton_kho": "Tồn kho", "ton_am": "NVL tồn âm",
    "kenh_ban": "Kênh bán", "phuong_thuc": "Phương thức thanh toán", "so_tien_tt": "Số tiền",
    "dt_gop": "Doanh thu gộp", "gg_mon": "Giảm giá món", "gg_hd": "Giảm giá hóa đơn", "gg_khac": "Khác",
    "so_hd_tong": "Hóa đơn (gồm hủy)", "so_hd_huy": "Hóa đơn hủy",
    "hoa_hong": "Hoa hồng", "thuc_nhan": "Thực nhận", "doanh_thu_tong": "Tổng doanh thu",
    "so_khach_quay_lai": "Khách quay lại", "so_don_vl": "Đơn vãng lai", "doanh_thu_vl": "Doanh thu vãng lai",
    "khach_hang": "Khách hàng", "doanh_thu_kh": "Doanh thu", "so_don_kh": "Hóa đơn", "ngay_gan_nhat": "Gần nhất",
}

# --------------------------------------------------------------------------------------
# SQL mẫu. Token được thay bằng literal ngày đã kiểm kiểu (không nhận chuỗi tùy ý):
#   __D_FROM__/__D_TO__ kỳ này; __P_FROM__ đầu kỳ trước; __N__ số ngày mỗi kỳ;
#   __H_FROM__ đầu dữ liệu lịch sử (căn đủ tuần, >= HISTORY_WEEKS tuần, phủ cả kỳ trước).
# Giờ quy về Asia/Ho_Chi_Minh.
# --------------------------------------------------------------------------------------
_PERIOD_CTE = """r AS (
  SELECT __D_FROM__ AS d_from, __D_TO__ AS d_to, __P_FROM__ AS p_from, __N__ AS n
)"""

# Dùng chung cho trang Tổng quan, Cửa hàng, Hành vi khách hàng.
_BAN_HANG_SQL = "WITH " + _PERIOD_CTE + """,
b AS (
  SELECT s.sale_key, s.store_key, s.channel_key, s.tran_date, s.final_amount,
         EXTRACT(HOUR FROM s.tran_ts AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS h
  FROM dwh.fact_sales s CROSS JOIN r
  WHERE NOT s.is_deleted
    AND s.tran_date BETWEEN r.p_from AND r.d_to
),
i AS (
  SELECT it.sale_key, SUM(it.quantity) AS so_mon
  FROM dwh.fact_sale_items it
  JOIN b ON b.sale_key = it.sale_key
  GROUP BY it.sale_key
)
SELECT
  CASE WHEN b.tran_date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
  CASE WHEN b.tran_date >= r.d_from THEN b.tran_date ELSE b.tran_date + r.n END AS ngay_qd,
  EXTRACT(ISODOW FROM b.tran_date)::int AS thu_stt,
  (ARRAY['T2','T3','T4','T5','T6','T7','CN'])[EXTRACT(ISODOW FROM b.tran_date)::int] AS thu,
  CASE WHEN b.h IS NULL THEN 'Không rõ' ELSE lpad(b.h::text, 2, '0') || ':00' END AS gio,
  CASE WHEN b.h IS NULL THEN 'Không rõ giờ'
       WHEN b.h BETWEEN 5 AND 9 THEN 'Sáng (5–10h)'
       WHEN b.h BETWEEN 10 AND 21 THEN 'Ngày (10–22h)'
       ELSE 'Đêm (22–5h)' END AS ca,
  st.store_name AS cua_hang,
  CASE WHEN ch.channel_key = -1 THEN 'Không xác định'
       ELSE COALESCE(NULLIF(ch.source_name, ''), NULLIF(ch.channel, ''), ch.source_id) END AS nen_tang,
  COALESCE(NULLIF(st.pos_city_name, ''), 'Chưa rõ') AS khu_vuc,
  SUM(b.final_amount) AS doanh_thu,
  COUNT(*) AS so_don,
  SUM(COALESCE(i.so_mon, 0)) AS so_mon
FROM b
CROSS JOIN r
JOIN dwh.dim_store st ON st.store_key = b.store_key
JOIN dwh.v_channel ch ON ch.channel_key = b.channel_key
LEFT JOIN i ON i.sale_key = b.sale_key
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9
ORDER BY 2"""

# Trang Nền tảng chỉ lấy các nền tảng giao hàng (theo source_id trong dwh.v_channel):
#   10000232 = GRABFOOD, 10000169 = ShopeeFood, SOURCE-KAQK = XANH SM.
# Thêm / bớt nền tảng: sửa danh sách này (chỉ dùng mã cố định, không lấy từ người dùng).
NEN_TANG_SOURCE_IDS = ("10000232", "10000169", "SOURCE-KAQK")
_NEN_TANG_IN = ", ".join("'" + s.replace("'", "''") + "'" for s in NEN_TANG_SOURCE_IDS)

# Kênh bán (bộ lọc trang Doanh thu): nền tảng giao hàng = NEN_TANG_SOURCE_IDS; các nguồn dưới đây = "Dịch vụ
# khác" (khớp source_id hoặc source_name của dwh.v_channel); còn lại = "Tại cửa hàng".
# CẦN ĐỐI CHIẾU với: SELECT source_id, channel, source_name FROM dwh.v_channel.
DICH_VU_KHAC_SOURCES = ("APP_BRAND_4A8I",)
_DVK_IN = ", ".join("'" + s.replace("'", "''") + "'" for s in DICH_VU_KHAC_SOURCES)

# Trang Nền tảng: kỳ này + kỳ trước (cùng độ dài, liền trước). Mỗi dòng bán gắn vào kỳ qua bảng độ lùi o:
# ngay_qd = ngày bán + độ lùi phải rơi vào kỳ này (kỳ trước dịch tới n ngày để khớp từng ngày).
# Hai loại dòng (cột loai):
#   'nt'   bill của nền tảng giao hàng theo ngày × giờ × cửa hàng × nền tảng: doanh thu, đơn, hoa hồng
#          (fact_sales.commission_amount), thực nhận = doanh thu − hoa hồng;
#   'tong' doanh thu MỌI kênh theo ngày × cửa hàng (nen_tang để trống) -> tỷ trọng trên tổng doanh thu.
_NEN_TANG_SQL = "WITH " + _PERIOD_CTE + """,
o AS (
  SELECT * FROM (VALUES ('nay', 0), ('truoc', __N__)) v(ky, lui)
),
b AS (
  SELECT s.store_key, s.tran_date, s.final_amount, COALESCE(s.commission_amount, 0) AS hoa_hong,
         EXTRACT(HOUR FROM s.tran_ts AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS h,
         ch.source_id IN (__NEN_TANG_IN__) AS la_nt,
         COALESCE(NULLIF(ch.source_name, ''), NULLIF(ch.channel, ''), ch.source_id) AS nen_tang
  FROM dwh.fact_sales s CROSS JOIN r
  JOIN dwh.v_channel ch ON ch.channel_key = s.channel_key
  WHERE NOT s.is_deleted
    AND s.tran_date BETWEEN r.p_from AND r.d_to
),
x AS (
  SELECT o.ky, b.tran_date + o.lui AS ngay_qd, st.store_name AS cua_hang,
         COALESCE(NULLIF(st.pos_city_name, ''), 'Chưa rõ') AS khu_vuc,
         CASE WHEN b.h IS NULL THEN 'Không rõ' ELSE lpad(b.h::text, 2, '0') || ':00' END AS gio,
         b.nen_tang, b.la_nt, b.final_amount, b.hoa_hong
  FROM b
  CROSS JOIN r
  JOIN o ON b.tran_date + o.lui BETWEEN r.d_from AND r.d_to
  JOIN dwh.dim_store st ON st.store_key = b.store_key
)
SELECT 'nt'::text AS loai, x.ky, x.ngay_qd, x.cua_hang, x.nen_tang, x.khu_vuc, x.gio,
       SUM(x.final_amount) AS doanh_thu,
       COUNT(*) AS so_don,
       SUM(x.hoa_hong) AS hoa_hong,
       SUM(x.final_amount - x.hoa_hong) AS thuc_nhan,
       NULL::numeric AS doanh_thu_tong
FROM x
WHERE x.la_nt
GROUP BY 1, 2, 3, 4, 5, 6, 7
UNION ALL
SELECT 'tong'::text, x.ky, x.ngay_qd, x.cua_hang, NULL::text, x.khu_vuc, NULL::text,
       NULL, NULL, NULL, NULL, SUM(x.final_amount)
FROM x
GROUP BY 1, 2, 3, 4, 5, 6, 7
ORDER BY 3""".replace("__NEN_TANG_IN__", _NEN_TANG_IN)

# Trang Doanh thu. Hai loại dòng (cột loai):
#   'hd' bill theo ngày × giờ × cửa hàng × kênh bán. Bill hợp lệ (NOT is_deleted) cho doanh thu, số hóa đơn,
#        doanh thu gộp và giảm giá; so_hd_tong / so_hd_huy đếm CẢ bill đã xóa (is_deleted) để ra tỷ lệ hủy.
#        Gộp = amount_org; giảm giá món = amount_discount_price + amount_discount_detail; giảm giá hóa đơn =
#        amount_discount_extra; Khác = gộp − 2 khoản giảm − doanh thu thuần (phí dịch vụ, coupon, làm tròn...)
#        để thác nước luôn khớp số. CẦN ĐỐI CHIẾU ý nghĩa các cột giảm giá với iPOS.
#   'tt' số tiền theo phương thức thanh toán (fact_sale_payments.payment_method) của bill hợp lệ.
_DOANH_THU_SQL = "WITH " + _PERIOD_CTE + """,
b AS (
  SELECT s.sale_key, s.store_key, s.channel_key, s.tran_date, s.is_deleted, s.final_amount,
         COALESCE(s.amount_org, s.final_amount) AS gop,
         COALESCE(s.amount_discount_price, 0) + COALESCE(s.amount_discount_detail, 0) AS gg_mon,
         COALESCE(s.amount_discount_extra, 0) AS gg_hd,
         EXTRACT(HOUR FROM s.tran_ts AT TIME ZONE 'Asia/Ho_Chi_Minh')::int AS h
  FROM dwh.fact_sales s CROSS JOIN r
  WHERE s.tran_date BETWEEN r.p_from AND r.d_to
),
k AS (
  SELECT b.*,
         CASE WHEN b.tran_date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
         CASE WHEN b.tran_date >= r.d_from THEN b.tran_date ELSE b.tran_date + r.n END AS ngay_qd,
         st.store_name AS cua_hang,
         CASE WHEN ch.source_id IN (__NEN_TANG_IN__) THEN 'Nền tảng giao hàng'
              WHEN ch.source_id IN (__DVK_IN__) OR ch.source_name IN (__DVK_IN__) THEN 'Dịch vụ khác'
              ELSE 'Tại cửa hàng' END AS kenh_ban
  FROM b
  CROSS JOIN r
  JOIN dwh.dim_store st ON st.store_key = b.store_key
  JOIN dwh.v_channel ch ON ch.channel_key = b.channel_key
)
SELECT 'hd'::text AS loai, k.ky, k.ngay_qd,
       CASE WHEN k.h IS NULL THEN 'Không rõ' ELSE lpad(k.h::text, 2, '0') || ':00' END AS gio,
       k.cua_hang, k.kenh_ban, NULL::text AS phuong_thuc,
       SUM(k.final_amount) FILTER (WHERE NOT k.is_deleted) AS doanh_thu,
       COUNT(*) FILTER (WHERE NOT k.is_deleted) AS so_don,
       SUM(k.gop) FILTER (WHERE NOT k.is_deleted) AS dt_gop,
       SUM(k.gg_mon) FILTER (WHERE NOT k.is_deleted) AS gg_mon,
       SUM(k.gg_hd) FILTER (WHERE NOT k.is_deleted) AS gg_hd,
       SUM(k.gg_mon + k.gg_hd) FILTER (WHERE NOT k.is_deleted) AS giam_gia,
       SUM(k.gop - k.gg_mon - k.gg_hd - k.final_amount) FILTER (WHERE NOT k.is_deleted) AS gg_khac,
       COUNT(*) AS so_hd_tong,
       COUNT(*) FILTER (WHERE k.is_deleted) AS so_hd_huy,
       NULL::numeric AS so_tien_tt
FROM k
GROUP BY 1, 2, 3, 4, 5, 6, 7
UNION ALL
SELECT 'tt'::text, k.ky, k.ngay_qd, NULL::text, k.cua_hang, k.kenh_ban,
       COALESCE(NULLIF(p.payment_method, ''), 'Không rõ'),
       NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
       SUM(p.amount)
FROM k
JOIN dwh.fact_sale_payments p ON p.sale_key = k.sale_key
WHERE NOT k.is_deleted
GROUP BY 1, 2, 3, 4, 5, 6, 7
ORDER BY 3""".replace("__NEN_TANG_IN__", _NEN_TANG_IN).replace("__DVK_IN__", _DVK_IN)

_SAN_PHAM_SQL = "WITH " + _PERIOD_CTE + """,
s AS (
  SELECT s.sale_key, s.store_key, s.channel_key, s.tran_date
  FROM dwh.fact_sales s CROSS JOIN r
  WHERE NOT s.is_deleted
    AND s.tran_date BETWEEN r.p_from AND r.d_to
)
SELECT
  CASE WHEN s.tran_date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
  CASE WHEN s.tran_date >= r.d_from THEN s.tran_date ELSE s.tran_date + r.n END AS ngay_qd,
  st.store_name AS cua_hang,
  COALESCE(NULLIF(st.pos_city_name, ''), 'Chưa rõ') AS khu_vuc,
  CASE WHEN ch.channel_key = -1 THEN 'Không xác định'
       ELSE COALESCE(NULLIF(ch.source_name, ''), NULLIF(ch.channel, ''), ch.source_id) END AS nen_tang,
  COALESCE(NULLIF(di.item_name, ''), di.item_id) AS mon,
  COALESCE(NULLIF(di.item_type_name, ''), 'Chưa phân loại') AS nhom_mon,  -- tên nhóm món từ dwh.v_item
  CASE WHEN COALESCE(it.parent_item_id, '') <> '' THEN 'Món con / topping' ELSE 'Món chính' END AS loai_dong,
  SUM(it.quantity) AS so_luong,
  SUM(it.amount) AS doanh_thu,
  SUM(COALESCE(it.discount_amount, 0)) AS giam_gia
FROM s
CROSS JOIN r
JOIN dwh.fact_sale_items it ON it.sale_key = s.sale_key
JOIN dwh.dim_store st ON st.store_key = s.store_key
JOIN dwh.v_channel ch ON ch.channel_key = s.channel_key
JOIN dwh.v_item di ON di.item_key = it.item_key
WHERE it.is_gift IS NOT TRUE
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8"""

# Trang Khách hàng & thành viên. Khách thành viên = bill có customer_key <> -1 (có SĐT trên hóa đơn).
# Mỗi khách đếm 1 lần ở lần mua đầu tiên trong kỳ (so_khach cộng được). Hai loại dòng (cột loai):
#   'nhom' theo ngày × cửa hàng × nhóm khách (Mới / Quay lại / Vãng lai) × hạng × tần suất;
#   'kh'   theo khách × ngày × cửa hàng × hạng (chỉ kỳ này) cho bảng Top khách hàng. Tên khách lấy
#          dim_customer.customer_name (KHÔNG lấy SĐT / membership_id); trùng tên thì thêm ' #<customer_key>',
#          không tên thì 'Khách #<customer_key>'.
_HOI_VIEN_SQL = "WITH " + _PERIOD_CTE + """,
b AS (
  SELECT CASE WHEN s.tran_date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
         CASE WHEN s.tran_date >= r.d_from THEN r.d_from ELSE r.p_from END AS ky_from,
         CASE WHEN s.tran_date >= r.d_from THEN s.tran_date ELSE s.tran_date + r.n END AS ngay_qd,
         s.sale_key, s.customer_key, s.store_key, s.membership_type_key, s.tran_date, s.tran_ts, s.final_amount
  FROM dwh.fact_sales s CROSS JOIN r
  WHERE NOT s.is_deleted
    AND s.tran_date BETWEEN r.p_from AND r.d_to
),
s AS (
  SELECT b.*,
         ROW_NUMBER() OVER (PARTITION BY ky, customer_key
                            ORDER BY tran_date, tran_ts NULLS LAST, sale_key) AS rn,
         COUNT(*) OVER (PARTITION BY ky, customer_key) AS so_don_ky,
         FIRST_VALUE(membership_type_key) OVER (PARTITION BY ky, customer_key
                            ORDER BY tran_date DESC, tran_ts DESC NULLS LAST, sale_key DESC) AS mt_key
  FROM b
),
lan_dau AS (
  SELECT f.customer_key, MIN(f.tran_date) AS ngay_mua_dau
  FROM dwh.fact_sales f
  WHERE NOT f.is_deleted
    AND f.customer_key IN (SELECT DISTINCT customer_key FROM b WHERE customer_key <> -1)
  GROUP BY f.customer_key
),
x AS (
  SELECT s.*, st.store_name AS cua_hang,
         COALESCE(NULLIF(st.pos_city_name, ''), 'Chưa rõ') AS khu_vuc,
         CASE WHEN s.customer_key = -1 THEN 'Vãng lai'
              WHEN ld.ngay_mua_dau >= s.ky_from THEN 'Mới'
              ELSE 'Quay lại' END AS nhom_khach,
         CASE WHEN s.customer_key = -1 THEN 'Vãng lai'
              WHEN COALESCE(s.mt_key, -1) = -1 THEN 'Chưa có hạng'
              ELSE COALESCE(NULLIF(mt.membership_type_name, ''), mt.membership_type_id) END AS hang_the
  FROM s
  LEFT JOIN lan_dau ld ON ld.customer_key = s.customer_key
  JOIN dwh.dim_store st ON st.store_key = s.store_key
  LEFT JOIN dwh.dim_membership_type mt ON mt.membership_type_key = s.mt_key
),
ten AS (
  SELECT k.customer_key,
         CASE WHEN k.ten = '' THEN 'Khách #' || k.customer_key
              WHEN COUNT(*) OVER (PARTITION BY k.ten) > 1 THEN k.ten || ' #' || k.customer_key
              ELSE k.ten END AS khach_hang
  FROM (SELECT DISTINCT x.customer_key, COALESCE(TRIM(c.customer_name), '') AS ten
        FROM x JOIN dwh.dim_customer c ON c.customer_key = x.customer_key
        WHERE x.customer_key <> -1 AND x.ky = 'nay') k
)
SELECT 'nhom'::text AS loai, x.ky, x.ngay_qd, x.cua_hang, x.khu_vuc, x.nhom_khach, x.hang_the,
  CASE WHEN x.customer_key = -1 THEN 'Vãng lai'
       WHEN x.so_don_ky = 1 THEN '1 lần'
       WHEN x.so_don_ky = 2 THEN '2 lần'
       WHEN x.so_don_ky <= 4 THEN '3–4 lần'
       ELSE '5+ lần' END AS tan_suat,
  CASE WHEN x.customer_key = -1 THEN 9
       WHEN x.so_don_ky = 1 THEN 1
       WHEN x.so_don_ky = 2 THEN 2
       WHEN x.so_don_ky <= 4 THEN 3
       ELSE 4 END AS tan_suat_stt,
  NULL::text AS khach_hang,
  SUM(CASE WHEN x.customer_key <> -1 AND x.rn = 1 THEN 1 ELSE 0 END) AS so_khach,
  SUM(CASE WHEN x.customer_key <> -1 AND x.rn = 1 AND x.nhom_khach = 'Mới' THEN 1 ELSE 0 END) AS so_khach_moi,
  SUM(CASE WHEN x.customer_key <> -1 AND x.rn = 1 AND x.nhom_khach = 'Quay lại' THEN 1 ELSE 0 END) AS so_khach_quay_lai,
  COUNT(*) AS so_don,
  SUM(CASE WHEN x.customer_key = -1 THEN 0 ELSE 1 END) AS so_don_hv,
  SUM(CASE WHEN x.customer_key = -1 THEN 1 ELSE 0 END) AS so_don_vl,
  SUM(x.final_amount) AS doanh_thu,
  SUM(CASE WHEN x.customer_key = -1 THEN 0 ELSE x.final_amount END) AS doanh_thu_hv,
  SUM(CASE WHEN x.customer_key = -1 THEN x.final_amount ELSE 0 END) AS doanh_thu_vl,
  NULL::numeric AS doanh_thu_kh,
  NULL::bigint AS so_don_kh,
  NULL::date AS ngay_gan_nhat
FROM x
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
UNION ALL
SELECT 'kh'::text, x.ky, x.ngay_qd, x.cua_hang, x.khu_vuc, NULL::text, x.hang_the, NULL::text, NULL::int,
  t.khach_hang,
  NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL,
  SUM(x.final_amount), COUNT(*), MAX(x.tran_date)
FROM x
JOIN ten t ON t.customer_key = x.customer_key
WHERE x.ky = 'nay'
GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
ORDER BY 3"""

# Trang bổ sung Đơn online. Trạng thái hủy suy từ chữ (CANCEL/REJECT/FAIL) — đối chiếu status thật.
_DON_ONLINE_SQL = "WITH " + _PERIOD_CTE + """,
o AS (
  SELECT x.store_key, x.channel_key, x.total_amount, x.merchant_promo_amount,
         x.partner_promo_amount, x.created_ts, x.time_confirmed_ts,
         (x.created_ts AT TIME ZONE 'Asia/Ho_Chi_Minh') AS c_local,
         (upper(COALESCE(x.order_status, '')) ~ '(CANCEL|REJECT|FAIL)') AS huy
  FROM dwh.fact_online_orders x CROSS JOIN r
  WHERE x.created_ts >= (r.p_from::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh')
    AND x.created_ts <  ((r.d_to + 1)::timestamp AT TIME ZONE 'Asia/Ho_Chi_Minh')
)
SELECT
  CASE WHEN o.c_local::date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
  CASE WHEN o.c_local::date >= r.d_from THEN o.c_local::date ELSE o.c_local::date + r.n END AS ngay_qd,
  lpad(EXTRACT(HOUR FROM o.c_local)::int::text, 2, '0') || ':00' AS gio,
  st.store_name AS cua_hang,
  COALESCE(NULLIF(st.pos_city_name, ''), 'Chưa rõ') AS khu_vuc,
  CASE WHEN ch.channel_key = -1 THEN 'Không xác định'
       ELSE COALESCE(NULLIF(ch.source_name, ''), NULLIF(ch.channel, ''), ch.source_id) END AS nen_tang,
  COUNT(*) AS so_don,
  COUNT(*) FILTER (WHERE o.huy) AS so_don_huy,
  COALESCE(SUM(o.total_amount) FILTER (WHERE NOT o.huy), 0) AS gmv,
  COALESCE(SUM(o.merchant_promo_amount) FILTER (WHERE NOT o.huy), 0) AS km_quan,
  COALESCE(SUM(o.partner_promo_amount) FILTER (WHERE NOT o.huy), 0) AS km_doi_tac,
  COALESCE(SUM(EXTRACT(EPOCH FROM (o.time_confirmed_ts - o.created_ts)) / 60.0)
           FILTER (WHERE o.time_confirmed_ts >= o.created_ts), 0) AS phut_xac_nhan,
  COUNT(*) FILTER (WHERE o.time_confirmed_ts >= o.created_ts) AS so_don_co_xac_nhan
FROM o
CROSS JOIN r
JOIN dwh.dim_store st ON st.store_key = o.store_key
JOIN dwh.v_channel ch ON ch.channel_key = o.channel_key
GROUP BY 1, 2, 3, 4, 5, 6
ORDER BY 2"""

# Trang bổ sung Kho NVL (schema nvl, xem knowledge/nvl_context.md). Một dataset gộp 3 loại dòng (cột loai):
#   'nhap'     nhập mua theo ngày × kho × nhóm NVL × NCC × NVL: gia_tri_nhap = total_amount (gồm VAT),
#              sl_nhap = base_qty (đơn vị chính, chỉ dùng tính giá TB của TỪNG NVL);
#   'tieu_hao' theo ngày × kho × nhóm NVL: tieu_hao_dm = std_usage_qty × unit_cost (giá vốn hệ thống),
#              gia_tri_huy = waste_value;
#   'ton'      tồn kho ngày gần nhất <= ngày cuối kỳ của từng kho (kỳ trước: <= ngày cuối kỳ trước) theo
#              kho × nhóm × NVL: ton_kho = close_value, ton_am = 1 nếu close_qty < 0. Dòng này để TRỐNG
#              ngay_qd và nha_cung_cap; bộ lọc ngày / NCC khai báo keep_empty nên không loại nó đi
#              (tồn kho luôn là số ngày cuối kỳ, không đổi theo bộ lọc ngày).
# Chỉ kho đang hoạt động. Tồn kho / tiêu hao / hủy chỉ tính NVL tồn kho (is_stock_item); nhập mua tính cả
# khoản chi phí không tồn kho (phí ship, chi phí in...) vì đó vẫn là tiền mua vào.
_KHO_NVL_SQL = "WITH " + _PERIOD_CTE + """,
k AS (
  SELECT w.code, COALESCE(NULLIF(w.name, ''), w.code) AS kho
  FROM nvl.dim_warehouse w
  WHERE w.is_active
),
m_all AS (
  SELECT x.code, x.is_stock_item, COALESCE(NULLIF(x.name, ''), x.code) AS nvl,
         COALESCE(NULLIF(x.item_group_name, ''), 'Chưa phân nhóm') AS nhom_nvl
  FROM nvl.dim_material x
),
m AS (
  SELECT code, nvl, nhom_nvl FROM m_all WHERE is_stock_item
),
nhap AS (
  SELECT 'nhap'::text AS loai,
         CASE WHEN f.doc_date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
         CASE WHEN f.doc_date >= r.d_from THEN f.doc_date ELSE f.doc_date + r.n END AS ngay_qd,
         k.kho, m.nhom_nvl,
         COALESCE(NULLIF(s.name, ''), f.supplier_code, 'Chưa rõ') AS nha_cung_cap,
         m.nvl,
         SUM(f.total_amount) AS gia_tri_nhap,
         SUM(f.base_qty) AS sl_nhap,
         NULL::numeric AS tieu_hao_dm, NULL::numeric AS gia_tri_huy,
         NULL::numeric AS ton_kho, NULL::int AS ton_am
  FROM nvl.fact_purchase_line f
  CROSS JOIN r
  JOIN k ON k.code = f.warehouse_code
  JOIN m_all m ON m.code = f.material_code
  LEFT JOIN nvl.dim_supplier s ON s.code = f.supplier_code
  WHERE f.doc_date BETWEEN r.p_from AND r.d_to
  GROUP BY 1, 2, 3, 4, 5, 6, 7
),
tieu_hao AS (
  SELECT 'tieu_hao'::text AS loai,
         CASE WHEN d.date >= r.d_from THEN 'nay' ELSE 'truoc' END AS ky,
         CASE WHEN d.date >= r.d_from THEN d.date ELSE d.date + r.n END AS ngay_qd,
         k.kho, m.nhom_nvl,
         NULL::text AS nha_cung_cap, NULL::text AS nvl,
         NULL::numeric AS gia_tri_nhap, NULL::numeric AS sl_nhap,
         SUM(d.std_usage_qty * d.unit_cost) AS tieu_hao_dm,
         SUM(d.waste_value) AS gia_tri_huy,
         NULL::numeric AS ton_kho, NULL::int AS ton_am
  FROM nvl.fact_stock_daily d
  CROSS JOIN r
  JOIN k ON k.code = d.warehouse_code
  JOIN m ON m.code = d.material_code
  WHERE d.date BETWEEN r.p_from AND r.d_to
    AND (d.std_usage_qty <> 0 OR d.waste_qty <> 0)
  GROUP BY 1, 2, 3, 4, 5
),
ngay_ton AS (
  SELECT 'nay'::text AS ky, d.warehouse_code, MAX(d.date) AS date
  FROM nvl.fact_stock_daily d CROSS JOIN r
  WHERE d.date <= r.d_to
  GROUP BY d.warehouse_code
  UNION ALL
  SELECT 'truoc'::text, d.warehouse_code, MAX(d.date)
  FROM nvl.fact_stock_daily d CROSS JOIN r
  WHERE d.date < r.d_from
  GROUP BY d.warehouse_code
),
ton AS (
  SELECT 'ton'::text AS loai, t.ky, NULL::date AS ngay_qd,
         k.kho, m.nhom_nvl,
         NULL::text AS nha_cung_cap, m.nvl,
         NULL::numeric AS gia_tri_nhap, NULL::numeric AS sl_nhap,
         NULL::numeric AS tieu_hao_dm, NULL::numeric AS gia_tri_huy,
         SUM(d.close_value) AS ton_kho,
         COUNT(*) FILTER (WHERE d.close_qty < 0)::int AS ton_am
  FROM ngay_ton t
  JOIN nvl.fact_stock_daily d ON d.warehouse_code = t.warehouse_code AND d.date = t.date
  JOIN k ON k.code = d.warehouse_code
  JOIN m ON m.code = d.material_code
  WHERE d.close_qty <> 0
  GROUP BY 1, 2, 3, 4, 5, 6, 7
)
SELECT loai, ky, ngay_qd, kho, nhom_nvl, nha_cung_cap, nvl,
       gia_tri_nhap, sl_nhap, tieu_hao_dm, gia_tri_huy, ton_kho, ton_am
FROM nhap
UNION ALL
SELECT loai, ky, ngay_qd, kho, nhom_nvl, nha_cung_cap, nvl,
       gia_tri_nhap, sl_nhap, tieu_hao_dm, gia_tri_huy, ton_kho, ton_am
FROM tieu_hao
UNION ALL
SELECT loai, ky, ngay_qd, kho, nhom_nvl, nha_cung_cap, nvl,
       gia_tri_nhap, sl_nhap, tieu_hao_dm, gia_tri_huy, ton_kho, ton_am
FROM ton"""

# --------------------------------------------------------------------------------------
# Khai báo trang.
#  filter : {label, column, type: date|select|buttons (nút chọn như slicer, bấm lại để bỏ chọn), values? (thứ tự
#            nút), keep_empty? (dòng để trống cột này không bị lọc đi)}
#  trang  : subtitle? = dòng mô tả dưới tiêu đề (thay cho tóm tắt bộ lọc)
#  kpi    : {label, column, agg: sum|avg|ratio|ratio_days|per_day|max|count, denom?, format, good_when: up|down|neutral, hint?}
#           per_day = tổng(column) ÷ số ngày đang lọc; max = lớn nhất (dùng cho ngày, format 'date')
#           ratio_days = tổng(column) ÷ (tổng(denom) ÷ số ngày đang lọc), vd. số ngày tồn kho
#  line/bar/pie/doughnut:
#           {title, type, x, y[], x_order?, x_format: date|weekday, x_values? (trục cố định),
#            agg?, denom?, compare (true | [cột]), color_by? (bar: chồng; line: mỗi nhóm 1 đường),
#            series_limit?, stacked?, sort: asc|desc, sort_by? (cột dùng để xếp), limit? (top N),
#            others?, horizontal?, hide_empty?, x_divisor? {tiền tố: số chia}, format?,
#            labels?, legend? (trục giá trị luôn bắt đầu từ 0), height?, scope: 'all' (bỏ qua lọc ngày, dùng cả lịch sử),
#            where? {cột: giá trị} (lọc cố định riêng khối), exclude? {cột: [giá trị]} (bỏ giá trị khỏi khối),
#            null_as_zero? (khi xếp, nhãn không có số = 0), positive_only? (chỉ giữ nhãn có số kỳ này > 0),
#            compare_series? [{ky, label, label_week?, dash?, alpha?}] (dùng với color_by: mỗi nhóm thêm
#            đường so sánh của kỳ 'ky', vd. 'truoc'), line_y? [cột] (bar: các cột y này vẽ thành đường,
#            biểu đồ kết hợp), y_colors? {cột: [màu sáng, màu tối]}, y_denoms? {cột y: mẫu số} (agg ratio,
#            mỗi cột y một mẫu số), colors? {tiền tố nhóm: [sáng, tối]} (màu riêng cho color_by / lát tròn),
#            x_format 'hour' ('08:00' -> '8'), labels: 'peaks' (chỉ ghi số ở đầu, cuối, đỉnh, đáy),
#            legend_position?, frame? (khối cao theo màn hình, nội dung dài cuộn trong khung),
#            y2? [cột] (vẽ theo trục phải riêng, vd. số đơn cạnh doanh thu), y2_format?}
#  waterfall: {steps: [{label, column, agg?, denom?, minus? (bước trừ), total? (cột đứng từ 0)}],
#            step_colors? {start, end, down, up}, where?, exclude?, format?}
#  table  : {x, x_label?, columns: [{label, column, agg?, denom?, format, delta?, delta_label?,
#            share? (tỉ trọng trên tổng), good_when?, delta_only? (chỉ hiện cột ± kỳ trước),
#            no_total? (để trống ô dòng Tổng)}], total?, sort?, sort_by?, limit?}
#  pivot  : {row, col, row_label?, col_label?, values: [{label, column, agg?, denom?, format?,
#            share?: 'row'|'col', heat?}], total?, row_order?, sort?, limit?}
#  heatmap: {row, x, row_label?, row_order?, x_values?|x_order?, value: {column, agg?, denom?, format?}}
#  format : compact | number | decimal | decimal1 | percent | percent2 (2 số lẻ) | vnd | minutes | date
#  span 1..12 (lưới 12 cột)
# --------------------------------------------------------------------------------------
_F_NGAY = {"label": "Ngày", "column": "ngay_qd", "type": "date"}
_F_CH = {"label": "Cửa hàng", "column": "cua_hang", "type": "select"}
_F_NT = {"label": "Nền tảng", "column": "nen_tang", "type": "select"}
_F_KV = {"label": "Khu vực", "column": "khu_vuc", "type": "select"}

_AOV = {"agg": "ratio", "denom": "so_don"}
# Màu nền tảng theo mẫu (các sắc đỏ): dùng cho trang Nền tảng giao hàng
_C_NT = {"Grab": ["#A51C24", "#E0636A"], "GRAB": ["#A51C24", "#E0636A"],
         "Shopee": ["#DC3B45", "#F07A82"], "Xanh": ["#F2A5AA", "#B9767B"], "XANH": ["#F2A5AA", "#B9767B"]}

PRESETS = {
    "default": {
        "name": "Dashboard", "title": "Dashboard",
        "description": "Tự do: LLM tự khai báo khối, KPI, bộ lọc và tự viết dataset_sql.",
        "theme": "default", "filters": [], "kpis": [], "charts": [], "sql_template": None,
    },

    # ---------------- 1. Doanh thu (tổng quan bán hàng toàn chuỗi) ----------------
    # Bố cục theo mẫu: hàng 1 = theo ngày (8) + thác nước gộp -> thuần (4); hàng 2 = xếp hạng cửa hàng (5)
    # + theo khung giờ (4) + phương thức thanh toán (3). Khối "frame": cao theo màn hình, dài thì cuộn.
    "tong_quan": {
        "name": "Doanh thu", "title": "Doanh thu", "subtitle": "Tổng quan bán hàng toàn chuỗi",
        "description": "Doanh thu thuần, số hóa đơn, giá trị TB/hóa đơn, doanh thu TB/ngày, tổng giảm giá, tỷ lệ hóa "
                       "đơn hủy (so kỳ trước); doanh thu theo ngày; thác nước từ doanh thu gộp đến thuần (giảm giá "
                       "món, giảm giá hóa đơn, khác); xếp hạng cửa hàng; doanh thu theo khung giờ; phương thức "
                       "thanh toán. Lọc theo cửa hàng, kênh bán (Tại cửa hàng / Nền tảng giao hàng / Dịch vụ khác).",
        "theme": "nyna",
        "filters": [{**_F_NGAY, "label": "Khoảng ngày"}, _F_CH,
                    {"label": "Kênh bán", "column": "kenh_ban", "type": "buttons"}],
        "kpis": [
            {"label": "Doanh thu thuần", "column": "doanh_thu", "agg": "sum", "format": "compact"},
            {"label": "Số hóa đơn", "column": "so_don", "agg": "sum", "format": "number"},
            {"label": "Giá trị TB / hóa đơn", "column": "doanh_thu", **_AOV, "format": "compact"},
            {"label": "Doanh thu TB / ngày", "column": "doanh_thu", "agg": "per_day", "format": "compact"},
            {"label": "Tổng giảm giá", "column": "giam_gia", "agg": "sum", "format": "compact",
             "good_when": "down", "hint": "Giảm giá món + giảm giá hóa đơn"},
            {"label": "Tỷ lệ hóa đơn hủy", "column": "so_hd_huy", "agg": "ratio", "denom": "so_hd_tong",
             "format": "percent", "good_when": "down", "hint": "Hóa đơn đã xóa ÷ tổng hóa đơn"},
        ],
        "charts": [
            {"title": "Doanh thu theo ngày", "type": "line", "x": "ngay_qd", "x_format": "date",
             "y": ["doanh_thu"], "compare": True, "where": {"loai": "hd"}, "frame": True, "span": 8},
            {"title": "Từ doanh thu gộp đến thuần", "type": "waterfall", "where": {"loai": "hd"},
             "steps": [
                 {"label": "Gộp", "column": "dt_gop", "total": True},
                 {"label": "Giảm giá món", "column": "gg_mon", "minus": True},
                 {"label": "Giảm giá hóa đơn", "column": "gg_hd", "minus": True},
                 {"label": "Khác", "column": "gg_khac", "minus": True},
                 {"label": "Total", "column": "doanh_thu", "total": True},
             ],
             "step_colors": {"start": ["#DC3B45", "#E5535C"], "end": ["#A51C24", "#E0636A"],
                             "down": ["#F2B8BC", "#7A4A4E"], "up": ["#F2B8BC", "#7A4A4E"]},
             "frame": True, "span": 4},
            {"title": "Xếp hạng cửa hàng", "type": "table", "x": "cua_hang", "x_label": "Cửa hàng",
             "where": {"loai": "hd"},
             "columns": [
                 {"label": "Doanh thu", "column": "doanh_thu", "format": "compact",
                  "delta": True, "delta_label": "% TT"},
                 {"label": "Hóa đơn", "column": "so_don", "format": "number"},
                 {"label": "AOV", "column": "doanh_thu", **_AOV, "format": "compact"},
                 {"label": "Tỷ trọng", "column": "doanh_thu", "share": True, "format": "percent"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "doanh_thu",
             "frame": True, "span": 5},
            {"title": "Doanh thu theo khung giờ", "type": "bar", "x": "gio", "x_values": HOURS,
             "x_format": "hour", "y": ["doanh_thu"], "where": {"loai": "hd"}, "labels": "peaks",
             "legend": False, "frame": True, "span": 4},
            {"title": "Phương thức thanh toán", "type": "bar", "horizontal": True, "x": "phuong_thuc",
             "y": ["so_tien_tt"], "where": {"loai": "tt"}, "sort": "desc", "legend": False,
             "y_colors": {"so_tien_tt": ["#E8737A", "#E5535C"]}, "frame": True, "span": 3},
        ],
        "sql_template": _DOANH_THU_SQL,
    },

    # ---------------- 2. Cửa hàng ----------------
    "cua_hang": {
        "name": "Cửa hàng", "title": "Cửa hàng",
        "description": "Số đơn, AOV, Số món/đơn theo cửa hàng (cột, kỳ này vs kỳ trước) + bảng Chỉ số "
                       "cửa hàng có ± kỳ trước và dòng Tổng.",
        "theme": "nyna",
        "filters": [_F_NGAY, _F_CH, _F_KV],
        "kpis": [],
        "charts": [
            {"title": "Số đơn theo cửa hàng", "type": "bar",
             "x": "cua_hang", "y": ["so_don"], "compare": True, "sort": "desc", "sort_by": "doanh_thu",
             "format": "number", "span": 6},
            {"title": "AOV theo cửa hàng", "type": "bar",
             "x": "cua_hang", "y": ["doanh_thu"], **_AOV, "compare": True, "sort": "desc",
             "sort_by": "doanh_thu", "span": 6},
            {"title": "Số món/đơn theo cửa hàng", "type": "bar",
             "x": "cua_hang", "y": ["so_mon"], **_AOV, "compare": True, "sort": "desc",
             "sort_by": "doanh_thu", "format": "decimal", "span": 6},
            {"title": "Chỉ số cửa hàng", "type": "table", "x": "cua_hang", "x_label": "Tên cửa hàng",
             "columns": [
                 {"label": "Số đơn", "column": "so_don", "format": "number", "delta": True},
                 {"label": "AOV", "column": "doanh_thu", **_AOV, "format": "number", "delta": True},
                 {"label": "Số món/đơn", "column": "so_mon", **_AOV, "format": "decimal", "delta": True},
             ],
             "total": True, "sort": "desc", "sort_by": "doanh_thu", "span": 6},
        ],
        "sql_template": _BAN_HANG_SQL,
    },

    # ---------------- 3. Nền tảng giao hàng ----------------
    # Bố cục: hàng 1 = theo ngày (5) + theo giờ (4) + tỷ trọng (3); hàng 2 = bảng so sánh (7) + theo cửa hàng (5).
    # Mỗi hàng đủ 12 cột lưới nên không khối nào bị đẩy xuống hàng riêng.
    "nen_tang": {
        "name": "Nền tảng", "title": "Nền tảng giao hàng", "subtitle": "GrabFood · ShopeeFood · Xanh SM",
        "description": "Chỉ gồm các nền tảng giao hàng GrabFood, ShopeeFood, Xanh SM. KPI doanh thu nền tảng, "
                       "doanh thu thực nhận (sau hoa hồng), đơn, giá trị TB/đơn, tỷ trọng trên tổng doanh thu, tỷ lệ "
                       "hoa hồng; doanh thu theo ngày của từng nền tảng; doanh thu và số đơn theo giờ; tỷ trọng "
                       "doanh thu; bảng so sánh hiệu quả "
                       "nền tảng (doanh thu, % so kỳ trước, đơn, AOV, hoa hồng, % hoa hồng, thực nhận); doanh thu "
                       "nền tảng theo cửa hàng.",
        "theme": "nyna",
        # Dòng 'tong' (tổng doanh thu mọi kênh) để trống nen_tang: keep_empty để chọn nền tảng không làm mất nó
        "filters": [{**_F_NGAY, "label": "Khoảng ngày"}, _F_CH,
                    {"label": "Nền tảng", "column": "nen_tang", "type": "buttons", "keep_empty": True}],
        "kpis": [
            {"label": "Doanh thu nền tảng", "column": "doanh_thu", "agg": "sum", "format": "compact"},
            {"label": "Doanh thu thực nhận", "column": "thuc_nhan", "agg": "sum", "format": "compact",
             "hint": "Doanh thu − hoa hồng nền tảng"},
            {"label": "Đơn nền tảng", "column": "so_don", "agg": "sum", "format": "number"},
            {"label": "Giá trị TB / đơn", "column": "doanh_thu", **_AOV, "format": "compact"},
            {"label": "Tỷ trọng trên tổng DT", "column": "doanh_thu", "agg": "ratio", "denom": "doanh_thu_tong",
             "format": "percent", "good_when": "neutral", "hint": "Doanh thu nền tảng ÷ doanh thu mọi kênh"},
            {"label": "Tỷ lệ hoa hồng", "column": "hoa_hong", "agg": "ratio", "denom": "doanh_thu",
             "format": "percent", "good_when": "down", "hint": "Hoa hồng ÷ doanh thu nền tảng"},
        ],
        "charts": [
            {"title": "Doanh thu nền tảng theo ngày", "type": "line", "x": "ngay_qd", "x_format": "date",
             "y": ["doanh_thu"], "color_by": "nen_tang", "colors": _C_NT, "where": {"loai": "nt"},
             "frame": True, "span": 5},
            # Cột = doanh thu (trục trái), đường = số đơn (trục phải, y2)
            {"title": "Doanh thu và số đơn theo giờ", "type": "bar", "x": "gio", "x_values": HOURS,
             "x_format": "hour", "y": ["doanh_thu", "so_don"], "line_y": ["so_don"], "y2": ["so_don"],
             "y2_format": "number", "y_labels": {"doanh_thu": "Doanh thu", "so_don": "Số đơn"},
             "y_colors": {"so_don": ["#8E1B22", "#F08A90"]}, "where": {"loai": "nt"},
             "frame": True, "span": 4},
            {"title": "Tỷ trọng doanh thu", "type": "doughnut", "x": "nen_tang", "y": ["doanh_thu"],
             "colors": _C_NT, "where": {"loai": "nt"}, "frame": True, "span": 3},
            {"title": "So sánh hiệu quả nền tảng", "type": "table", "x": "nen_tang", "x_label": "Nền tảng",
             "where": {"loai": "nt"},
             "columns": [
                 {"label": "Doanh thu", "column": "doanh_thu", "format": "compact",
                  "delta": True, "delta_label": "% TT"},
                 {"label": "Đơn", "column": "so_don", "format": "number"},
                 {"label": "AOV", "column": "doanh_thu", **_AOV, "format": "compact"},
                 {"label": "Hoa hồng", "column": "hoa_hong", "format": "compact"},
                 {"label": "% HH", "column": "hoa_hong", "agg": "ratio", "denom": "doanh_thu", "format": "percent"},
                 {"label": "Thực nhận", "column": "thuc_nhan", "format": "compact"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "doanh_thu",
             "frame": True, "span": 7},
            {"title": "Doanh thu nền tảng theo cửa hàng", "type": "bar", "horizontal": True,
             "x": "cua_hang", "y": ["doanh_thu"], "color_by": "nen_tang", "colors": _C_NT, "stacked": True,
             "where": {"loai": "nt"}, "sort": "desc", "frame": True, "span": 5},
        ],
        "sql_template": _NEN_TANG_SQL,
    },

    # ---------------- 4. Sản phẩm ----------------
    "san_pham": {
        "name": "Sản phẩm", "title": "Sản phẩm",
        "description": "Top 10 món bán chạy và bán thấp nhất, doanh thu theo nhóm món (cột ngang, kỳ này vs kỳ trước); bảng chéo "
                       "tỉ trọng nhóm món trong từng nền tảng.",
        "theme": "nyna",
        "filters": [_F_NGAY, _F_CH, _F_KV, {"label": "Nhóm món", "column": "nhom_mon", "type": "select"}],
        "kpis": [],
        "charts": [
            {"title": "Top 10 món theo Doanh thu Net", "type": "bar", "horizontal": True,
             "x": "mon", "y": ["doanh_thu"], "compare": True, "sort": "desc", "limit": 10, "span": 6},
            # Món bán chậm: chỉ món chính (bỏ topping/món con) và chỉ món CÓ doanh thu kỳ này (> 0);
            # món không bán / doanh thu luôn bằng 0 (cốc, day pass, quà tặng...) bị loại (positive_only).
            {"title": "Top 10 món bán thấp nhất", "type": "bar", "horizontal": True,
             "x": "mon", "y": ["doanh_thu"], "compare": True, "sort": "asc", "positive_only": True,
             "where": {"loai_dong": "Món chính"}, "limit": 10, "span": 6},
            {"title": "Doanh thu Net theo nhóm món", "type": "bar", "horizontal": True,
             "x": "nhom_mon", "y": ["doanh_thu"], "compare": True, "sort": "desc", "limit": 15, "span": 12},
            {"title": "Tỉ trọng nhóm món trong từng nền tảng", "type": "pivot",
             "row": "nhom_mon", "col": "nen_tang", "row_label": "Nhóm món", "col_label": "Nền tảng",
             "values": [
                 {"label": "Doanh thu Net", "column": "doanh_thu", "format": "number"},
                 {"label": "Tỉ trọng nhóm món", "column": "doanh_thu", "share": "col", "heat": True},
             ],
             "total": True, "span": 12},
        ],
        "sql_template": _SAN_PHAM_SQL,
    },

    # ---------------- 5. Hành vi khách hàng ----------------
    "hanh_vi": {
        "name": "Hành vi khách hàng", "title": "Hành vi khách hàng",
        "description": "Heatmap số đơn theo thứ x giờ và cửa hàng x giờ; số đơn trung bình mỗi giờ theo "
                       "khung giờ (Sáng/Ngày/Đêm).",
        "theme": "nyna",
        "filters": [_F_NGAY, _F_CH, _F_KV],
        "kpis": [],
        "charts": [
            {"title": "Số đơn theo thứ và giờ", "type": "heatmap", "row": "thu", "row_order": "thu_stt",
             "row_label": "Thứ", "x": "gio", "x_values": HOURS,
             "value": {"column": "so_don", "format": "number"}, "span": 12},
            {"title": "Số đơn theo cửa hàng và giờ", "type": "heatmap", "row": "cua_hang",
             "row_label": "Tên cửa hàng", "x": "gio", "x_values": HOURS, "sort": "desc",
             "value": {"column": "so_don", "format": "number"}, "span": 9},
            {"title": "Số đơn trung bình mỗi giờ theo khung giờ", "type": "bar",
             "x": "ca", "x_values": CA_LIST, "y": ["so_don"], "color_by": "ca",
             "x_divisor": CA_HOURS, "format": "decimal1", "legend": False, "span": 3},
        ],
        "sql_template": _BAN_HANG_SQL,
    },

    # ---------------- Bổ sung: Khách hàng & thành viên ----------------
    # Bố cục theo mẫu: hàng 1 = khách mới / quay lại theo ngày (7) + doanh thu theo hạng (5);
    # hàng 2 = top khách hàng thành viên (5) + AOV thành viên vs vãng lai theo cửa hàng (7).
    "hoi_vien": {
        "name": "Khách hàng", "title": "Khách hàng & thành viên",
        "subtitle": "Khách thành viên có số điện thoại trên hóa đơn",
        "description": "Khách thành viên mua hàng, khách mới, tỷ lệ quay lại, doanh thu thành viên, AOV thành viên, "
                       "tần suất mua TB (so kỳ trước); khách mới và quay lại theo ngày; doanh thu theo hạng thành "
                       "viên; top khách hàng thành viên (doanh thu, hóa đơn, AOV, lần mua gần nhất); AOV thành viên "
                       "và khách vãng lai theo cửa hàng.",
        "theme": "nyna",
        "filters": [{**_F_NGAY, "label": "Khoảng ngày"}, _F_CH,
                    {"label": "Hạng thành viên", "column": "hang_the", "type": "select"}],
        "kpis": [
            {"label": "Khách hàng mua", "column": "so_khach", "agg": "sum", "format": "number",
             "hint": "Khách thành viên có mua trong kỳ"},
            {"label": "Khách mới", "column": "so_khach_moi", "agg": "sum", "format": "number",
             "hint": "Lần mua đầu tiên rơi vào kỳ"},
            {"label": "Tỷ lệ quay lại", "column": "so_khach_quay_lai", "agg": "ratio", "denom": "so_khach",
             "format": "percent", "hint": "Khách đã từng mua trước kỳ ÷ khách mua"},
            {"label": "Doanh thu thành viên", "column": "doanh_thu_hv", "agg": "sum", "format": "compact"},
            {"label": "AOV thành viên", "column": "doanh_thu_hv", "agg": "ratio", "denom": "so_don_hv",
             "format": "compact"},
            {"label": "Tần suất mua TB", "column": "so_don_hv", "agg": "ratio", "denom": "so_khach",
             "format": "decimal", "hint": "Hóa đơn ÷ khách thành viên"},
        ],
        "charts": [
            {"title": "Khách mới và khách quay lại theo ngày", "type": "bar", "x": "ngay_qd", "x_format": "date",
             "y": ["so_khach"], "color_by": "nhom_khach", "stacked": True, "format": "number",
             "where": {"loai": "nhom"}, "exclude": {"nhom_khach": ["Vãng lai"]},
             "colors": {"Mới": ["#F2A5AA", "#B9767B"], "Quay lại": ["#DC3B45", "#E5535C"]},
             "frame": True, "span": 7},
            {"title": "Doanh thu theo hạng thành viên", "type": "table", "x": "hang_the", "x_label": "Hạng",
             "where": {"loai": "nhom"}, "exclude": {"hang_the": ["Vãng lai"]},
             "columns": [
                 {"label": "Doanh thu", "column": "doanh_thu_hv", "format": "compact",
                  "delta": True, "delta_label": "% TT"},
                 {"label": "Khách", "column": "so_khach", "format": "number"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "doanh_thu_hv",
             "frame": True, "span": 5},
            {"title": "Top khách hàng thành viên", "type": "table", "x": "khach_hang", "x_label": "Khách hàng",
             "where": {"loai": "kh"},
             "columns": [
                 {"label": "Doanh thu", "column": "doanh_thu_kh", "format": "compact"},
                 {"label": "HĐ", "column": "so_don_kh", "format": "number"},
                 {"label": "AOV", "column": "doanh_thu_kh", "agg": "ratio", "denom": "so_don_kh",
                  "format": "compact"},
                 {"label": "Gần nhất", "column": "ngay_gan_nhat", "agg": "max", "format": "date"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "doanh_thu_kh",
             "limit": 50, "frame": True, "span": 5},
            {"title": "AOV thành viên và khách vãng lai theo cửa hàng", "type": "bar", "x": "cua_hang",
             "y": ["doanh_thu_hv", "doanh_thu_vl"], "agg": "ratio",
             "y_denoms": {"doanh_thu_hv": "so_don_hv", "doanh_thu_vl": "so_don_vl"},
             "y_labels": {"doanh_thu_hv": "Thành viên", "doanh_thu_vl": "Vãng lai"},
             "y_colors": {"doanh_thu_hv": ["#DC3B45", "#E5535C"], "doanh_thu_vl": ["#F5C2C5", "#9C5A5E"]},
             "where": {"loai": "nhom"}, "frame": True, "span": 7},
        ],
        "sql_template": _HOI_VIEN_SQL,
    },

    # ---------------- Bổ sung: Đơn online & đối tác ----------------
    "don_online": {
        "name": "Đơn online", "title": "Đơn online & đối tác giao hàng",
        "description": "Số đơn, GMV, tỉ lệ hủy, thời gian xác nhận theo ngày và nền tảng.",
        "theme": "nyna",
        "filters": [_F_NGAY, _F_CH, _F_NT, _F_KV],
        "kpis": [
            {"label": "Đơn online", "column": "so_don", "agg": "sum", "format": "number"},
            {"label": "GMV", "column": "gmv", "agg": "sum", "format": "compact", "hint": "Đơn không hủy"},
            {"label": "Tỉ lệ hủy", "column": "so_don_huy", "agg": "ratio", "denom": "so_don",
             "format": "percent", "good_when": "down"},
            {"label": "TG xác nhận TB", "column": "phut_xac_nhan", "agg": "ratio", "denom": "so_don_co_xac_nhan",
             "format": "minutes", "good_when": "down"},
        ],
        "charts": [
            {"title": "Đơn online theo ngày", "type": "line",
             "x": "ngay_qd", "x_format": "weekday", "y": ["so_don"], "compare": True, "format": "number", "span": 6},
            {"title": "Tỉ lệ hủy theo ngày", "type": "line",
             "x": "ngay_qd", "x_format": "weekday", "y": ["so_don_huy"], "agg": "ratio", "denom": "so_don",
             "compare": True, "format": "percent", "span": 6},
            {"title": "GMV theo nền tảng", "type": "bar", "horizontal": True,
             "x": "nen_tang", "y": ["gmv"], "compare": True, "sort": "desc", "span": 6},
            {"title": "Khuyến mãi: quán chịu vs đối tác chịu", "type": "bar", "horizontal": True,
             "x": "nen_tang", "y": ["km_quan", "km_doi_tac"], "stacked": True, "sort": "desc", "span": 6},
            {"title": "Đơn online theo giờ đặt", "type": "bar", "x": "gio", "x_values": HOURS,
             "y": ["so_don"], "compare": True, "format": "number", "span": 12},
            {"title": "Chỉ số theo cửa hàng", "type": "table", "x": "cua_hang", "x_label": "Tên cửa hàng",
             "columns": [
                 {"label": "Số đơn", "column": "so_don", "format": "number", "delta": True},
                 {"label": "Tỉ lệ hủy", "column": "so_don_huy", "agg": "ratio", "denom": "so_don",
                  "format": "percent"},
                 {"label": "GMV", "column": "gmv", "format": "number", "delta": True},
             ],
             "total": True, "sort": "desc", "sort_by": "gmv", "span": 12},
        ],
        "sql_template": _DON_ONLINE_SQL,
    },

    # ---------------- Bổ sung: Kho nguyên vật liệu (schema nvl) ----------------
    "kho_nvl": {
        "name": "Kho NVL", "title": "Kho nguyên vật liệu",
        "subtitle": "Tồn kho, nhập mua và tiêu hao theo định mức",
        "description": "Tồn kho, nhập mua và tiêu hao NVL theo định mức: giá trị tồn kho (ngày cuối kỳ), số ngày "
                       "tồn kho, giá trị nhập mua, tiêu hao định mức, tỷ lệ hao hụt (hủy ÷ tiêu hao định mức), số "
                       "NVL tồn âm; nhập mua và tiêu hao theo ngày, nhập mua theo nhà cung cấp, bảng theo kho, "
                       "top NVL nhập mua (giá mua so với kỳ trước).",
        "theme": "nyna",
        "filters": [{**_F_NGAY, "label": "Khoảng ngày", "keep_empty": True},
                    {"label": "Kho", "column": "kho", "type": "select"},
                    {"label": "Nhóm NVL", "column": "nhom_nvl", "type": "select"},
                    {"label": "Nhà cung cấp", "column": "nha_cung_cap", "type": "select", "keep_empty": True}],
        "kpis": [
            {"label": "Giá trị tồn kho", "column": "ton_kho", "agg": "sum", "format": "compact",
             "good_when": "neutral", "hint": "Tại ngày cuối kỳ"},
            {"label": "Số ngày tồn kho", "column": "ton_kho", "agg": "ratio_days", "denom": "tieu_hao_dm",
             "format": "decimal1", "good_when": "down", "hint": "Tồn kho ÷ tiêu hao định mức TB/ngày"},
            {"label": "Giá trị nhập mua", "column": "gia_tri_nhap", "agg": "sum", "format": "compact",
             "good_when": "neutral"},
            {"label": "Tiêu hao NVL định mức", "column": "tieu_hao_dm", "agg": "sum", "format": "compact",
             "good_when": "neutral"},
            {"label": "Tỷ lệ hao hụt", "column": "gia_tri_huy", "agg": "ratio", "denom": "tieu_hao_dm",
             "format": "percent2", "good_when": "down", "hint": "Giá trị hủy ÷ tiêu hao định mức"},
            {"label": "Mã NVL tồn âm", "column": "ton_am", "agg": "sum", "format": "number",
             "good_when": "down", "hint": "Số dòng kho × NVL tồn < 0"},
        ],
        "charts": [
            # Bố cục như mẫu: 2 hàng, mỗi hàng 7 + 5 cột lưới; khối "frame" cao theo màn hình (KPI + 2 hàng
            # vừa 1 màn 1080p), nội dung dài cuộn trong khung, dòng Total của bảng luôn hiện.
            {"title": "Nhập mua và tiêu hao định mức theo ngày", "type": "bar",
             "x": "ngay_qd", "x_format": "date", "y": ["gia_tri_nhap", "tieu_hao_dm"],
             "line_y": ["tieu_hao_dm"], "y_colors": {"tieu_hao_dm": ["#8E1B22", "#F08A90"]},
             "exclude": {"loai": ["ton"]}, "hide_empty": True, "frame": True, "span": 7},
            {"title": "Nhập mua theo nhà cung cấp", "type": "bar", "horizontal": True,
             "x": "nha_cung_cap", "y": ["gia_tri_nhap"], "where": {"loai": "nhap"},
             "sort": "desc", "limit": 50, "legend": False, "frame": True, "span": 5},
            {"title": "Tình hình theo kho", "type": "table", "x": "kho", "x_label": "Kho",
             "columns": [
                 {"label": "Tồn kho", "column": "ton_kho", "format": "compact"},
                 {"label": "Ngày tồn", "column": "ton_kho", "agg": "ratio_days", "denom": "tieu_hao_dm",
                  "format": "decimal1"},
                 {"label": "Nhập mua", "column": "gia_tri_nhap", "format": "compact"},
                 {"label": "Tiêu hao ĐM", "column": "tieu_hao_dm", "format": "compact"},
                 {"label": "% hao hụt", "column": "gia_tri_huy", "agg": "ratio", "denom": "tieu_hao_dm",
                  "format": "percent2"},
                 {"label": "Tồn âm", "column": "ton_am", "format": "number"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "ton_kho",
             "frame": True, "span": 7},
            # Giá mua TB của từng NVL (tiền ÷ số lượng đơn vị chính) so với kỳ trước; dòng Tổng để trống
            # vì cộng giá của nhiều NVL khác đơn vị là vô nghĩa.
            {"title": "Top NVL nhập mua", "type": "table", "x": "nvl", "x_label": "Nguyên vật liệu",
             "exclude": {"loai": ["tieu_hao"]},
             "columns": [
                 {"label": "Nhập", "column": "gia_tri_nhap", "format": "compact"},
                 {"label": "Giá vs KT", "column": "gia_tri_nhap", "agg": "ratio", "denom": "sl_nhap",
                  "delta": True, "delta_only": True, "no_total": True, "good_when": "down"},
                 {"label": "Tồn kho", "column": "ton_kho", "format": "compact"},
             ],
             "total": True, "total_label": "Total", "sort": "desc", "sort_by": "gia_tri_nhap",
             "limit": 30, "frame": True, "span": 5},
        ],
        "sql_template": _KHO_NVL_SQL,
    },
}

# Thứ tự trang của báo cáo NYNA (theo mẫu)
REPORT_PAGES = ["tong_quan", "cua_hang", "nen_tang", "san_pham", "hanh_vi"]
# Mọi trang dựng sẵn được (có SQL mẫu): dùng cho create_dashboard(pages=...) và AnalysisBrief.dashboard_pages
PAGE_NAMES = [n for n, p in PRESETS.items() if p.get("sql_template")]

_CHART_TYPES = {"line", "bar", "pie", "doughnut", "table", "pivot", "heatmap", "waterfall"}
_AGGS = {"sum", "avg", "ratio", "ratio_days", "per_day", "max", "count"}
_FORMATS = {"compact", "number", "decimal", "decimal1", "percent", "percent2", "vnd", "minutes", "date"}
_FILTER_TYPES = {"date", "select", "buttons"}
_TOKENS = ("__D_FROM__", "__D_TO__", "__P_FROM__", "__N__")


# --------------------------------------------------------------------------------------
# Hàm tiện ích
# --------------------------------------------------------------------------------------
def preset_names() -> list[str]:
    return list(PRESETS)


def get_preset(name: str) -> dict:
    return PRESETS[name]


def get_theme(name: str) -> dict:
    return THEMES[name]


def _as_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if isinstance(v, str):
        return date.fromisoformat(v.strip()[:10])
    raise TypeError(f"Ngày không hợp lệ: {v!r}")


def period(d_from, d_to) -> dict:
    """Kỳ này [d_from, d_to], kỳ trước cùng độ dài liền trước, và mốc lịch sử theo tuần."""
    a, b = _as_date(d_from), _as_date(d_to)
    if b < a:
        raise ValueError("d_to phải >= d_from")
    n = (b - a).days + 1
    if n > MAX_PERIOD_DAYS:
        raise ValueError(f"Kỳ dài {n} ngày, tối đa {MAX_PERIOD_DAYS} ngày")
    weeks = max(HISTORY_WEEKS, math.ceil(2 * n / 7))
    return {"d_from": a, "d_to": b, "p_from": a - timedelta(days=n), "p_to": a - timedelta(days=1),
            "n": n, "h_from": b - timedelta(days=7 * weeks - 1)}


def last_full_week(today: date) -> tuple[date, date]:
    """Kỳ mặc định khi người dùng không nói kỳ: tuần trọn vẹn gần nhất (thứ Hai–Chủ nhật đã qua)."""
    end = today - timedelta(days=today.isoweekday())   # Chủ nhật gần nhất trước hôm nay
    return end - timedelta(days=6), end


def build_dataset_sql(name: str, d_from, d_to) -> str:
    """SQL dataset của trang cho kỳ [d_from, d_to] (gồm kỳ trước, và lịch sử nếu trang cần).
    Ngày được ép về kiểu date rồi mới ghép, nên không thể chèn SQL qua tham số này."""
    tpl = PRESETS[name].get("sql_template")
    if not tpl:
        raise ValueError(f"Preset '{name}' không có SQL dựng sẵn, cần tự viết dataset_sql")
    p = period(d_from, d_to)
    sql = tpl
    for token, value in (
        ("__D_FROM__", f"DATE '{p['d_from'].isoformat()}'"),
        ("__D_TO__", f"DATE '{p['d_to'].isoformat()}'"),
        ("__P_FROM__", f"DATE '{p['p_from'].isoformat()}'"),
        ("__H_FROM__", f"DATE '{p['h_from'].isoformat()}'"),
        ("__N__", str(int(p["n"]))),
    ):
        sql = sql.replace(token, value)
    return sql


def _spec_cols(s: dict | None) -> list:
    return [s.get("column"), s.get("denom")] if s else []


def required_columns(name: str) -> list[str]:
    """Các cột mà dataset_sql phải có để trang chạy được."""
    p = PRESETS[name]
    cols: list[str] = []

    def add(*names):
        for n in names:
            if n and n not in cols:
                cols.append(n)

    if p["kpis"] or any(c.get("compare") or c.get("type") == "table" for c in p["charts"]):
        add("ky")
    for f in p["filters"]:
        add(f["column"])
    for k in p["kpis"]:
        add(*_spec_cols(k))
    for c in p["charts"]:
        add(*(c.get("where") or {}).keys())
        add(c.get("x"), c.get("x_order"), c.get("color_by"), c.get("denom"), c.get("sort_by"),
            c.get("row"), c.get("col"), c.get("row_order"), *c.get("y", []), *(c.get("y_denoms") or {}).values())
        for s in (c.get("columns", []) + c.get("values", []) + c.get("steps", [])
                  + ([c["value"]] if c.get("value") else [])):
            add(*_spec_cols(s))
    return cols


def build_dashboard(name: str, columns, rows, tab_name: str | None = None) -> dict:
    """Ghép một trang (đúng cấu trúc template cần) từ preset + kết quả truy vấn."""
    p = PRESETS[name]
    columns = list(columns)
    missing = [c for c in required_columns(name) if c not in columns]
    if missing:
        raise ValueError(f"dataset_sql thiếu cột cho preset '{name}': {', '.join(missing)}")
    rows = [list(r) for r in rows]
    if len(rows) > MAX_DATASET_ROWS:
        raise ValueError(
            f"Dataset có {len(rows)} dòng (> {MAX_DATASET_ROWS}). Thu hẹp kỳ, lọc bớt cửa hàng "
            "hoặc bỏ bớt chiều chi tiết (giờ, món...)."
        )
    return {
        "name": tab_name or p.get("name") or name,
        "title": p.get("title") or name,
        "subtitle": p.get("subtitle"),
        "theme": THEMES[p["theme"]],
        "labels": dict(COLUMN_LABELS),
        "filters": copy.deepcopy(p["filters"]),
        "kpis": copy.deepcopy(p["kpis"]),
        "charts": copy.deepcopy(p["charts"]),
        "dataset": {"columns": columns, "rows": rows},
    }


def build_report(d_from, d_to, run_query, pages=None, title: str = "Báo cáo hiệu suất NYNA",
                 logo: str | None = None, generated: str | None = None, expires: str | None = None) -> dict:
    """Dựng payload nhiều trang. run_query(sql) -> (columns, rows); trang dùng chung SQL chỉ chạy 1 lần."""
    pages = list(pages or REPORT_PAGES)
    cache: dict[str, tuple] = {}
    tabs = []
    for name in pages:
        sql = build_dataset_sql(name, d_from, d_to)
        if sql not in cache:
            cols, rows = run_query(sql)
            cache[sql] = (list(cols), list(rows))
        cols, rows = cache[sql]
        tabs.append(build_dashboard(name, cols, rows))
    return {"title": title, "logo": logo, "generated": generated, "expires": expires, "dashboards": tabs}


def describe_presets() -> str:
    """Mô tả các trang (cột bắt buộc + SQL mẫu) để LLM chọn trang hoặc viết dataset_sql đúng."""
    parts = [
        "Ưu tiên: dùng báo cáo dựng sẵn (trang " + ", ".join(REPORT_PAGES) + ") và chỉ đưa d_from/d_to "
        f"(YYYY-MM-DD, tối đa {MAX_PERIOD_DAYS} ngày); kỳ trước tự lấy cùng độ dài ngay trước đó. "
        "Chỉ tự viết dataset_sql khi cần biến thể; khi đó giữ đúng tên cột bắt buộc, số đo phải cộng "
        f"được, dưới {CUSTOM_DATASET_ROWS} dòng."
    ]
    for name, p in PRESETS.items():
        lines = [f"## preset '{name}' — {p.get('title', name)}: {p['description']}"]
        cols = required_columns(name)
        if cols:
            lines.append("Cột dataset_sql bắt buộc: " + ", ".join(cols))
        if p.get("sql_template"):
            lines.append(
                "SQL mẫu (token __D_FROM__/__D_TO__ = kỳ này, __P_FROM__ = đầu kỳ trước, __N__ = số ngày "
                "mỗi kỳ, __H_FROM__ = đầu dữ liệu lịch sử theo tuần):\n" + p["sql_template"]
            )
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def validate_presets() -> None:
    """Kiểm khai báo preset; ném ValueError liệt kê mọi lỗi."""
    errs: list[str] = []

    def chk_spec(where, s, need_label=True):
        if need_label and not s.get("label"):
            errs.append(f"{where}: thiếu label")
        if not s.get("column"):
            errs.append(f"{where}: thiếu column")
        if s.get("agg", "sum") not in _AGGS:
            errs.append(f"{where}: agg sai")
        if s.get("agg") in ("ratio", "ratio_days") and not s.get("denom"):
            errs.append(f"{where}: ratio thiếu denom")
        if s.get("format") and s["format"] not in _FORMATS:
            errs.append(f"{where}: format sai")
        if s.get("delta_only") and not s.get("delta"):
            errs.append(f"{where}: delta_only cần delta")

    for name, p in PRESETS.items():
        where = f"preset '{name}'"
        if p.get("theme") not in THEMES:
            errs.append(f"{where}: theme '{p.get('theme')}' không tồn tại")
        for f in p["filters"]:
            if f.get("type") not in _FILTER_TYPES:
                errs.append(f"{where}: filter '{f.get('label')}' type sai")
        for k in p["kpis"]:
            chk_spec(f"{where} KPI '{k.get('label')}'", k)
        for c in p["charts"]:
            w = f"{where} khối '{c.get('title', '?')}'"
            t = c.get("type")
            if t not in _CHART_TYPES:
                errs.append(f"{w}: type sai")
            elif t in ("line", "bar", "pie", "doughnut"):
                if not c.get("x") or not c.get("y"):
                    errs.append(f"{w}: thiếu x hoặc y")
                if c.get("agg") in ("ratio", "ratio_days") and not c.get("denom"):
                    no_den = [y for y in c.get("y", []) if not (c.get("y_denoms") or {}).get(y)]
                    if no_den:
                        errs.append(f"{w}: ratio thiếu denom")
                bad_line = [y for y in c.get("line_y", []) if y not in c.get("y", [])]
                if bad_line:
                    errs.append(f"{w}: line_y {bad_line} phải nằm trong y")
                bad_y2 = [y for y in c.get("y2", []) if y not in c.get("y", [])]
                if bad_y2:
                    errs.append(f"{w}: y2 {bad_y2} phải nằm trong y")
            elif t == "table":
                for s in c.get("columns", []):
                    chk_spec(w, s)
            elif t == "pivot":
                if not c.get("row") or not c.get("col") or not c.get("values"):
                    errs.append(f"{w}: pivot cần row, col, values")
                for s in c.get("values", []):
                    chk_spec(w, s)
                    if s.get("share") not in (None, "row", "col"):
                        errs.append(f"{w}: share phải là 'row' hoặc 'col'")
            elif t == "waterfall":
                if not c.get("steps"):
                    errs.append(f"{w}: waterfall cần steps")
                for s in c.get("steps", []):
                    chk_spec(w, s)
            elif t == "heatmap":
                if not c.get("row") or not c.get("x") or not c.get("value"):
                    errs.append(f"{w}: heatmap cần row, x, value")
                else:
                    chk_spec(w, c["value"], need_label=False)
            if c.get("format") and c["format"] not in _FORMATS:
                errs.append(f"{w}: format sai")
            if not 1 <= int(c.get("span", 6)) <= 12:
                errs.append(f"{w}: span phải 1..12")
        tpl = p.get("sql_template")
        if tpl:
            for tok in _TOKENS:
                if tok not in tpl:
                    errs.append(f"{where}: sql_template thiếu {tok}")
    for n in REPORT_PAGES:
        if n not in PRESETS:
            errs.append(f"REPORT_PAGES có trang không tồn tại: {n}")
    if errs:
        raise ValueError("Preset khai báo sai:\n- " + "\n- ".join(errs))


validate_presets()

# Tương thích ngược: code cũ đọc p["sql_example"] (SQL đã có ngày cụ thể).
for _name, _p in PRESETS.items():
    _p["sql_example"] = (
        build_dataset_sql(_name, "2026-10-26", "2026-11-01") if _p.get("sql_template") else None
    )