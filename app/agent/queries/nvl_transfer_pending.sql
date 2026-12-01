-- nvl_transfer_pending.sql – Phiếu điều chuyển chưa nhận hoặc lệch số lượng
-- Tham số: from_date, to_date (date) theo ngày xuất
SELECT t.out_date,
       t.out_doc_code,
       t.in_doc_code,
       wf.name           AS from_warehouse,
       wt.name           AS to_warehouse,
       t.material_code,
       m.name            AS material_name,
       m.base_uom_code   AS uom,
       t.out_qty,
       t.in_qty,
       t.diff_qty,
       t.diff_value,
       t.lag_hours,
       t.match_status
FROM nvl.fact_transfer t
JOIN nvl.dim_material m        ON m.code = t.material_code
LEFT JOIN nvl.dim_warehouse wf ON wf.code = t.from_warehouse_code
LEFT JOIN nvl.dim_warehouse wt ON wt.code = t.to_warehouse_code
WHERE t.out_date BETWEEN %(from_date)s AND %(to_date)s
  AND t.match_status IN ('PENDING', 'QTY_MISMATCH')
ORDER BY t.match_status, abs(t.diff_value) DESC NULLS LAST, t.out_date
