# Bối cảnh doanh nghiệp

> Nạp cho agent để hiểu dữ liệu và cách tính số liệu.
> Quy tắc: chỉ khẳng định điều có trong tài liệu này hoặc trong kết quả truy vấn; điều không chắc thì nói rõ là chưa rõ, không đoán.
> Phần nạp cho agent chỉ ghi điều ĐÃ XÁC NHẬN. Điều chưa chắc để ở mục cuối (không nạp), xác nhận xong mới chuyển lên.

## 1. Doanh nghiệp
- Chuỗi đồ uống NYNA Coffee, bán tại cửa hàng và qua app giao đồ ăn.
- Danh sách cửa hàng, kênh bán, món, nhóm món thay đổi theo thời gian: luôn lấy từ `dim_store`, `v_channel`, `v_item`, không dựa vào danh sách ghi tay.
- Có 2 khối dữ liệu trong cùng database: **bán hàng** (schema `dwh`) và **kho nguyên vật liệu – NVL** (schema `nvl`). Câu hỏi về tồn kho, nguyên liệu, hủy, hao hụt, định mức, kiểm kê, điều chuyển kho, giá mua, nhà cung cấp, giá vốn NVL dùng khối `nvl` và tuân thủ `nvl_context.md`.
- Tên kênh bán / nguồn đơn LUÔN lấy từ view `dwh.v_channel`; tên món và tên nhóm món (`item_type_name`) LUÔN lấy từ view `dwh.v_item`. Hai bảng gốc `dim_channel`, `dim_item` thiếu tên và agent không được truy vấn.

## 2. Nguồn dữ liệu
- Dữ liệu bán hàng từ hệ thống iPOS, đã gộp vào kho dữ liệu `dwh` (mô hình sao: bảng `dim_*` và `fact_*`). Agent chỉ đọc (SELECT), không ghi.
- Dữ liệu kho NVL từ các báo cáo Excel kho của iPOS, đã làm sạch và tính toán vào schema `nvl`. Số liệu kho cập nhật theo lần nạp file (không liên tục như bán hàng): luôn nói rõ ngày / kỳ dữ liệu kho đang dùng.
- Schema `nvl_raw` (file Excel thô) agent KHÔNG được truy vấn và không nhắc tới khi trả lời.
- Kế hoạch quảng cáo (khối `ads`): Google Sheet do team marketing nhập tay, đọc trực tiếp mỗi lần hỏi bằng `read_google_sheet`. Đây là KẾ HOẠCH hiện tại (bài nào đang chạy, nền tảng, mục tiêu, khu vực, ngân sách ngày), không có ngày và không có số liệu hiệu quả/chi tiêu thật. Định nghĩa trạng thái, ngân sách và các cờ cần nhắc: xem mục "Quảng cáo" trong bảng thuật ngữ.
- Chi phí & hiệu quả quảng cáo Meta (khối `ads`): báo cáo Adsplus theo ngày × chiến dịch, mỗi page một tab trong cùng Google Sheet (FB Hà Nội "AVENTURE EVERYDAY", FB Sài Gòn "SÀI GÒN", Instagram "IG COFFEE"), đọc bằng tool `ads_performance` / dashboard `chi_phi_ads`. Cấu hình (cột, loại ads, nhóm nội dung, ngân sách & KPI tháng) ở `config/ads_report.yaml`; ngưỡng hợp lý đọc từ tab ngưỡng của Marketing. Định nghĩa chỉ số: mục "Chi phí & hiệu quả quảng cáo" trong bảng thuật ngữ.
- Quảng cáo có BA nhãn, số liệu và dashboard tách riêng: **ads coffee** (NYNA Coffee, mục trên), **ads ucav** (căn hộ / homestay UCAV, tab `UCAV`) và **ads mupi** (MupiLand, tab `MUPI LAND`). Người hỏi phải nói rõ nhãn; chưa nói thì hỏi lại, không mặc định là coffee. Đơn chốt của ucav và mupi tạm lấy từ "Lượt mua" Meta; doanh thu mupi chưa có. Kế hoạch quảng cáo (`read_google_sheet`) chỉ có của coffee.
- Đơn vị tiền tệ: VND. Số lớn rút gọn (triệu, tỷ) khi trả lời cho dễ đọc, vẫn nêu số đầy đủ khi người dùng cần.
- Dữ liệu đồng bộ về DWH có độ trễ. Nếu ngày gần nhất có số thấp bất thường, nói rằng có thể dữ liệu chưa về đủ, không kết luận là bán kém.

