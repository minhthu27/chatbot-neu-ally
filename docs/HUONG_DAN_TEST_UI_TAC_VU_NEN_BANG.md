# Hướng dẫn test giao diện: kiểm tra xung đột bảng chạy nền (bản thử 8928)

Bản thử cô lập: admin **http://10.2.13.53:8928/**, chatbot thử 8927 (dữ liệu bảng, hàng đợi, nhật ký đều là bản sao; Áp dụng ở đây KHÔNG đổi production, không đụng 8018/8019/8923/8924).

## Điều đã đổi (chỉ trên bản thử, chưa lên 8019)
1. Bấm **Phân tích xung đột** hoặc **Kiểm tra chéo với RAG** chỉ *gửi tác vụ* lên máy chủ; giao diện **không chờ và không tự mở kết quả**.
2. Có khung **"Tác vụ kiểm tra bảng"** ở đầu tab *Dữ liệu bảng*. Mỗi tác vụ hiện trạng thái: `⏳ Đang kiểm tra… (mm giây)` → `✓ Đã xong — N mới · N trùng · N thay đổi · N cảnh báo chéo — CHỜ BẠN XEM XÉT` → (sau khi mở) `(đã xem)`; lỗi hiện `✗ Lỗi…`.
3. Trạng thái được lưu ở máy chủ nên **F5, tab khác, trình duyệt khác** đều thấy đúng. Khi xong chỉ đổi trạng thái, hiện dấu `⏳`/`●` ở menu *Quản trị tài liệu RAG*, nút *Dữ liệu bảng* và tiêu đề tab trình duyệt. **Không tự chuyển trang, không bật hộp thoại.**
4. Admin tự quay lại, bấm **Mở kết quả để xem xét** khi rảnh. **Xem log** xem nhật ký; **Ẩn** bỏ tác vụ khỏi danh sách.
5. Nếu máy chủ admin khởi động lại giữa chừng: tác vụ báo `⚠ Bị gián đoạn — chạy lại`; tác vụ đã xong vẫn mở được kết quả sau khi restart.
6. Kèm 3 bản vá trước: giữ số 0 đầu, cảnh báo khi LLM lỗi, nhãn cột cho kiểm tra chéo bảng mới.

## Chuẩn bị
1. Mở `http://10.2.13.53:8928/` (nên dùng cửa sổ ẩn danh hoặc xóa localStorage cũ để khỏi nhầm với 8019).
2. Nút cấu hình (góc trên): **Admin URL** = `http://10.2.13.53:8928`, **API Key** = giá trị `API_AUTH_TOKEN` trong `/home/thaop06/chatbot_test/.env`; **Lưu**. Không dán khóa vào chat.
3. Vào **Quản trị tài liệu RAG → Dữ liệu bảng**. Danh sách tác vụ đang trống (khung chưa hiện).

File thử (đều ở `thu_nghiem/du_lieu_thay_doi/`):
| File | Dòng | Dùng để | Thời gian phân tích |
|---|---|---|---|
| `test_gv_ui_xung_dot_nho.csv` | 14 (12 người trong văn bản đã đổi chức vụ + 2 người mới) | test chính | khoảng **50 giây** |
| `test_gv_ui_xung_dot.csv` | 64 (59 + 5 mới) | test tác vụ lâu | khoảng **2,5 phút** |

## Test 1 – Tác vụ chạy nền, F5 không mất (bảng đã có `giangvien`)
1. Chọn file `test_gv_ui_xung_dot_nho.csv`; **Tên bảng** = `giangvien`.
2. Kiểm tra Khóa chính = `email` (kéo cột nếu chưa có). Bấm **Phân tích xung đột**.
3. Mong đợi: ngay lập tức thấy dòng "✓ Đã gửi phân tích — đang chạy ở máy chủ…" và khung "Tác vụ kiểm tra bảng" có `giangvien · Phân tích & kiểm tra xung đột — ⏳ Đang kiểm tra… (N giây)`. Số giây tăng dần; không có form kết quả hiện ra.
4. **Bấm F5** ngay trong lúc đang chạy. Mong đợi: sau khi trang tải lại và vào lại tab Dữ liệu bảng, tác vụ vẫn ở đó, vẫn `⏳`, số giây vẫn đếm tiếp (không về 0).
5. Mở thêm **một tab khác** cùng địa chỉ, cấu hình lại URL/khóa nếu cần: tab mới cũng thấy tác vụ đang chạy.

