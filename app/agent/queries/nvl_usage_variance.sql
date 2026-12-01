-- nvl_usage_variance.sql – Tiêu hao thực tế vs định mức theo KỲ KIỂM KÊ kết thúc trong khoảng ngày
-- Tham số: from_date, to_date (date). Chỉ kỳ có file kiểm kê (A06).
-- variance dương = dùng nhiều hơn định mức.
-- CAST numeric: round(x, 1) không có cho double precision trong PostgreSQL.
SELECT w.name                 AS warehouse_name,
       p.warehouse_code,
       p.from_date            AS period_from,
       p.to_date              AS period_to,
       p.material_code,
       m.name                 AS material_name,
       p.uom_code             AS uom,
       p.actual_usage_qty,
       p.std_usage_qty,
       p.variance_qty,
       CASE WHEN p.std_usage_qty > 0
            THEN round(CAST(100 * p.variance_qty / p.std_usage_qty AS numeric), 1) END AS variance_pct,
       p.count_adjust_qty,
       p.variance_value,
       p.count_adjust_value
FROM nvl.fact_stock_period p
JOIN nvl.dim_material m  ON m.code = p.material_code
JOIN nvl.dim_warehouse w ON w.code = p.warehouse_code
WHERE p.to_date BETWEEN %(from_date)s AND %(to_date)s
  AND p.source_report = 'A06'
  AND m.is_stock_item
ORDER BY abs(p.variance_value) DESC NULLS LAST
