-- nvl_bom_coverage.sql – Độ phủ định mức: tỷ lệ dòng bán đã trừ được NVL, theo kho
-- Tham số: from_date, to_date (date). Dòng bán = (fabi_sale_key, fabi_item_id, item_seq).
WITH lines AS (
    SELECT DISTINCT warehouse_code, fabi_sale_key, fabi_item_id, item_seq, product_code, status
    FROM nvl.fact_theoretical_usage
    WHERE sale_date BETWEEN %(from_date)s AND %(to_date)s
)
SELECT coalesce(w.name, l.warehouse_code, '(chưa ghép kho)')                    AS warehouse_name,
       count(*)                                                                    AS sale_lines,
       count(*) FILTER (WHERE l.status IN ('OK', 'RESALE_1_1'))                    AS covered_lines,
       round(100.0 * count(*) FILTER (WHERE l.status IN ('OK', 'RESALE_1_1'))
             / nullif(count(*), 0), 1)                                             AS coverage_pct,
       count(*) FILTER (WHERE l.status = 'NO_BOM')                                 AS no_bom,
       count(*) FILTER (WHERE l.status = 'NO_UOM_CONV')                            AS no_uom_conv,
       count(*) FILTER (WHERE l.status = 'NO_WAREHOUSE')                           AS no_warehouse,
       count(*) FILTER (WHERE l.status = 'NO_PRODUCT')                             AS no_product
FROM lines l
LEFT JOIN nvl.dim_warehouse w ON w.code = l.warehouse_code
GROUP BY 1
ORDER BY coverage_pct NULLS FIRST