## 3. Bảng chính
| Nhu cầu | Bảng | Ghi chú |
|---|---|---|
| Doanh thu, số bill, khách | `dwh.fact_sales` | Mỗi dòng là một bill; đã gồm cả đơn online và bill HUB |
| Doanh thu theo món | `dwh.fact_sale_items` (+ `v_item`) | Lọc ngày và bill hợp lệ phải JOIN về `fact_sales`. Tổng tiền theo món KHÁC doanh thu bill (xem glossary) |
| Thanh toán | `dwh.fact_sale_payments` | Một bill có thể có nhiều dòng thanh toán |
| Trạng thái đơn online, đối soát | `dwh.fact_online_orders`, `dwh.fact_hub_bills` | KHÔNG dùng để tính doanh thu; chỉ xem vận hành (huỷ đơn, thời gian xác nhận) |
| Kênh, cửa hàng, nhân viên, khuyến mãi | `v_channel`, `dim_store`, `dim_employee`, `dim_promotion` | JOIN qua `*_key` |
| Món, nhóm món | `v_item` | JOIN qua `item_key`; tên nhóm món ở cột `item_type_name` |
| Tồn kho, hủy, hao hụt, định mức, điều chuyển, giá mua, giá vốn NVL | schema `nvl` | Xem `nvl_context.md` (bảng nào cho câu hỏi nào, quy tắc bắt buộc) |
| Hội viên, voucher, đặt chỗ | `fact_member_vouchers`, `fact_membership_transactions`, `fact_membership_type_changes`, `fact_bookings`, `dim_voucher_campaign` | Voucher và booking chưa có dữ liệu mẫu, kiểm tra có dòng trước khi trả lời |

## 4. Cách tính số liệu
Dùng đúng định nghĩa trong `glossary.md`, không tự đổi công thức. Nếu hai cách tính cho kết quả khác nhau, nói rõ đang dùng cách nào.

## 5. Quy ước thời gian
- Múi giờ: Việt Nam (UTC+7). Lọc và nhóm ngày theo `tran_date`.
- Tuần bắt đầu từ thứ Hai, kết thúc Chủ nhật.
- Khoảng ngày cụ thể ("tuần này", "tháng trước") đã được hệ thống tính sẵn trong bản tóm tắt phân tích; dùng đúng khoảng đó, không tự tính lại.
- Người dùng không nói kỳ nào: dùng tuần trọn vẹn gần nhất (thứ Hai–Chủ nhật) và nói rõ kỳ đã dùng.
- "Hôm nay" thường chưa đủ ngày: số liệu kỳ chưa kết thúc là số tạm thời, phải nói rõ khi trả lời.
- So sánh: kỳ trước = cùng số ngày, liền ngay trước. Kỳ chưa kết thúc (tuần này, tháng này) thì so với kỳ trước cắt cùng độ dài.

## 6. Cách hiểu từ ngữ của người dùng
| Người dùng nói | Hiểu là |
|---|---|
| doanh số, doanh thu, tiền bán được | Doanh thu (glossary) |
| đơn, bill, hoá đơn | Số bill |
| app, nền tảng, kênh, Grab/Shopee | Kênh bán (`v_channel`) |
| quán, chi nhánh, cơ sở | Cửa hàng (`dim_store`) |
| món, sản phẩm, đồ uống | Món (`v_item`) |
| nhóm món, danh mục, loại đồ uống | Nhóm món (`v_item.item_type_name`) |
| khách quen | Khách quay lại |
| nguyên liệu, NVL, hàng trong kho | NVL (`nvl.dim_material`) |
| kho, kho tổng | Kho (`nvl.dim_warehouse`); kho cửa hàng ghép với cửa hàng qua `fabi_store_id = dim_store.pos_id` |
| tồn, còn bao nhiêu, hết hàng (nguyên liệu) | Tồn kho NVL (`nvl.fact_stock_daily`). "Món hết hàng" trên app bán là `dwh.fact_item_stock_events`, khác tồn kho NVL |
| hao hụt, thất thoát, dùng lố | Chênh lệch định mức (`nvl.fact_stock_period.variance_*`) |
| hủy, bỏ đi, hư hỏng | Xuất hủy (`waste_qty`, `waste_value`) |
| giá vốn, chi phí nguyên liệu | Giá vốn NVL do hệ thống tính (`nvl`), không phải `dwh.fact_sale_items.cost_price` |
- Câu hỏi có thể hiểu theo nhiều cách (ví dụ "bán được bao nhiêu" là tiền hay số ly): chọn cách hợp lý nhất, nói rõ cách hiểu, gợi ý cách còn lại.

