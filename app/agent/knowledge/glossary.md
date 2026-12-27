# Bảng thuật ngữ

> Mỗi chỉ số: tên → công thức → bảng/cột → lưu ý. Bot, thư mục `queries/` và dashboard
> (`dashboard_presets.py`) phải dùng ĐÚNG các định nghĩa này; đổi công thức thì đổi cả ba nơi.

## Quy ước chung
- Tiền tệ: VND. Giá trong `dwh.fact_sales` đã GỒM VAT.
- Ngày: nhóm theo `fact_sales.tran_date` (DATE, đã là ngày Việt Nam). Giờ trong ngày: `tran_ts AT TIME ZONE 'Asia/Ho_Chi_Minh'`.
- Bill hợp lệ: `dwh.fact_sales.is_deleted = FALSE`. Chưa lọc theo `status` vì chưa rõ mã nào là bill huỷ.
- Doanh thu bán hàng lấy từ `dwh.fact_sales`. Đơn online và bill HUB đã nằm trong bảng này nên KHÔNG cộng thêm từ `fact_online_orders` hay `fact_hub_bills`.

## Giá trị "không xác định" (khoá -1)
- Cửa hàng, nhân viên, khách, kênh, món, khuyến mãi không xác định đều có khoá `-1`.
- Khi XẾP HẠNG (top cửa hàng, top món, kênh lớn nhất): loại `-1` ra.
- Khi tính TỔNG (tổng doanh thu, tổng số bill): GIỮ `-1`, nếu không tổng sẽ thấp hơn thực tế. Khi liệt kê theo nhóm, hiện `-1` thành một dòng riêng tên "Không xác định".

## Doanh thu (Revenue) — trên dashboard ghi là "Doanh thu Net"
- Công thức: SUM(`fact_sales.final_amount`) của bill hợp lệ.
- Ý nghĩa: tiền khách thực trả SAU giảm giá, ĐÃ GỒM VAT. Chữ "Net" trên dashboard nghĩa là "sau giảm giá", KHÔNG phải "sau thuế".
- Người dùng nói "doanh số", "doanh thu", "tiền bán được" mà không nói rõ → hiểu là Doanh thu này và nói rõ cách hiểu trong câu trả lời.

## Số đơn / Số bill
- COUNT(*) trên `fact_sales` của bill hợp lệ (mỗi dòng là một bill).

## AOV (Giá trị đơn trung bình)
- Doanh thu / Số bill. Số bill = 0 thì trả "không có dữ liệu", không chia cho 0.

## Số món/đơn
- SUM(`fact_sale_items.quantity`) / Số bill, chỉ tính dòng món thuộc bill hợp lệ.
- Hiện đang tính MỌI dòng món, kể cả topping và món tặng. Chưa chốt có nên bỏ topping hay không (xem mục Topping).

## Doanh thu theo món
- SUM(`fact_sale_items.amount`), JOIN về `fact_sales` để lọc ngày và bill hợp lệ; bỏ món tặng (`is_gift IS NOT TRUE`).
- Tổng doanh thu theo món KHÁC Doanh thu (bill), vì giảm giá cả bill, phí dịch vụ, phí ship nằm ở cấp bill. Không so hay cộng hai con số này với nhau. Hỏi "món X chiếm bao nhiêu % doanh thu" → chia cho tổng doanh thu theo món, và nói rõ đang chia cho cái gì.

## Món bán chạy / Món bán chậm
- Bán chạy: xếp Doanh thu theo món giảm dần (`queries/top_products.sql`).
- Bán chậm: xếp tăng dần, chỉ món chính (bỏ topping/món con), gồm cả món không bán được trong kỳ nhưng có bán trong 28 ngày trước đó (`queries/bottom_products.sql`).

## Topping / món con
- Dòng `fact_sale_items` có `parent_item_id` khác rỗng được coi là topping hoặc món trong combo. (Giả định, chưa xác nhận.)

## Nhóm món
- Tên nhóm món: `dwh.v_item.item_type_name` (JOIN theo `item_key`). Không hiển thị mã `item_type_id` cho người đọc.

