# C3 — Dọn dữ liệu test trước demo (FAQ log + phản hồi)

Lập ngày 06/10/2026 từ `data/processed/conflict/faq_log.json` (326 câu). Mọi câu đều ghi người hỏi "Khách",
không có email → **không phân biệt được bằng người hỏi**; phân nhóm theo nội dung.
Danh sách đầy đủ (có khóa): `data/staging/c3/faq_groups_20261006.json`.

| Nhóm | Số câu | Nội dung | Đề xuất |
|---|---|---|---|
| **A** | 99 | Trùng nguyên văn bộ câu test tự động (`test_questions.csv`, `subset_bang.csv`); hầu hết được hỏi ~7 lần — đúng số lần `run_test_suite.py` (không gửi eval) đã chạy | **Xóa** |
| **B** | 5 | Rác/test rõ ràng: `test`, `hi`, `/`, `?`, một lệnh terminal dán nhầm | **Xóa** |
| **C** | 19–20 | Câu kiểm thử giao diện 06/10 theo danh sách tôi gửi (kể cả bản có dấu `"`, `##`, "(có nhãn đã duyệt)", "…cùng các câu từ chối"); script lập nhóm còn tự thêm câu trùng câu mẫu trong C1/C2 — vd `điểm chuẩn cntt 2025` (x7) có thể là người thật, **xem kỹ trước khi xóa** | **Xóa** (sau khi xem) |
| **D** | 2 | Do script verify cũ ghi: `giảng viên nguyễn quang huy` (x14), `học phí k65 năm 2026` (x4) | **Xóa** |
| **K** | 2 | Gắn câu trả lời ĐÃ DUYỆT (CNTT 2025) | **Giữ** (script luôn bỏ qua) |
| **E** | 199 | Còn lại — có thể là người dùng thật | **Giữ** trừ khi anh/chị chỉ định |

Câu hỏi 06/10 thuộc nhóm E (có thể do anh/chị hoặc người khác hỏi trên production — anh/chị xác nhận):
`học phí k68` (x19), `Hiệu trưởng là ai` (x12), `Điểm chuẩn ngành Công nghệ thông tin năm 2025` (x12),
`Điểm chuẩn ngành Công nghệ thông tin 2026` (x7), `điểm chuẩn cntt 2025` (x7), `thầy phạm thảo là ai` (x6),
`Thầy Nguyễn Hùng Thắng` (x5), `đào tạo tín chỉ là gì` (x5), `Học phí Kinh tế Quốc dân` (x4), `Thầy phạm xuân lâm` (x3),
`Bạn có thể hỗ trợ những gì`, `Context: tôi đang làm project môn Quản trị vận hành…`, `Học phí NEU`, `chức năng là gì`,
`công nghệ thông tin`, `thông tin chi tiết thầy Nguyễn Quang Huy…`, `thông tin thầy nguyễn quang huy`,
`tạo dao diện website bán hàng bằng html và css`, `Điểm chuẩn tstx 2025`, `điểm chuẩn cntt`, `Привет`.

**Phản hồi (tab Phản hồi tư vấn):** hiện có 1 mục — `học phí k68` / lý do `test` (06/10 06:19) → đề xuất xóa trên giao diện
(hoặc báo tôi, tôi xóa có ghi `feedback_log_deleted.jsonl` như lần A5).

## Cách chạy (anh/chị chạy sau khi duyệt)

```bash
cd ~/chatbot_test
.venv/bin/python scripts/c3_delete_faq.py                          # xem trước, không xóa
.venv/bin/python scripts/c3_delete_faq.py --groups A,B,C,D --apply  # xóa nhóm A–D (06/10: 126 câu)
# thêm câu lẻ của nhóm E: --extra-keys "học phí k68|hiệu trưởng là ai"  (khóa = cột key trong file nhóm)
```
- Trước khi xóa: tự sao lưu `faq_log.json.before_c3_<thời gian>`; mỗi câu xóa được ghi vào `faq_log_deleted.jsonl`.
- Câu đã duyệt K2 → API trả 409 → script bỏ qua.
- Không cần restart; tab FAQ bấm **Tải lại** là thấy.
- Nên chạy **sau** khi làm xong C1 và quay video (các câu hỏi trong lúc đó cũng vào FAQ log). Trước khi xóa, lập
  lại nhóm để bắt thêm câu mới (câu trong `...` của C1/C2 tự vào nhóm C):
  `.venv/bin/python scripts/c3_group_faq.py` → xem nhóm E in ra → rồi chạy lệnh xem trước / `--apply` ở trên.
