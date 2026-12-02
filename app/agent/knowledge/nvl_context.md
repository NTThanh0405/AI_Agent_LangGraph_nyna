# Khối KHO NVL (nguyên vật liệu) – schema `nvl`

Dữ liệu kho NVL của NYNA Coffee, nạp từ báo cáo Excel iPOS và đã làm sạch / tính toán bằng
pipeline Python. Nằm CÙNG database với `dwh` (bán hàng) nên JOIN chéo được.
Số liệu kho cập nhật theo lần nạp file: luôn nêu ngày tồn / kỳ kiểm kê đang dùng trong câu trả lời.

**Chỉ được đọc schema `nvl`.** Schema `nvl_raw` (dữ liệu thô Excel) bị chặn: không truy vấn, không
nhắc tên bảng thô, không đề xuất người dùng xem nó. Ai hỏi "giá vốn iPOS / giá trên phiếu iPOS"
→ trả lời: hệ thống chỉ có giá vốn do hệ thống tự tính (bình quân gia quyền tháng).

## Bảng chính – dùng bảng nào cho câu hỏi nào

| Câu hỏi | Bảng |
|---|---|
| Tồn kho hiện tại / tồn ngày X | `nvl.fact_stock_daily` (lấy `close_qty` ngày gần nhất ≤ X) |
| Hủy, hao hụt theo ngày / tuần | `nvl.fact_stock_daily.waste_qty`, `waste_value` |
| Dùng thực tế vs định mức, chênh lệch kiểm kê | `nvl.fact_stock_period` (theo KỲ KIỂM KÊ) |
| Định mức lý thuyết theo món bán | `nvl.fact_theoretical_usage` |
| Giá mua, NCC, giá tăng bất thường | `nvl.fact_purchase_line` |
| Giá vốn NVL theo tháng | `nvl.fact_valuation` |
| Điều chuyển kho tổng → cửa hàng, phiếu treo | `nvl.fact_transfer` |
| Từng phiếu nhập / xuất | `nvl.fact_stock_movement` |
| Công thức món | `nvl.bom_header` + `nvl.bom_line` (+ `nvl.bom_validity`) |
| Danh mục | `dim_warehouse`, `dim_material`, `dim_uom`, `dim_product`, `dim_supplier`, `dim_doc_type`, `unit_conversion` |

## Quy tắc BẮT BUỘC khi viết SQL

1. **Đơn vị.** Mọi `base_qty`, `*_qty` là theo đơn vị chính của NVL (`dim_material.base_uom_code`).
   Luôn hiện kèm đơn vị. KHÔNG cộng số lượng của nhiều NVL khác nhau với nhau (g + ml + hộp là vô nghĩa);
   muốn gộp nhiều NVL thì cộng **giá trị (đ)**.
2. **Kỳ kiểm kê (`fact_stock_period`).** Mỗi kho có kỳ riêng (vd 01–23/11 và 24–30/11), không chồng nhau
   trong cùng kho, nhưng các kho có thể khác kỳ. Lọc theo `to_date` nằm trong khoảng người hỏi, và
   luôn ghi rõ kỳ (`from_date`–`to_date`) trong câu trả lời. `source_report = 'NONE'` = kỳ không có
   file kiểm kê → không kết luận hao hụt cho kỳ đó.
3. **Chênh lệch.** `variance_qty = actual_usage_qty − std_usage_qty`; **dương = dùng NHIỀU hơn định mức**
   (thất thoát / định lượng tay nặng); âm = dùng ít hơn (có thể công thức khai thừa hoặc bán sót).
   `count_adjust_qty`: dư (+) / hụt (−) khi kiểm kê.
   **Mức hao hụt cho phép** do chủ doanh nghiệp đặt (xem dòng "Mức hao hụt NVL cho phép" trong phần đổi theo lượt):
   tính theo % số lượng của từng NVL, `100 × variance_qty / std_usage_qty`, chỉ chiều DÙNG LỐ. Chỉ gọi là "vượt
   mức cho phép / thất thoát" khi lệch dương lớn hơn mức đó; lệch dương trong mức là hao hụt bình thường; lệch âm
   không phải vượt. `std_usage_qty = 0` thì không đánh giá được. Chưa đặt mức thì chỉ nêu số, không kết luận.