## Kênh bán / Nền tảng
- "Kênh", "nền tảng", "app" là một. Lấy từ `dwh.v_channel` qua `fact_sales.channel_key`.
- Tên hiển thị: `source_name`, rỗng thì `channel`, rỗng nữa thì `source_id`; `channel_key = -1` → "Không xác định".
- Tên kênh cụ thể (ví dụ GrabFood) phải xem bằng `SELECT DISTINCT channel, source_name FROM dwh.v_channel` trước khi lọc, không đoán.

## Cửa hàng / Khu vực
- Cửa hàng: `dim_store.store_name` qua `fact_sales.store_key`.
- Khu vực: `dim_store.pos_city_name`; rỗng → "Chưa rõ".

## Khung giờ (ca)
- Sáng: 5:00–9:59 (5 giờ). Ngày: 10:00–21:59 (12 giờ). Đêm: 22:00–4:59 (7 giờ). Theo giờ của `tran_ts`.
- "Số đơn trung bình mỗi giờ" của một khung = số bill trong khung / số giờ của khung.

## Kỳ trước và % thay đổi
- Kỳ trước = khoảng có CÙNG SỐ NGÀY, liền ngay trước kỳ đang xét (tuần 02–08/11 → kỳ trước 26/10–01/11).
- % thay đổi = (kỳ này − kỳ trước) / kỳ trước. Kỳ trước = 0 hoặc không có → "không có số liệu kỳ trước".
- Chỉ số là tỉ lệ (tỉ trọng, tỉ lệ huỷ): nói chênh lệch bằng "điểm %" (25% → 27% là tăng 2 điểm %).

## Tỉ trọng
- Phần / tổng của cùng chỉ số trong cùng phạm vi. Luôn nói rõ "tỉ trọng trên cái gì" (ví dụ: GrabFood chiếm 81% doanh thu CỦA CỬA HÀNG Nguyên Hồng, khác với 81% doanh thu toàn chuỗi).

## Tuần
- Lịch: bắt đầu thứ Hai, kết thúc Chủ nhật. "Tháng" là tháng dương lịch.
- Biểu đồ "theo tuần" trên dashboard: các khối 7 ngày tính lùi từ ngày cuối kỳ. Trùng với tuần lịch khi kỳ kết thúc vào Chủ nhật.

## Khách
- Số khách: COUNT(DISTINCT `customer_key`) với `customer_key <> -1`.
- Khách mới: khách thành viên có bill hợp lệ đầu tiên (MIN(`tran_date`) trên toàn lịch sử) nằm trong kỳ. DWH chỉ có dữ liệu từ một mốc nên khách cũ giai đoạn đầu có thể bị tính là mới.
- Khách quay lại: khách thành viên có bill trong kỳ và đã có ít nhất 1 bill hợp lệ TRƯỚC kỳ.
- Khách vãng lai: `customer_key = -1` (không có mã hội viên hoặc khách giả của đối tác). Không đếm vào số khách, nhưng doanh thu của họ vẫn nằm trong tổng doanh thu.
- Tần suất mua: số bill của khách thành viên / số khách. Chi tiêu TB mỗi khách: doanh thu của khách thành viên / số khách.

## Đơn online (vận hành, KHÔNG phải doanh thu)
- Nguồn `dwh.fact_online_orders`. Chỉ dùng để xem vận hành đơn app; doanh thu vẫn lấy từ `fact_sales`.
- Tỉ lệ huỷ: số đơn có `order_status` chứa CANCEL/REJECT/FAIL / tổng số đơn. (Giả định theo tên trạng thái, chưa xác nhận danh sách mã.)
- GMV (giá trị đơn): SUM(`total_amount`) của đơn không huỷ. GMV KHÔNG phải doanh thu, không so trực tiếp với doanh thu.
- Thời gian xác nhận TB: trung bình (`time_confirmed_ts` − `created_ts`), tính bằng phút, chỉ tính đơn có giờ xác nhận.