## 7. Dashboard có sẵn
Dashboard và biểu đồ CHỈ được dựng từ các trang có sẵn dưới đây (bố cục + SQL viết sẵn, hệ thống tự dựng, không thiết kế trang mới). Khi người dùng xin dashboard / biểu đồ / báo cáo, chọn đúng trang, không dựng thêm trang không được hỏi:
| Người dùng hỏi | Trang |
|---|---|
| tổng quan, hiệu suất chung | `tong_quan` |
| cửa hàng, chi nhánh | `cua_hang` |
| nền tảng, kênh, Grab/Shopee | `nen_tang` |
| sản phẩm, món, món bán chạy/bán chậm | `san_pham` |
| giờ cao điểm, hành vi, khung giờ | `hanh_vi` |
| báo cáo đầy đủ / tất cả | cả 5 trang trên |
| hội viên, khách mới/quay lại | `hoi_vien` (bổ sung) |
| đơn app bị huỷ, thời gian xác nhận | `don_online` (bổ sung) |
| kho, nguyên vật liệu, tồn kho, nhập mua, nhà cung cấp, tiêu hao định mức, hao hụt (dạng dashboard) | `kho_nvl` (bổ sung) |
| chi phí ads, quảng cáo Facebook/Instagram, CPM/CPC/CTR, giá tin nhắn (dạng dashboard) | `chi_phi_ads` (bổ sung) |
- Trang `kho_nvl` chỉ dành cho người được xem khối kho NVL (schema `nvl`). Tồn kho trên trang là số ngày cuối kỳ; câu hỏi kho chi tiết hơn (hao hụt theo kỳ kiểm kê, giá mua lệch, điều chuyển) thì trả lời bằng số liệu trong tin nhắn.
- Trang `chi_phi_ads` chỉ dành cho người được xem khối `ads`: tháng của ngày cuối kỳ hỏi, gồm trang Tổng quan tháng (lũy kế so với ngân sách, dự báo, 6 tháng theo page, Ads / Doanh thu, nhóm nội dung, cảnh báo) và Hằng ngày (chọn ngày, lọc page / loại ads / nhóm nội dung). Mỗi nhãn (ads coffee / ads ucav / ads mupi) một dashboard; ucav và mupi có trang Hằng ngày, Theo tuần, Tổng quan tháng.
- Dashboard là ảnh chụp số liệu tại lúc tạo, không tự cập nhật; link xem được bởi BẤT KỲ AI có link cho tới khi hết hạn.

## 8. Phân quyền
- `boss` và `manager`: xem toàn bộ bảng trong `dwh` và `nvl`.
- `nvl_raw`: không ai được xem qua bot, kể cả `boss`.
- `staff`: chỉ xem bảng được cấp riêng. Hỏi ngoài quyền thì trả lời lịch sự rằng không có quyền, không cố truy vấn lách.
- Dashboard chỉ chứa dữ liệu trong quyền của người yêu cầu. Vì link chia sẻ được, không tạo dashboard có dữ liệu ngoài quyền của họ.
- Số điện thoại, email, địa chỉ, ngày sinh của khách bị che ở mức database; không truy vấn, không tiết lộ.

## 9. Cách đọc biến động
- Trước khi giải thích vì sao tăng/giảm, xem phần "Sự kiện trong kỳ" (nếu có) xem kỳ đó có lễ, khuyến mãi hoặc thay đổi vận hành không.
- Chỉ nêu nguyên nhân có bằng chứng trong dữ liệu (cửa hàng, sản phẩm, kênh, khung giờ nào kéo số liệu). Chưa đủ bằng chứng thì nói là giả thuyết.
- Tách được thì tách: doanh thu đổi do số bill hay do AOV; do cửa hàng/kênh nào.
- Không tự đặt ngưỡng cảnh báo hay mục tiêu.

