-- nvl_waste.sql – NVL xuất hủy trong khoảng ngày, theo kho × NVL (giá trị lớn trước)
-- Tham số: from_date, to_date (date)
SELECT w.name               AS warehouse_name,
       d.warehouse_code,
       d.material_code,
       m.name               AS material_name,
       m.base_uom_code      AS uom,
       sum(d.waste_qty)     AS waste_qty,
       sum(d.waste_value)   AS waste_value
FROM nvl.fact_stock_daily d
JOIN nvl.dim_material m  ON m.code = d.material_code
JOIN nvl.dim_warehouse w ON w.code = d.warehouse_code
WHERE d.date BETWEEN %(from_date)s AND %(to_date)s
  AND d.waste_qty <> 0
GROUP BY w.name, d.warehouse_code, d.material_code, m.name, m.base_uom_code
ORDER BY waste_value DESC NULLS LAST