## Kho NVL (schema `nvl`)
- Định nghĩa tồn kho, hủy, tiêu hao thực tế, định mức, chênh lệch, điều chuyển, giá mua, giá vốn NVL: xem `nvl_context.md`. Không tự đặt công thức khác.
- "Giá vốn" / "chi phí nguyên liệu": luôn là giá vốn NVL hệ thống tính trong `nvl` (bình quân gia quyền tháng, toàn chuỗi). KHÔNG dùng `dwh.fact_sale_items.cost_price` (chưa xác nhận ý nghĩa).
- Chi phí NVL theo định mức của một kỳ: SUM(`nvl.fact_theoretical_usage.cost_amount`) với `status IN ('OK','RESALE_1_1')`. Luôn báo kèm độ phủ định mức (tỉ lệ dòng bán đã trừ được NVL); độ phủ thấp thì chi phí này thấp hơn thực tế.
- Tỉ lệ chi phí NVL / doanh thu (food cost %): chưa chốt công thức với chủ doanh nghiệp. Doanh thu (`final_amount`) đã GỒM VAT còn giá vốn NVL thì không, nên nếu người dùng hỏi, nói rõ đang chia cho doanh thu gồm VAT và đây là số tham khảo.

## Quảng cáo (khối `ads`, Google Sheet kế hoạch quảng cáo)
- Nguồn: tab "ke_hoach_qc" đọc trực tiếp bằng `read_google_sheet`, mỗi dòng một bài quảng cáo. KHÔNG có trong database, không viết SQL.
- Trạng thái: **Đang chạy** = `Đã set` TRUE và `Đã tắt` FALSE. **Đã tắt** = `Đã tắt` TRUE. **Chưa lên** (kế hoạch/nháp) = `Đã set` FALSE và có nội dung. Dòng chỉ có STT/ô tích là dòng trống, không đếm.
- Ngân sách hàng ngày: VND/ngày, dấu chấm là phân cách hàng nghìn ("80.000" = 80 nghìn ₫). Tổng ngân sách ngày = cộng cột này của các bài **đang chạy** (bài đã tắt / chưa lên không tính). Ô trống = "chưa ghi ngân sách", KHÔNG coi là 0 và phải nêu tên/STT bài đó.
- Ngân sách ước tính tháng = tổng ngân sách ngày × 30. Luôn nói rõ đây là ước tính theo kế hoạch, KHÔNG phải số tiền đã chi: sheet không có ngày bắt đầu/kết thúc hay chi tiêu thực tế.
- Phân rã nên báo: số bài + ngân sách ngày theo `Nền tảng` (Facebook/Instagram), theo `Mục tiêu` (Tương tác/Tiếp cận/Tin nhắn), theo khu vực; tỉ trọng ngân sách từng nhóm.
- Khu vực ghi tay, gộp khi đếm: "HN" = Hà Nội; "SG" = Sài Gòn/TP.HCM; "HN & SG", "HN&SG", "HN-SG", "Hà Nội và Sài Gòn" là cùng một nhóm. Cửa hàng chỉ có ở Hà Nội và TP.HCM, nên bài nhắm "Toàn quốc" cần nêu là có thể tốn ngân sách ngoài khu vực có cửa hàng.
- Hiệu quả: tab kế hoạch KHÔNG có lượt tiếp cận, tương tác, tin nhắn, CPM, CPC hay chi phí thực (số đó ở mục "Chi phí & hiệu quả quảng cáo" bên dưới, tool `ads_performance`). Cột `NOTE Hiệu quả` trống thì nói "chưa có ghi nhận hiệu quả", không tự đánh giá bài nào hiệu quả hơn. Không tính ROAS bằng doanh thu `dwh`: doanh thu không gắn được với bài quảng cáo; nếu người dùng muốn đặt cạnh doanh thu thì chỉ là tham khảo, không kết luận nhân quả.
- Cờ cần nhắc khi phân tích (chỉ nêu khi thấy trong dữ liệu):
  - Bài **đang chạy** có nội dung theo mùa/sự kiện đã qua so với hôm nay (Tết, "tháng 3", "hè", "mùa thu"...): đề nghị kiểm tra có nên tắt.
  - Bài đang chạy trùng nội dung/tiêu đề với bài khác: có thể chồng đối tượng, tự cạnh tranh nhau.
  - Bài đang chạy thiếu ngân sách hoặc thiếu khu vực.
  - Bài chưa lên (`Đã set` FALSE) có nội dung: nêu để người dùng biết đang chờ.
  - Mọi bài cùng một mức ngân sách bất kể mục tiêu: chỉ nêu là quan sát, không tự đề xuất mức ngân sách.

