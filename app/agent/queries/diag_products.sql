-- app/agent/queries/diag_products.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu CẤP MÓN theo từng món, tối đa 300 món.
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sale_items + dwh.fact_sales + dwh.v_item.
-- Cùng định nghĩa với top_products.sql nhưng lấy nhiều dòng hơn (top_products chỉ 20) để so hai kỳ
-- không bị thiếu món nằm ngoài top. Bỏ món không xác định (item_key = -1).

SELECT
    COALESCE(NULLIF(d.item_name, ''), d.item_id)   AS product,
    SUM(i.quantity)                                AS quantity,
    SUM(i.amount)                                  AS revenue
FROM dwh.fact_sale_items AS i
JOIN dwh.fact_sales AS s ON s.sale_key = i.sale_key
JOIN dwh.v_item   AS d ON d.item_key = i.item_key
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
  AND i.is_gift IS NOT TRUE
  AND i.item_key <> -1
GROUP BY d.item_key, d.item_name, d.item_id
ORDER BY revenue DESC NULLS LAST
LIMIT 300
