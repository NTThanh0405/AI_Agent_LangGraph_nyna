-- nvl_cost_by_store.sql – Chi phí NVL theo định mức theo cửa hàng (để so với doanh thu dwh)
-- Tham số: from_date, to_date (date)
SELECT w.name                         AS warehouse_name,
       w.fabi_store_id,
       sum(u.cost_amount)             AS std_material_cost,
       count(*) FILTER (WHERE u.status IN ('OK', 'RESALE_1_1') AND u.cost_amount IS NULL)
                                      AS lines_without_price
FROM nvl.fact_theoretical_usage u
JOIN nvl.dim_warehouse w ON w.code = u.warehouse_code
WHERE u.sale_date BETWEEN %(from_date)s AND %(to_date)s
  AND u.status IN ('OK', 'RESALE_1_1')
GROUP BY w.name, w.fabi_store_id
ORDER BY std_material_cost DESC NULLS LAST
