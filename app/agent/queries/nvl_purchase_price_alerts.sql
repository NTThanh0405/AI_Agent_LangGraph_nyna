-- nvl_purchase_price_alerts.sql – Lần mua có giá lệch mạnh so với lần mua trước, hoặc giá = 0
-- Tham số: from_date, to_date (date), min_pct (numeric, cùng đơn vị với cột pct_vs_prev)
SELECT f.doc_date,
       f.doc_code,
       w.name                  AS warehouse_name,
       s.name                  AS supplier_name,
       f.material_code,
       m.name                  AS material_name,
       m.base_uom_code         AS uom,
       f.base_qty,
       f.unit_cost_excl_vat    AS unit_price,
       f.prev_unit_cost        AS prev_unit_price,
       f.pct_vs_prev,
       f.month_avg_unit_cost   AS month_avg_price,
       f.pct_vs_month_avg,
       f.is_zero_price,
       f.is_main_supplier
FROM nvl.fact_purchase_line f
JOIN nvl.dim_material m       ON m.code = f.material_code
LEFT JOIN nvl.dim_warehouse w ON w.code = f.warehouse_code
LEFT JOIN nvl.dim_supplier s  ON s.code = f.supplier_code
WHERE f.doc_date BETWEEN %(from_date)s AND %(to_date)s
  AND m.is_stock_item
  AND (f.is_zero_price OR abs(f.pct_vs_prev) >= %(min_pct)s)
ORDER BY f.is_zero_price DESC, abs(f.pct_vs_prev) DESC NULLS LAST
