-- app/agent/queries/ads_revenue_by_month.sql
-- Doanh thu toàn chuỗi theo tháng, để tính Ads / Doanh thu (tool ads_performance, dashboard chi_phi_ads).
-- Tham số: start, end_exclusive (kỳ có thể kết thúc giữa tháng: tháng cuối là lũy kế đến ngày cuối kỳ).
-- Cùng định nghĩa doanh thu với kpi_summary.sql: SUM(final_amount) (đã gồm VAT), bỏ bill is_deleted, ngày theo tran_date.

SELECT
    date_trunc('month', s.tran_date)::date AS thang,
    SUM(s.final_amount)                    AS doanh_thu
FROM dwh.fact_sales AS s
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
GROUP BY 1
ORDER BY 1
