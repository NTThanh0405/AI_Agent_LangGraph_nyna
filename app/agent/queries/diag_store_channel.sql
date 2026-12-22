-- app/agent/queries/diag_store_channel.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu và số đơn theo CỬA HÀNG × KÊNH trong kỳ.
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sales + dwh.dim_store + dwh.v_channel.
-- Giữ cả khoá -1 ("Không xác định") để cộng các dòng ra đúng tổng doanh thu (kpi_summary.sql).
-- LEFT JOIN để bill có khoá không có trong bảng dim vẫn được tính (gộp vào "Không xác định").
-- Từ bảng này code tự cộng ra theo cửa hàng, theo kênh, và đào sâu cửa hàng → kênh, kênh → cửa hàng.

SELECT
    CASE WHEN s.store_key = -1 THEN 'Không xác định'
         ELSE COALESCE(NULLIF(st.store_name, ''), 'Không xác định')
    END                                            AS store,
    CASE WHEN s.channel_key = -1 THEN 'Không xác định'
         ELSE COALESCE(NULLIF(c.source_name, ''), NULLIF(c.channel, ''), c.source_id, 'Không xác định')
    END                                            AS channel,
    SUM(s.final_amount)                            AS revenue,
    COUNT(*)                                       AS orders
FROM dwh.fact_sales AS s
LEFT JOIN dwh.dim_store AS st ON st.store_key = s.store_key
LEFT JOIN dwh.v_channel AS c  ON c.channel_key = s.channel_key
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
GROUP BY 1, 2
ORDER BY revenue DESC NULLS LAST