## Chi phí & hiệu quả quảng cáo (Meta Ads, tool `ads_performance`, dashboard `chi_phi_ads`)
- Nguồn: báo cáo Adsplus theo ngày × chiến dịch (mỗi page một tab). Tên chiến dịch "Adsplus | Page | Mã | Loại | Tên bài": Loại `TT` = tương tác, `Mess` = tin nhắn, `IG` = Instagram; loại khác (vd Threads) vẫn cộng chi tiêu nhưng không chấm.
- Chi tiêu = số Adsplus báo, CHƯA gồm phí dịch vụ Adsplus 15% và VAT 8%. Số 2–3 ngày gần nhất có thể còn được Adsplus cập nhật lại.
- Công thức (cộng tiền và lượt trước, chia sau; không lấy trung bình các tỉ lệ): CPM = chi tiêu ÷ hiển thị × 1.000; CTR = click ÷ hiển thị; CPC = chi tiêu ÷ click; giá tương tác = chi tiêu ads TT ÷ tương tác ads TT; giá tin nhắn = chi tiêu ads Mess ÷ tin nhắn ads Mess; tần suất = hiển thị ÷ tiếp cận (chỉ cho một chiến dịch một ngày: tiếp cận không cộng được).
- Chấm theo ngưỡng hợp lý của Marketing (tab ngưỡng, cột COFFEE): chi phí cao hơn cận trên = Xấu, thấp hơn cận dưới = Tốt, trong khoảng = Đạt; CTR ngược lại. Mỗi loại ads chấm theo đúng mục tiêu (TT theo giá tương tác, Mess theo giá tin nhắn, IG theo CPC). Thẻ toàn tài khoản dùng ngưỡng Facebook.
- Chiến dịch ngoài ngưỡng (cảnh báo): có chi tiêu mà chỉ số chính xấu hơn cận trên, hoặc chi tiền mà 0 kết quả; xếp theo mức vượt (chỉ số ÷ cận trên).
- Lũy kế tháng: Ads TB/ngày = lũy kế ÷ số ngày đã chạy; dự báo cả tháng = TB/ngày × số ngày trong tháng; kế hoạch/ngày = ngân sách tháng ÷ số ngày trong tháng. Ngân sách tháng = KPI doanh thu × tỉ lệ Ads/Doanh thu mục tiêu (config/ads_report.yaml) khi chưa ghi sẵn.
- Ads / Doanh thu = chi phí ads lũy kế ÷ doanh thu toàn chuỗi cùng kỳ (doanh thu như mục Doanh thu ở trên). "1đ ads → Xđ doanh thu" là nghịch đảo. Đây KHÔNG phải ROAS: doanh thu không gắn được với từng chiến dịch.
- Riêng ads ucav và ads mupi: CR1 = tin nhắn ÷ lượt nhấp vào liên kết (bài Mess); CR2 = đơn chốt ÷ tin nhắn; chi phí / đơn = chi tiêu ÷ đơn chốt; đơn chốt và doanh thu tạm lấy từ "Lượt mua" Meta ghi nhận. Ngưỡng ucav theo từng kênh (config/ads_ucav.yaml), nhóm B2B ROH có ngưỡng riêng; bài chạy dưới 3 ngày là "máy đang học", không chấm. Mupi chưa có ngưỡng.
- Nhóm nội dung (Không gian, Chi nhánh, Sản phẩm, Workshop, Mùa & ưu đãi, Khác) xếp theo từ khoá trong tên bài, cấu hình ở config/ads_report.yaml.

## Mục tiêu (Target)
- Chưa có nguồn dữ liệu mục tiêu trong hệ thống. Người dùng hỏi về mục tiêu thì nói rõ là chưa có số liệu mục tiêu.
