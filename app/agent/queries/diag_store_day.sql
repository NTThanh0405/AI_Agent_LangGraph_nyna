-- app/agent/queries/diag_store_day.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu theo CỬA HÀNG × NGÀY trong kỳ.
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sales + dwh.dim_store.
-- Dùng để: cộng ra doanh thu từng ngày (yếu tố lịch, ngày bất thường) và tìm ngày một cửa hàng
-- mất doanh thu (không có bill / thấp bất thường so với chính nó), cửa hàng mới mở hoặc ngừng bán.
-- Ngày không có dòng = cửa hàng không có bill nào ngày đó.

SELECT
    CASE WHEN s.store_key = -1 THEN 'Không xác định'
         ELSE COALESCE(NULLIF(st.store_name, ''), 'Không xác định')
    END                                            AS store,
    s.tran_date                                    AS day,
    SUM(s.final_amount)                            AS revenue,
    COUNT(*)                                       AS orders
FROM dwh.fact_sales AS s
LEFT JOIN dwh.dim_store AS st ON st.store_key = s.store_key
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
GROUP BY 1, 2
ORDER BY 2, 1
