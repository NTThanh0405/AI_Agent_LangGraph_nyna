-- app/agent/queries/diag_basket.sql
-- Chẩn đoán biến động (tool explain_change): giỏ hàng và khuyến mãi của kỳ (một dòng).
-- Tham số: start, end_exclusive. Nguồn: dwh.fact_sales + dwh.fact_sale_items.
--   items        : tổng số lượng món (bỏ món tặng) -> số món mỗi đơn = items / orders
--   item_amount  : tổng thành tiền cấp món -> giá TB mỗi món = item_amount / items
--   promo_orders : số bill có khuyến mãi (promotion_key <> -1), promo_revenue: doanh thu của các bill đó
--   discount     : SUM(amount_discount_price). GIẢ ĐỊNH chưa xác nhận: bill còn amount_discount_detail,
--                  amount_discount_extra; chưa rõ cột nào là tổng tiền giảm (xem sql_examples.md mục 14).
-- Gộp món theo sale_key TRƯỚC rồi mới JOIN bill để không nhân dòng (sql_examples.md, Sai 1).

WITH bill AS (
    SELECT s.sale_key, s.final_amount, s.promotion_key, s.amount_discount_price
    FROM dwh.fact_sales AS s
    WHERE s.tran_date >= %(start)s
      AND s.tran_date <  %(end_exclusive)s
      AND s.is_deleted = FALSE
),
mon AS (
    SELECT i.sale_key, SUM(i.quantity) AS qty, SUM(i.amount) AS amount
    FROM dwh.fact_sale_items AS i
    JOIN bill AS b ON b.sale_key = i.sale_key
    WHERE i.is_gift IS NOT TRUE
    GROUP BY i.sale_key
)
SELECT
    COUNT(*)                                                    AS orders,
    SUM(b.final_amount)                                         AS revenue,
    SUM(COALESCE(m.qty, 0))                                     AS items,
    SUM(COALESCE(m.amount, 0))                                  AS item_amount,
    COUNT(*) FILTER (WHERE b.promotion_key <> -1)               AS promo_orders,
    SUM(b.final_amount) FILTER (WHERE b.promotion_key <> -1)    AS promo_revenue,
    SUM(COALESCE(b.amount_discount_price, 0))                   AS discount
FROM bill AS b
LEFT JOIN mon AS m ON m.sale_key = b.sale_key
