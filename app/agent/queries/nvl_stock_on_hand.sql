-- nvl_stock_on_hand.sql – Tồn kho NVL tại ngày gần nhất <= as_of, theo kho
-- Tham số: as_of (date), warehouse_code (text, NULL = mọi kho)
WITH last_day AS (
    SELECT warehouse_code, max(date) AS date
    FROM nvl.fact_stock_daily
    WHERE date <= %(as_of)s
    GROUP BY warehouse_code
)
SELECT w.name              AS warehouse_name,
       d.warehouse_code,
       d.material_code,
       m.name              AS material_name,
       m.base_uom_code     AS uom,
       d.date              AS stock_date,
       d.close_qty,
       d.close_value
FROM nvl.fact_stock_daily d
JOIN last_day l          ON l.warehouse_code = d.warehouse_code AND l.date = d.date
JOIN nvl.dim_material m  ON m.code = d.material_code
JOIN nvl.dim_warehouse w ON w.code = d.warehouse_code
WHERE (CAST(%(warehouse_code)s AS text) IS NULL OR d.warehouse_code = %(warehouse_code)s)
  AND m.is_stock_item
  AND w.is_active
  AND d.close_qty <> 0
ORDER BY d.close_value DESC NULLS LAST
