-- app/agent/queries/diag_item_type.sql
-- Chẩn đoán biến động (tool explain_change): doanh thu CẤP MÓN theo NHÓM MÓN (v_item.item_type_name).
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sale_items + dwh.fact_sales + dwh.v_item.
-- Cùng quy ước với top_products.sql: ngày lấy từ bill cha, bỏ bill is_deleted và món tặng.
-- Doanh thu cấp món KHÁC doanh thu bill (giảm giá cả bill, phí ở cấp bill) — không cộng/so với doanh thu bill.

SELECT
    COALESCE(NULLIF(d.item_type_name, ''), 'Chưa phân nhóm') AS item_type,
    SUM(i.quantity)                                AS quantity,
    SUM(i.amount)                                  AS revenue
FROM dwh.fact_sale_items AS i
JOIN dwh.fact_sales AS s ON s.sale_key = i.sale_key
LEFT JOIN dwh.v_item AS d ON d.item_key = i.item_key
WHERE s.tran_date >= %(start)s
  AND s.tran_date <  %(end_exclusive)s
  AND s.is_deleted = FALSE
  AND i.is_gift IS NOT TRUE
GROUP BY 1
ORDER BY revenue DESC NULLS LAST
