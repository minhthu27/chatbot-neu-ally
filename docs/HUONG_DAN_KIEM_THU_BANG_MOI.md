# Hướng dẫn tự kiểm thử nạp bảng (bản thử 8928, không ảnh hưởng production)

Dùng bản thử cô lập `staging/xdbang`: chatbot thử **8927**, admin thử **8928**. Dữ liệu bảng, hàng đợi và nhật ký đều là bản sao riêng, nên bấm Áp dụng ở đây không đổi production. Không dùng 8924 để Áp dụng vì nó ghi thẳng vào bảng production.

## 0. Chuẩn bị
- Đang chạy sẵn 8927/8928 (nếu đã tắt: `bash /home/thaop06/chatbot_test/staging/xdbang/chay.sh`).
- Dừng khi xong: `bash /home/thaop06/chatbot_test/staging/xdbang/dung.sh` (chỉ dừng đúng 2 tiến trình này).
- Mở trình duyệt: `http://<máy>:8928/` (trang admin của bản thử). Bấm nút cấu hình, nhập **Admin URL** = `http://<máy>:8928` và **API Key** = giá trị `API_AUTH_TOKEN` trong `/home/thaop06/chatbot_test/.env`. Đừng dán khóa vào chat.
- Vào **Tài liệu → Dữ liệu bảng**.

## A. Thử bảng đã có (thay đổi) – file `test_giangvien_change.csv`
1. Chọn file `thu_nghiem/du_lieu_thay_doi/test_giangvien_change.csv`.
2. Gõ **Tên bảng** = `giangvien`. Hệ thống hiện 10 dòng mẫu và nhận ra bảng đã có (khóa `email`).
3. Kiểm tra khung Khóa chính = `email` và bảng kiểu dữ liệu, rồi bấm **Phân tích xung đột**.
4. Mong đợi: **0 mới / 1003 trùng / 3 thay đổi** và khoảng 10 cảnh báo chéo (mất vài phút vì gọi LLM). Có cảnh báo khóa `email` không đủ phân biệt.
5. Ở mỗi dòng thay đổi chọn *giữ mới*, *giữ cũ* hoặc *giữ cả hai*; cảnh báo chéo để mặc định *giữ đoạn*.
6. Bấm **Áp dụng** ngay lúc này: phải bị chặn, báo cần Kiểm tra sẵn sàng.
7. Bấm **Kiểm tra sẵn sàng**: mong đợi ĐẠT (100%).
8. Bấm **Áp dụng quyết định & ghi vào production** (ở bản thử chỉ ghi vào bản sao). Mong đợi: log "Đã ghi 1055 dòng" và "đã báo api8018.py nạp lại" (cổng 8927).
9. Kiểm tra: dòng chọn *giữ cả hai* có 2 bản, bản cũ `valid_to` = ngày hôm nay, bản mới `valid_from` = ngày hôm nay.
10. Khôi phục: nút **Backup / Khôi phục** của bảng, chọn bản `.bak_…` mới nhất.

## B. Thử bảng mới hoàn toàn
Cách 1 (cùng file): 
1. Chọn lại file giangvien_change, **Tên bảng** = `giangvien_thu`.
2. Hệ thống cảnh báo cột trùng 100% với `giangvien`. Nếu bấm Phân tích ngay, nó tự gộp vào `giangvien`. Hãy bấm **"Không, đây là dữ liệu tách biệt — tạo bảng mới riêng"**.
3. Kéo `email` vào Khóa chính (bắt buộc, thiếu là báo lỗi).
4. Mong đợi: 1006 dòng mới, chưa có cảnh báo chéo.
5. Khai báo metadata: mô tả, loại bảng (Người), cột tên (`name`), nhãn tiếng Việt cho mọi cột hiển thị, tích xác nhận PII (`home_adress` là PII). Có thể bấm gợi ý tự động.
6. Nếu bảng liên quan văn bản: chọn có RAG, bấm **Kiểm tra chéo với RAG ngay** (lưu ý mục lỗi 2 trong báo cáo).
7. **Kiểm tra sẵn sàng** → ĐẠT → **Áp dụng**. Mong đợi: bảng `giangvien_thu` xuất hiện trong danh sách.

Cách 2 (file nhỏ): tạo `phongban_thu.csv` (xem `staging/xdbang/kiem_thu/phongban_thu.csv`), tên bảng `phongban_thu`, khóa `ma`, đặt cột `dien_thoai` là *string*.

## C. Hỏi thử chatbot bản thử (8927)
Dùng giao diện chat trỏ 8927, hoặc `/ask` với `"eval": true`. Ví dụ: "Phòng Thử nghiệm Hai do ai làm trưởng phòng?".

## D. Những điều cần chú ý khi xem kết quả
- **Số 0 đầu**: sau khi Áp dụng bảng mới, kiểm tra số điện thoại còn số 0 đầu không (hiện đang mất, xem báo cáo lỗi 1).
- Cảnh báo chéo trống chưa chắc là không có xung đột: xem log có dòng "Lỗi gọi LLM" không.
- Kết quả kiểm tra sẵn sàng nằm trong bộ nhớ, restart admin là phải kiểm tra lại.

## E. Dọn dẹp
Dừng `dung.sh`; xóa thư mục `staging/xdbang` khi không cần. Production không bị đổi nên không cần khôi phục gì.
