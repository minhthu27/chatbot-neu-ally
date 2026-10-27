# Prompt tiếp theo — sau đợt p1p4 (27/10/2026)

Dán nguyên phần dưới vào phiên mới.

---

Tiếp tục dự án NEU-Ally S1 trong `~/chatbot_test`. Trả lời tiếng Việt. Đọc trước: memory `p1p4-staging`, `scope-and-test-ports`, `staging-absolute-paths`, `review-before-fix`; `docs/BAO_CAO_p1p4_20261027.md`; file này.

## Trạng thái
- Đợt p1p4 xong ở `staging/p1p4` (8923 chạy từ đây, SERVE_CHAT_HTML=1; 8924 = admin_api phiên docfix, KHÔNG restart). Release đã đóng gói: `deploy/releases/release_p1p4` + `scripts/deploy_p1p4.sh` / `scripts/rollback_p1p4.sh` (chỉ restart 8018; general_config gộp/đảo theo 10 khóa memory.*; đã thử trọn vòng deploy → rollback trong sandbox 8931).
- Người dùng ĐÃ DUYỆT: (a) deploy p1p4; (b) hành vi khách chưa đăng nhập: "còn X thì sao" sau lượt RAG -> lời mời đăng nhập + câu gợi ý đầy đủ; (c) **thêm ~250 lời gọi LLM cho hồi quy đầy đủ sau các sửa sau-gt7** (chưa chạy).
- **Bước 1 — kiểm trạng thái (chỉ đọc):** `sha256sum -c deploy/releases/release_p1p4/MANIFEST.sha256` trong release; so `api8018.py` gốc với `deploy/releases/release_p1p4/api8018.py`; xem `deploy/state/p1p4_last`. Hồi quy luôn chạy ở 8923 (staging/p1p4), không chạy trên 8018.
- **Bước 2 — hồi quy sau-gt7 (≤ 250 lời gọi, đếm `chat/completions` trong log 8923, hỏi nếu sắp vượt):** `tools_p1p4/regress_p4.sh` trong staging/p1p4 (must_pass 19, 101 câu, hội thoại 45 ×3 chế độ, câu khó 27). So với kết quả trước sửa sau-gt7 (`tests/eval/ket_qua/p4_*.json`). Câu nào đổi xấu -> đọc tay, báo người dùng; nếu đã deploy mà có lỗi -> đề xuất rollback hoặc tắt cờ (danh sách cờ trong đầu `scripts/deploy_p1p4.sh`).

## Người dùng phản hồi về "dữ liệu mâu thuẫn" (27/10) — sửa báo cáo/tiêu chí theo đây
- QĐ 389: người dùng đã đặt TẤT CẢ đoạn QĐ 389 về trạng thái *thay thế*. -> Kiểm 0 LLM vì sao gt7/hồi quy vẫn thấy 389 lẫn 712 (đoạn còn `active` trong index? FAISS/BM25 chưa rebuild? nhánh nào không lọc `thay_the`?). Đó là lỗi code/index, không phải dữ liệu.
- Trường Công nghệ "6 khoa": người dùng đã cập nhật dữ liệu. Trường KT&QLC: đã sửa "GT Ngành và CTĐT - ĐHCQ 2026" cho khớp 8 khoa. -> Chấm lại các item liên quan với dữ liệu mới.
- GS/PGS Khoa Thống kê / Khoa Toán KT giữa văn bản và bảng: dữ liệu do thầy cung cấp, KHÔNG sửa được -> chấp nhận chênh lệch; câu trả lời nên nêu theo nguồn.
- EP15/EP20 cùng mã 7460108: KHÔNG phải lỗi dữ liệu (nhiều nguồn ghi giống nhau).
- Tổng chỉ tiêu 9000 = ĐHCQ 8780 + Liên thông 220: dữ liệu ĐÚNG.
- **Giám đốc TT Ứng dụng CNTT: dữ liệu ĐÚNG** (bảng + tài liệu đều là Lê Việt Thủy, 0906008489). Báo cáo p1p4 ghi nhầm là mâu thuẫn. Lỗi thật là code: AD-006 trả Bùi Thị Sen (chức vụ "Giám đốc Trung tâm thư viện" khớp chuỗi "giám đốc trung tâm") -> lỗi khớp chức vụ/đơn vị trong table_query (đơn vị nêu trong câu phải lọc cột đơn vị, không khớp chuỗi con trong chức vụ).

## Việc đợt sau (sau hồi quy; khảo sát 0 LLM -> đề xuất + ước lượng LLM -> DỪNG chờ duyệt ngân sách)
1. AD-006 (khớp chức vụ ↔ đơn vị, ở trên) + QĐ 389 còn lộ (ở trên).
2. table_query: "ở chỗ nào / như thế nào" không phải liệt kê (AD-003/004).
3. "Ngành X bao nhiêu tín chỉ" -> mục tài liệu; Pandas agent in DataFrame thô -> lùi RAG (F3-004/005).
4. Câu mô tả có năm/mã trong ngoặc vẫn giữ bảng (F1-005/012).
5. Trần đoạn chèn theo mục cho "học những môn gì" (chương trình 8 học kỳ; F1-003 chỉ ra 2 học kỳ).
6. "Còn khoa X?" sau câu về người kế thừa ý hỏi; "năm đó" giữ ngành cũ (E2-002); kế thừa văn bản lọc chặt (F3-009).
7. Truy xuất A-002, G3-005; G3-006 (2 địa chỉ Viện ĐTQT — xác minh với người dùng); chấm "28" vs "28.0".
Held-out mới (gt8) do agent độc lập thứ 7 viết, khóa sha + tiêu chí trước, chạy một lần. gt7 đã nhiễm, chỉ dùng như hồi quy.

## Ràng buộc (giữ nguyên)
KHÔNG sửa 8018/8019/production/file gốc; chỉ làm ở 8923/8924 (không restart 8924); staging mới cho đợt mới, tạo từ gốc SAU khi p1p4 đã deploy; người dùng tự chạy deploy/commit; khóa chỉ ở .env (không in, không commit); unit chạy với `API8018_BASE_URL=http://127.0.0.1:9`; luôn cd đường dẫn tuyệt đối; lấy pid bằng `ss -ltnp | grep :8923` + `readlink /proc/<pid>/cwd`; không đụng cổng 8925–8927; backup `*.before_<đợt>`; không bỏ câu chào/kết, không dùng stream; đảm bảo không overfit, không làm hỏng câu đang tốt, dữ liệu bảng/phi cấu trúc mới đưa vào sau vẫn hoạt động; latency chấp nhận được.
