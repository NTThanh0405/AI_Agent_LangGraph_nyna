-- app/agent/queries/diag_daypart.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu và số đơn theo KHUNG GIỜ.
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sales.
-- Khung giờ theo glossary.md: Sáng 5–9h, Ngày 10–21h, Đêm 22–4h, giờ Việt Nam của tran_ts.
-- Bill không có tran_ts -> "Không rõ giờ" (giữ lại để cộng đủ tổng).

WITH g AS (
    SELECT EXTRACT(HOUR FROM s.tran_ts AT TIME ZONE 'Asia/Ho_Chi_Minh') AS gio,
           s.final_amount
    FROM dwh.fact_sales AS s
    WHERE s.tran_date >= %(start)s
      AND s.tran_date <  %(end_exclusive)s
      AND s.is_deleted = FALSE
)
SELECT
    CASE WHEN gio IS NULL THEN 'Không rõ giờ'
         WHEN gio BETWEEN 5 AND 9 THEN 'Sáng (5–10h)'
         WHEN gio BETWEEN 10 AND 21 THEN 'Ngày (10–22h)'
         ELSE 'Đêm (22–5h)'
    END                                            AS daypart,
    SUM(final_amount)                              AS revenue,
    COUNT(*)                                       AS orders
FROM g
GROUP BY 1
ORDER BY revenue DESC NULLS LAST
