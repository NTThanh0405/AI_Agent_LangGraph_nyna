-- app/agent/queries/diag_customer_segment.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu và số đơn theo NHÓM KHÁCH.
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sales.
--   Khách vãng lai : customer_key = -1 (không có mã hội viên / khách giả của đối tác)
--   Khách mới      : lần mua đầu tiên (toàn lịch sử) rơi trong kỳ — cùng định nghĩa customers_new_vs_returning.sql
--   Khách quay lại : đã mua trước ngày start
-- customers = số khách có mã; với nhóm vãng lai con số này vô nghĩa (luôn 1), code không dùng.

WITH first_buy AS (
    SELECT s.customer_key, MIN(s.tran_date) AS first_date
    FROM dwh.fact_sales AS s
    WHERE s.customer_key <> -1
      AND s.is_deleted = FALSE
      AND s.tran_date < %(end_exclusive)s
    GROUP BY s.customer_key
)
SELECT
    CASE WHEN s.customer_key = -1 THEN 'Khách vãng lai'
         WHEN f.first_date >= %(start)s THEN 'Khách mới'
         ELSE 'Khách quay lại'
    END                                            AS segment,
    SUM(s.final_amount)                            AS revenue,
    COUNT(*)                                       AS orders,
    COUNT(DISTINCT s.customer_key)                 AS customers
FROM dwh.fact_sales AS s
LEFT JOIN first_buy AS f ON f.customer_key = s.customer_key
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
GROUP BY 1
ORDER BY revenue DESC NULLS LAST
