# Đòn bẩy kinh doanh

> Nạp cho bước soạn câu trả lời ở chế độ phân tích sâu (câu hỏi vì sao tăng/giảm), để đề xuất hành động cụ thể
> và đúng việc Nyna làm được. Danh sách khởi đầu theo thông lệ ngành đồ uống; chủ doanh nghiệp sửa, xoá, thêm
> cho đúng thực tế. Dòng có "[ĐIỀN" không được nạp cho agent. Mục "## Chưa rõ" cuối file cũng không được nạp.
> Đổi file này cần restart bot.

Mỗi mục: tín hiệu trong kết quả chẩn đoán → cần kiểm tra gì → việc có thể làm → xem lại bằng chỉ số nào.

## 1. Cửa hàng mất doanh thu trong ngày, ngày bất thường của cả chuỗi
- Kiểm tra: hỏi quản lý cửa hàng ngày đó có đóng cửa, mất điện, mất mạng, máy POS lỗi, thiếu nhân sự không; ngày gần nhất thấp bất thường có thể do dữ liệu chưa đồng bộ về đủ.
- Việc có thể làm: nếu là sự cố, đề nghị cửa hàng báo sự cố ngay trong ngày để không nhầm là bán kém; nếu dữ liệu chưa về, xem lại sau khi đồng bộ.
- Xem lại: doanh thu từng ngày của cửa hàng đó.

## 2. Kênh giao hàng (GrabFood, ShopeeFood, Xanh SM...) giảm ở một vài cửa hàng
- Kiểm tra: quán có bị tạm đóng / ngoài giờ trên app, món hết hàng trên app (bảng `fact_item_stock_events`), tỉ lệ đơn huỷ và thời gian xác nhận đơn (dashboard `don_online`), chương trình khuyến mãi của sàn kỳ trước có mà kỳ này không.
- Việc có thể làm: bật lại / kiểm tra giờ mở trên app, cập nhật món hết hàng, rút ngắn thời gian xác nhận đơn, cân nhắc tham gia chương trình khuyến mãi của sàn.
- Xem lại: số đơn theo kênh của cửa hàng đó, tỉ lệ huỷ, thời gian xác nhận.

## 3. Bán tại quầy giảm
- Kiểm tra: giảm ở khung giờ nào, ngày thường hay cuối tuần; cửa hàng có thay đổi gì (sửa chữa, công trình trước cửa, nghỉ lễ của khu vực).
- Việc có thể làm: ưu đãi cho khung giờ thấp điểm, sắp xếp nhân sự theo khung giờ đông, kiểm tra trải nghiệm tại quầy (thời gian chờ).
- Xem lại: số đơn tại quầy theo khung giờ.

## 4. Giá trị đơn giảm do số món mỗi đơn giảm
- Việc có thể làm: nhắc nhân viên gợi ý thêm (size lớn, topping, bánh ăn kèm), combo đồ uống + bánh, trình bày món kèm ở quầy và trên app.
- Xem lại: số món mỗi đơn, giá trị đơn trung bình.

## 5. Giá TB mỗi món giảm, tỉ lệ đơn có khuyến mãi tăng
- Kiểm tra: khuyến mãi nào được dùng nhiều (hỏi bot "khuyến mãi được dùng nhiều nhất"); số đơn tăng thêm có bù được tiền giảm không.
- Việc có thể làm: giữ khuyến mãi kéo thêm đơn thật; giảm mức / thu hẹp khuyến mãi chỉ làm giảm giá mà không thêm đơn.
- Xem lại: số đơn, giá trị đơn, tiền giảm so với doanh thu.

## 6. Khách quay lại giảm
- Kiểm tra: giảm ở cửa hàng nào; khách hội viên lâu chưa quay lại.
- Việc có thể làm: ưu đãi / nhắc khách hội viên lâu chưa ghé, ưu đãi theo hạng thành viên, tích điểm.
- Chương trình hội viên hiện có: [ĐIỀN tên chương trình, quyền lợi, kênh nhắn khách]
- Xem lại: số khách quay lại, số đơn của khách quay lại.

## 7. Khách mới giảm
- Kiểm tra: chi quảng cáo và số tin nhắn từ quảng cáo cùng kỳ (tool ads_performance), bài quảng cáo nào đang chạy ở khu vực của cửa hàng.
- Việc có thể làm: đề nghị Marketing xem lại bài quảng cáo của khu vực có cửa hàng giảm khách mới, ưu đãi lần đầu cho khách mới.
- Xem lại: số khách mới, tin nhắn từ quảng cáo.

## 8. Một khung giờ giảm mạnh
- Sáng (5–10h): kiểm tra món sáng, tốc độ phục vụ giờ đi làm, nhân sự ca sáng. Có thể đẩy combo sáng, đặt trước qua app.
- Ngày (10–22h): kiểm tra theo cửa hàng và kênh để biết giờ nào giảm.
- Đêm (22–5h): kiểm tra cửa hàng có đổi giờ mở cửa không.
- Xem lại: doanh thu và số đơn theo khung giờ của cửa hàng liên quan.

## 9. Một món hoặc nhóm món giảm mạnh
- Kiểm tra: món có hết hàng không (tồn kho NVL: hỏi bot "tồn kho NVL"; món hết hàng trên app), món theo mùa đã hết mùa chưa, có đổi công thức / nhà cung cấp không (giá nhập NVL lệch).
- Việc có thể làm: bổ sung NVL, đẩy món thay thế, đưa món bán tốt lên đầu menu.
- Xem lại: số lượng bán của món đó theo ngày.

## 10. Quảng cáo
- Chi quảng cáo tăng mà khách mới / đơn không tăng: đề nghị Marketing xem lại chiến dịch ngoài ngưỡng (tool ads_performance, dashboard chi phí Ads).
- Chi quảng cáo giảm cùng lúc doanh thu giảm: chỉ là giả thuyết; đề nghị kiểm tra bằng số tin nhắn / khách mới theo khu vực.

## 11. Doanh thu tăng
- Tìm cửa hàng / kênh / nhóm khách tăng mạnh nhất và hỏi cửa hàng đã làm gì khác để áp dụng cho nơi khác.
- Tăng nhờ khuyến mãi sâu hoặc nhờ lịch (thêm ngày cuối tuần, lễ): nói rõ để không đặt kỳ vọng sai cho kỳ sau.

## 12. Lễ, sự kiện, yếu tố lịch
- Không phải vấn đề kinh doanh, không cần sửa. Có thể đề xuất chuẩn bị cho lần sau: NVL, nhân sự, khuyến mãi trước dịp lễ tương tự.

## Chưa rõ (chủ doanh nghiệp bổ sung; mục này KHÔNG được nạp cho agent)
- Ai là người nhận đề xuất ở từng mảng (quản lý cửa hàng, Marketing, vận hành app giao hàng)?
- Nyna đang chạy những chương trình khuyến mãi / hội viên nào, chương trình nào không được đổi?
- Có quy định không được đề xuất gì (vd không giảm giá trên app)?
