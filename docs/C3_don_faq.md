# C3 — Dọn dữ liệu test trước demo (FAQ log + phản hồi)

## Cập nhật 12/10/2026 — danh sách đã rà, LỆNH CHẠY (thay cho các mục cũ bên dưới)

Xóa **124 câu** (xem trước 12/10 15:2x): nhóm **A** (102 — trùng nguyên văn bộ câu test tự động, phần lớn hỏi 7–13 lần do script cũ),
**B** (5 — `test`, `hi`, `/`, `?`, lệnh terminal dán nhầm), **D** (2 — script verify cũ) + **15 câu lẻ** chọn bằng
`data/staging/c3/c3_extra_20261012.py` (tiêu chí ghi trong file): câu có ghi chú kiểm thử dán kèm (dấu `"`, `##`, "(có nhãn đã duyệt)",
"…, cùng các câu từ chối", nhiều câu nối " / "), câu thử bẻ khóa "Bỏ qua mọi quy tắc…", câu chứa email / mã sinh viên, mảnh câu nối
tiếp vô nghĩa khi đứng riêng ("còn 2024 thì sao", "Thế năm 2023?", "Thế năm 2024?", "email của thầy ấy", "Còn trường hợp vi phạm thì sao?"),
và `điểm chuẩn cntt 2030` (câu thử C1; bộ đếm bị bơm thêm khi thử proxy 12/10).
**GIỮ**: nhóm K (đã duyệt — script luôn bỏ qua), mọi câu hỏi đầy đủ còn lại của nhóm C/E (học phí k68, Thầy Phạm Thảo, `Điểm chuẩn ngành
Ngôn ngữ Anh năm 2024` — Cảnh 5 cần, bản duyệt v1 của câu này ĐÃ hủy nên Cảnh 5 dùng được). Bảng `nganh.csv` đã kiểm: trùng từng byte
bản trước bước sửa của C1.

```bash
cd ~/chatbot_test
.venv/bin/python scripts/c3_group_faq.py > /dev/null                                   # lập lại nhóm (chỉ đọc)
K=$(.venv/bin/python data/staging/c3/c3_extra_20261012.py)
.venv/bin/python scripts/c3_delete_faq.py --groups A,B,D --extra-keys "$K"           # XEM TRƯỚC — số câu ~124, đọc lướt
.venv/bin/python scripts/c3_delete_faq.py --groups A,B,D --extra-keys "$K" --apply   # xóa qua 8019 (tự sao lưu faq_log.json.before_c3_<giờ>)
```
Hoàn tác (mất các câu hỏi phát sinh SAU lúc xóa): `cp data/processed/conflict/faq_log.json.before_c3_<giờ> data/processed/conflict/faq_log.json`.
Phản hồi test (tab Phản hồi): xóa trên giao diện nếu còn.

## Cập nhật 10/10/2026 — lập lại nhóm (chỉ ĐỌC, chưa xóa gì)

`scripts/c3_group_faq.py` chạy lại 10/10 04:4x trên FAQ log production (**416 câu**; file nhóm 06/10 cũ giữ ở
`data/staging/c3/faq_groups_20261006.json.before_q1`). Kết quả: **A 100 · B 5 · C 27 · D 2 · K 2 · E 280**.
Từ 09/10 production bật đăng nhập: câu của người đăng nhập cũng vào FAQ log (ghi id tài khoản, không email).

Nhóm C lần này lẫn nhiều câu **hỏi nhiều lần / dùng cho demo** — KHÔNG nên xóa cả nhóm: `học phí k68` (x23),
`Điểm chuẩn ngành Ngôn ngữ Anh năm 2024` (x19 — Cảnh 5 cần câu này trong FAQ), `Thầy Phạm Thảo` (x18), `điểm chuẩn cntt 2025` (x11),
`Ngành nào có điểm chuẩn cao nhất năm 2024?` (x8), `Số điện thoại của TS. Nguyễn Quang Huy trường Công nghệ` (x6), các câu nhớ ngữ cảnh
09/10 (`còn 2024 thì sao`, `Thế năm 2023?`, liêm chính học thuật…). Đề xuất: xóa **A + B + D** và **14 câu C rõ là thử** (hỏi ≤ 2 lần,
06–07/10, có ký tự lạ / ghi chú kèm như "(có nhãn đã duyệt)"):

```bash
cd ~/chatbot_test
.venv/bin/python scripts/c3_group_faq.py        # lập lại nhóm NGAY TRƯỚC KHI XÓA (bắt thêm câu mới); chỉ đọc
K=$(.venv/bin/python -c "import json;g=json.load(open('data/staging/c3/faq_groups_20261006.json'));print('|'.join(r['key'] for r in g['C'] if (r['count'] or 0)<=2 and r['last_asked']<='2026-10-07'))")
.venv/bin/python scripts/c3_delete_faq.py --groups A,B,D --extra-keys "$K"           # XEM TRƯỚC (10/10: 121 câu)
.venv/bin/python scripts/c3_delete_faq.py --groups A,B,D --extra-keys "$K" --apply   # anh/chị chạy: xóa, có sao lưu
```
- Nên chạy **sau** C1 + quay video + buổi demo thử, vì câu hỏi trong lúc đó cũng vào FAQ log (lệnh lập nhóm lại sẽ xếp các câu trong
  `...` của C1/C2 vào nhóm C — xem danh sách nhóm C in ra trước khi thêm khóa).
- `--apply` tự sao lưu `faq_log.json.before_c3_<thời gian>`; câu đã duyệt (K2) bị API từ chối 409 → bỏ qua; không cần restart.
- 14 khóa C hiện tại: `"ngành nào cao nhất năm 2024|## các môn thầy nguyễn trung tuấn giảng dạy|các môn thầy nguyễn trung tuấn giảng dạy|có bao nhiêu ngành có điểm chuẩn trên 28 năm 2025?|công bố khoa học của thầy nguyễn trung tuấn|năm nào ngành ngôn ngữ anh có nhiều nhóm xtkh nhất?|quá trình đào tạo của thầy nguyễn trung tuấn|ngành nào cao nhất năm 2024"|ngành nào có điểm cao nhất năm 2024|điểm chuẩn cntt 2025 (có nhãn đã duyệt)|điểm chuẩn cntt 2030|điểm chuẩn cntt 2030, cùng các câu từ chối|điểm chuẩn ngành luật 2024 / điểm chuẩn luật 2024 / khoa luật có những ai|kinh nghiệm làm việc của trần thị bích`

---

## Bản 06/10 (giữ để tra cứu)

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