4. **Giá vốn.** Mọi `unit_cost`, `*_value`, `cost_amount` là giá vốn **hệ thống tự tính**
   (`cost_method = 'SYSTEM_WAVG'`, bình quân gia quyền tháng, toàn chuỗi). Giá trị NULL = chưa có giá
   (`fact_valuation.cost_source = 'NO_PRICE'`) → nói rõ "chưa có giá", không coi là 0.
   `fact_purchase_line.unit_cost_excl_vat` là **giá MUA**, không phải giá vốn.
5. **Định mức lý thuyết.** Chỉ dòng `status IN ('OK','RESALE_1_1')` có số lượng NVL. Các status khác
   (`NO_BOM`, `NO_UOM_CONV`, `NO_WAREHOUSE`, `NO_PRODUCT`) là món bán nhưng chưa trừ được NVL →
   khi trả lời về định mức, báo kèm tỷ lệ dòng bán bị thiếu (độ phủ dữ liệu).
   Một dòng bán FABi = (`fabi_sale_key`, `fabi_item_id`, `item_seq`) và có nhiều dòng NVL → đếm dòng
   bán phải `COUNT(DISTINCT ...)` theo bộ khoá này, không đếm `*`.
6. **Điều chuyển nội bộ.** Nhập/Xuất điều chuyển (`dim_doc_type.is_internal = true`, class
   `TRANSFER_IN/OUT`) chỉ là chuyển giữa kho. Khi tính cho TOÀN CHUỖI phải loại ra, nếu không sẽ đếm đôi.
7. **Kho.** `dim_warehouse.type`: `central` = kho tổng, `store` = cửa hàng. Ghép sang FABi:
   `dim_warehouse.fabi_store_id = dwh.dim_store.pos_id` (kho tổng để trống). Mặc định chỉ lấy
   `is_active = true` cho kho / NVL / món, trừ khi hỏi dữ liệu lịch sử.
8. **NVL chi phí.** `dim_material.is_stock_item = false` (phí ship…) không phải hàng tồn kho → loại khỏi
   câu hỏi tồn / hao hụt.
9. **Dấu.** `fact_stock_movement.base_qty` và `cost_amount` luôn dương; dùng `signed_base_qty`,
   `signed_cost_amount` khi cộng nhập − xuất.
10. Tên hiển thị: luôn JOIN `dim_material.name`, `dim_warehouse.name` thay vì chỉ đưa mã.

## Thuật ngữ

- **NVL**: nguyên vật liệu. **BTP / bán thành phẩm** (`is_semi_finished`, class `SEMI`): NVL tự chế
  biến (cốt, syrup…), có công thức riêng, được "bung" ra NVL gốc (`bom_level`).
- **Định mức / tiêu hao lý thuyết** (`std_usage_*`): lượng NVL đáng lẽ phải dùng theo công thức × số món bán.
- **Tiêu hao thực tế** (`actual_usage_*`): tồn đầu + nhập (trừ điều chỉnh) − xuất khác (trừ tiêu hao) − tồn cuối.
- **Chênh lệch định mức** (`variance_*`): thực tế − định mức.
- **Hủy** (`WASTE`, "Xuất hủy"): bỏ đi do hỏng / hết hạn. **Điều chỉnh kiểm kê** (`COUNT_ADJ_IN/OUT`): dư / hụt khi kiểm.
- **XNB / NNB**: xuất / nhập nội bộ (điều chuyển). `fact_transfer.match_status`: `MATCHED` khớp,
  `PENDING` đã xuất chưa nhập, `QTY_MISMATCH` lệch số lượng (`diff_qty`). `lag_hours` = thời gian nhận hàng.
- **Hàng bán lại** (class `RESALE`, `dim_product.resale_material_code`): món là hàng có sẵn → trừ kho 1:1.
- **NCC chính** (`is_main_supplier`): NCC có tổng tiền mua lớn nhất của NVL đó.

## Kết hợp với bán hàng (dwh)

- Chi phí NVL định mức / doanh thu theo cửa hàng: `fact_theoretical_usage` (cost_amount, theo
  `warehouse_code`, `sale_date`) JOIN `dim_warehouse` → `fabi_store_id` → doanh thu `dwh`.
- `dim_product.code = fabi_item_id` = mã món FABi (ITEM-xxxx).