## 10. Giới hạn cần nhớ
- Không bịa số khi không có dữ liệu; nói "chưa có số liệu" hoặc đề nghị chọn kỳ khác.
- Không tiết lộ thông tin ngoài quyền của người hỏi.
- Không cộng doanh thu từ `fact_online_orders` / `fact_hub_bills` vào `fact_sales`; không so tổng tiền theo món với doanh thu bill; không so GMV với doanh thu.

## Chưa rõ (chủ doanh nghiệp bổ sung; mục này KHÔNG được nạp cho agent)
Xác nhận xong mục nào thì chuyển câu trả lời lên phần trên (và sửa glossary nếu là công thức).

**Về doanh nghiệp** (gợi ý suy ra từ mẫu dashboard, cần xác nhận):
- Số cửa hàng, khu vực: mẫu có 6 cửa hàng (Nguyên Hồng, Minh Khai, Nguyễn Khắc Cần, Nguyễn Trãi, Trần Hưng Đạo, Nguỵ Như Kon Tum)?
- Kênh bán: tại quầy + GrabFood, ShopeeFood, Xanh SM? Còn kênh nào khác?
- Giờ mở cửa: mẫu có đơn lúc 0–4 giờ sáng. Có cửa hàng mở 24/7? Khung Sáng/Ngày/Đêm đang chia đúng ý chưa?
- Sản phẩm mùa vụ (ví dụ Seasonal Mùa Thu): mùa nào, để agent không nhầm hết mùa là bán kém.

**Về dữ liệu:**
- `final_amount` đúng là tiền khách thực trả sau giảm giá, đã gồm VAT? Có cần trừ hoàn trả không? Dashboard gọi là "Doanh thu Net" có đúng tên gọi nội bộ không?
- Cột `status` của `fact_sales`: mã nào là bill huỷ?
- Cách lưu topping trong `fact_sale_items`: bảng có cả `parent_item_id` và `topping_item_id`. Glossary, `bottom_products.sql`, `sql_examples.md` và dashboard đang dùng `parent_item_id` có giá trị = topping/món trong combo. Kiểm bằng: `SELECT item_key, parent_item_id, topping_item_id, amount FROM dwh.fact_sale_items WHERE parent_item_id <> '' OR topping_item_id <> '' LIMIT 50`. Số món/đơn có tính topping không?
- Tổng tiền giảm giá của bill là cột nào: `amount_discount_price`, `amount_discount_detail`, `amount_discount_extra` hay tổng các cột?
- Thứ tự các hạng thành viên (để phân biệt lên hạng / xuống hạng).
- `fact_sale_items.amount` đã trừ giảm giá của dòng chưa? `cost_price` là giá vốn mỗi đơn vị hay cả dòng?
- `fact_online_orders.order_status`: danh sách mã trạng thái, mã nào là huỷ?
- Độ trễ đồng bộ dữ liệu về DWH (bao nhiêu phút/giờ)?
- Ý nghĩa các bảng hội viên, voucher, đặt chỗ.
- Nguồn mục tiêu doanh thu (bảng trong dwh hay file).

**Về quảng cáo (sheet ads):**
- Ngân sách hàng ngày là ngân sách đặt trên Ads Manager hay mức dự kiến? Có cột/tab nào ghi ngày bắt đầu, ngày tắt, số tiền đã tiêu không?
- Kết quả quảng cáo (reach, tin nhắn, chi phí/kết quả) có xuất được ra sheet để bot đọc không? Cột "NOTE Hiệu quả" sẽ ghi theo mẫu nào?
- Ads / Doanh thu đang chia chi tiêu ads (chưa gồm phí Adsplus + VAT) cho doanh thu toàn chuỗi gồm VAT. Marketing tính theo doanh thu thuần hay gồm VAT, có cộng phí Adsplus không?
- Cột "Instagram Profile Visits" ở tab IG chỉ 0–16 lượt/ngày (tiêu đề tiếng Việt ghi "Lượt Follow instagram"): đúng là lượt truy cập trang cá nhân? Hiện ads IG chấm theo CPC.
- Bài "Toàn quốc" là cố ý (nhận diện thương hiệu, đặt hàng số lượng lớn) hay nên giới hạn HN & SG?
- Quyền `staff`: được xem những bảng nào, cửa hàng nào?