## Test 2 – Làm việc khác, xong không bị điều hướng
1. Gửi lại phân tích (file nhỏ, bấm Ẩn tác vụ cũ trước nếu muốn gọn).
2. Chuyển ngay sang **tab khác trong trang** (ví dụ *Phản hồi*, *FAQ*, hoặc sub-tab *Tài liệu (RAG)*) và thao tác tùy ý (gõ vào ô, bấm xem…).
3. Đợi khoảng 1 phút. Mong đợi: **trang bạn đang làm không bị đổi**, không có hộp thoại/alert, form của bạn không bị reset. Chỉ thấy dấu **●** xanh cạnh *Quản trị tài liệu RAG* / nút *Dữ liệu bảng* và tiêu đề tab trình duyệt bắt đầu bằng `●`. (Khi đang chạy là `⏳` màu vàng.)
4. Quay lại *Dữ liệu bảng*: tác vụ `✓ Đã xong — 2 mới · 0 trùng · 12 thay đổi · ~39 cảnh báo chéo — CHỜ BẠN XEM XÉT`.
5. Chưa bấm gì thì kết quả chưa hiện; dấu ● vẫn còn.

## Test 3 – Mở kết quả và xem xét xung đột
1. Bấm **Mở kết quả để xem xét**. Trang cuộn tới phần kết quả; dấu ● và `(đã xem)` cập nhật.
2. Kiểm tra: 12 dòng thay đổi (cột `position` đổi thành "Trưởng phòng Thử nghiệm (dữ liệu kiểm thử)"), 2 dòng mới, và các cảnh báo chéo (ví dụ **Bùi Đức Thọ**, **Bùi Huy Nhượng** — văn bản ghi chức vụ khác với giá trị bảng sắp lưu).
3. Chọn thử *giữ mới / giữ cũ / giữ cả hai* cho vài dòng; cảnh báo chéo để mặc định *giữ đoạn*.
4. Bấm **Kiểm tra sẵn sàng**, rồi **Áp dụng** (chỉ ghi vào bản sao). Khung tác vụ có thêm `apply-table … ✓ Đã áp dụng`.
5. (Tùy chọn) Mở lại tác vụ phân tích đã xem bằng F5 rồi **Mở kết quả**: vẫn xem được (kết quả lưu ở máy chủ). Nếu đang có kết quả khác trên form, hệ thống hỏi xác nhận trước khi thay thế.

## Test 4 – Tác vụ lâu (file 64 dòng)
Lặp Test 1–2 với `test_gv_ui_xung_dot.csv` (~2,5 phút, khoảng 120 cảnh báo chéo): F5 nhiều lần, đổi tab, đóng hẳn tab trình duyệt rồi mở lại sau 1–2 phút: trạng thái vẫn đúng, mở được kết quả.

## Test 5 – Bảng mới + kiểm tra chéo nền
1. Chọn `test_gv_ui_xung_dot_nho.csv`, **Tên bảng** = `gv_thu_nho`. Hệ thống cảnh báo trùng cột với `giangvien` → bấm **"Không, đây là dữ liệu tách biệt — tạo bảng mới riêng"**. Khóa chính = `email`.
2. Phân tích (rất nhanh vì bảng mới chưa kiểm tra chéo): tác vụ `✓ Đã xong — 14 mới…`. Mở kết quả.
3. Khai metadata: bấm gợi ý nhãn; chọn **cột tên** = `name`; tích **Có văn bản liên quan**; mô tả bất kỳ; xác nhận PII.
4. Bấm **Kiểm tra chéo với RAG ngay**. Mong đợi: dòng "✓ Đã gửi kiểm tra chéo — đang chạy ở máy chủ…", tác vụ `Kiểm tra chéo với văn bản — ⏳`. F5 / đổi tab như Test 1–2.
5. Xong: `✓ Đã xong — ~30 cảnh báo chéo — CHỜ BẠN XEM XÉT` → **Mở kết quả**. Lưu ý: mở lại kết quả sẽ dựng lại form nên cần **khai lại metadata** trước khi Kiểm tra sẵn sàng/Áp dụng.
6. Nếu thấy banner đỏ "Cảnh báo hệ thống…" nghĩa là LLM lỗi hoặc chưa khai nhãn cột (đã sửa để không báo "sạch" sai).

## Test 6 – Máy chủ khởi động lại giữa chừng (tùy chọn)
1. Gửi phân tích file 64 dòng; sau ~10 giây chạy: `bash /home/thaop06/chatbot_test/staging/xdbang/dung.sh && bash /home/thaop06/chatbot_test/staging/xdbang/chay.sh`.
2. F5: tác vụ đó báo `⚠ Bị gián đoạn`; các tác vụ đã xong trước đó vẫn mở được.

## Khi test xong
- Dừng bản thử: `bash /home/thaop06/chatbot_test/staging/xdbang/dung.sh` (chỉ dừng đúng 2 tiến trình của bản thử).
- Muốn đưa lên 8019: hãy báo tôi; có sẵn `staging/xdbang/deploy_vabang_tbljobs.patch` (4 file: `admin_api.py`, `structured_data_pipeline.py`, `structured_conflict_detection.py`, `frontend/admin.html`, đã kiểm `git apply --check` đạt, chưa áp). Cần restart 8019 do bạn tự chạy.

## Báo lỗi
Kèm: bước đang làm, ảnh khung "Tác vụ kiểm tra bảng", và đoạn cuối `staging/xdbang/logs/admin8928.out`.
