# q1 — Sửa chất lượng + bảo mật trước demo (10/10/2026)

Trạng thái: **XONG trên dev 8923/8924 — release `release_q1/` + `scripts/deploy_q1.sh` CHỜ NGƯỜI DÙNG CHẠY.**
Production 8018/8019 không bị tác động (chỉ gọi `/ask` với `eval:true` và đọc log).

## 0. Kiểm production sau int1 (việc 1, chỉ đọc)
- `GET 8018/me` → **401** (đăng nhập bật). `integration/neuai/smoke_test.mjs` gọi 8018 → **ĐẠT** ("còn 2024 thì sao" → CNTT 2024,
  "Thế năm 2023?" → CNTT 2023, `memory_kind=dependent`, `client=neuai`).
- Từ lúc deploy int1 (09/10 15:41) **chưa có request nào từ NEUAI (172.30.2.3)** → phía thầy chưa tích hợp.
- `api8018.log` có ~16 request từ IP Internet lạ (gửi TLS handshake vào cổng HTTP, `GET /health`) → **cổng 8018 đang mở ra Internet**;
  chưa thấy gì vượt qua được (404/400). Nên chặn bằng tường lửa / chỉ mở qua HTTPS khi có (việc của người dùng / Ban CNTT).

## 1. Nguyên nhân và cách sửa (tổng quát, không vá theo câu)
| # | Lỗi | Nguyên nhân (trace) | Sửa |
|---|---|---|---|
| a | Agent pandas lộ dòng gỡ lỗi: #88 "Số dòng chứa 'Trung': 0 … trong dataframe", #19 "Số dòng sau khi lọc: 5" (baseline int1 còn lộ ở #19) | Observation = bản `print()` của code agent; bộ lọc `_AGENT_DEBUG_RE` chỉ biết `nan`/`dtype`/… | `_AGENT_META_LINE_RE` / `_AGENT_META_OBS_RE` (`api8018.py`): bỏ **cả dòng** siêu dữ liệu — đếm dòng/hàng/bản ghi/rows, `shape`/`len`, "sau/trước khi lọc", "tìm thấy N dòng", và (chỉ trong Observation) dòng nhắc `dataframe`/`df.`/`df[`. Chỉ nhắm từ chỉ cấu trúc bảng nên "Số giảng viên tên Huy: 16" vẫn giữ. Bỏ hết → mẫu "chưa xác định chắc chắn" như cũ. Số chỉ có ở dòng đếm không còn được tính là "có nguồn" khi kiểm Final Answer |
| b | #21 "Ngôn ngữ Anh 2015 … phương thức Đánh giá năng lực không, nếu có điểm chuẩn…" — 2/4 lần "chưa có dữ liệu" | Câu "có … không" ⇒ `has_compute_intent` ⇒ agent LLM tự suy luận trên 1 dòng (dao động) | `table_ops.absent_group_value_answer` (0 LLM): câu có/không nêu một giá trị nhóm (`comparison_defaults.group_nouns` ≥ 2 từ, vd "phương thức") mà các dòng của ĐÚNG thực thể/năm không có → "Dữ liệu của ngành **X** năm Y không có phương thức **Z**. Phương thức có trong dữ liệu: …" + bảng dòng thật. Giá trị có trong dữ liệu / bí danh (`group_aliases`, `categorical_filters`) / câu "phương thức nào" / không rõ → `None` (đường cũ). Cờ `matcher.enable_absent_group_answer` |
| c | "Bùi Cẩm Vân có phải là Trưởng khoa không?" thiếu chữ "Không" (3/3); "phải" bị coi là nội dung ngoài bảng → LLM | `detect_yesno_question` chỉ biết học hàm/học vị | `_sp_role_yesno`: cụm sau "có phải (là)/là … không" là cụm CÓ THẬT trong giá trị các cột `role_columns` (registry) → Đúng/Không theo dòng của người đó (0 LLM); "Phó trưởng khoa" không tính là "Trưởng khoa" (`role_negative_prefixes`, mặc định "phó"); cụm có đuôi đơn vị chỉ nhận khi khớp đơn vị của chính người đó; cột chọn theo dữ liệu (người khớp ở cột nào / cột chứa cụm nhiều nhất). "Quê quán của thầy Nguyễn Trung Tuấn" đạt 6/6 lần đo (không phải sửa) |
| d | Sau câu đã duyệt (K2) "ngành đó năm 2024" trả nhầm **Ngôn ngữ Anh** (tái hiện trên 8923) | Đường K2 trả sớm, không ghi `focus` | `_k2_try`: citation bảng của bản ghi K2 có đúng 1 thực thể → `_mem_note_focus` |
| d' | Hệ quả của (d) ở khách `login_required` (hội thoại #38): lượt bị mời đăng nhập không cập nhật ngữ cảnh → câu nối tiếp sau đó gợi ý theo thực thể CŨ | thiết kế M2 "lượt mời đăng nhập không đổi trạng thái" | lượt mời đăng nhập ghi slot (RAM, Q3) theo **câu gợi ý** → "Còn năm 2024?" gợi ý NNA 2024. Cờ `memory.guest_track_suggested` |
| 3a | Khóa JWT dùng chung bản thử / production | `auth_api` đọc cứng `MEMORY_JWT_SECRET` | `MEMORY_JWT_SECRET_ENV` chọn tên biến (chỉ nhận `MEMORY_JWT_SECRET*`, sai → tắt đăng nhập, fail-closed); 8923 dùng `MEMORY_JWT_SECRET_TEST` (sinh ngẫu nhiên 64 ký tự vào `.env`, không in); cảnh báo log nếu kho ≠ `memory_prod` mà vẫn dùng khóa production. **Production giữ nguyên** |
| 3b | Chưa có đổi mật khẩu | — | `POST /auth/change-password` {old_password, new_password} + Bearer: mật khẩu cũ sai → 400 `bad_old_password` và **tính vào khóa tạm** như đăng nhập sai; mới yếu / trùng cũ → 400; giới hạn 10 lần/giờ/tài khoản + theo IP; thành công → băm scrypt mới, `token_version+1`, thu hồi MỌI refresh, audit `change_password`, trả cặp token mới cho thiết bị đang dùng. Giao diện: menu tài khoản → **Đổi mật khẩu** (hộp 3 ô, icon nét `key`, `autocomplete` đúng chuẩn) |

File đổi (sao lưu `*.before_q1`): `api8018.py`, `table_ops.py`, `auth_api.py`, `memory/auth.py`, `frontend_dev/chat.html`,
`tests/test_agent_answer.py`, `tests/test_table_ops.py`, `tests/test_g1_generic.py`, `tests/test_auth.py`,
`tests/eval/security_auth.py`, `.env` (+`MEMORY_JWT_SECRET_TEST`, sao lưu `.env.before_q1`, 600). Mới: `scripts/deploy_q1.sh`,
`scripts/rollback_q1.sh`, `release_q1/`. Tài liệu: `docs/C2_kich_ban_demo.md`, `docs/C1_checklist_UI.md`, `docs/C3_don_faq.md`.

## 2. Kết quả (dev 8923 cấu hình như production: đăng nhập + nhớ ngữ cảnh bật, khóa JWT RIÊNG)
| Kiểm | Trước (int1 / đo đầu phiên) | Sau (q1) |
|---|---|---|
| Unit | 308 | **323/323** (+15) |
| must_pass | 19/19 | **19/19** |
| 101 câu (so `after_int1on_20261009.json`, lần 2 có trace) | — | 0 lỗi · **2 câu đổi đường: #21, #70 sang trả thẳng 0-LLM (chủ đích)** · **0 câu 0-LLM đổi nội dung** · 0 câu mới nói "không có dữ liệu" · lộ gỡ lỗi: 1 (#19) → **0** |
| #21 ×3 / #70 | 2/4 đúng (agent) | **3/3 + 101×2 đúng**, 0 LLM, ~0 ms |
| g1_scoped ×3 | 21/24 (Bùi Cẩm Vân 0/3) | **24/24** |
| Hội thoại 45 — đăng nhập | 45/45 | **45/45 · 105/105** |
| Hội thoại 45 — NEUAI (`--neuai`) | 45/45 | **45/45 · 105/105** |
| Hội thoại 45 — khách `login_required` | 45/45 (ref 08/10) | ref 08/10: 44/45 — #38 lượt 2 nay được hiểu là câu nối tiếp (nhất quán với lượt không-K2) nên khách được mời đăng nhập; **ref = lượt đăng nhập mới: 45/45 · 105/105** |
| Hội thoại "khách legacy" (auth tắt) | 45/45 | **không chạy được**: `general_config.json` dùng chung đang bật đăng nhập, không có biến môi trường để tắt riêng cho 8923 |
| A/B bảng (chế độ A, 2 lần) | 84/84 | **84/84** (72/84 câu 0-LLM) |
| readiness nganh / giangvien | 100% | **60/60 · 115/115** |
| g2_e2e · verify_all · security_test | 9/9 · 0 FAIL · 6/6 | **9/9 · 22 PASS / 1 WARN (bỏ ghi /feedback, chủ ý) / 0 FAIL · 6/6** |
| security_auth | 46/46 | **52/52** (+ đối chứng khóa test, token ký bằng khóa PRODUCTION bị 8923 từ chối, 4 ca đổi mật khẩu) |
| load_test · smoke_test NEUAI (8923) | ĐẠT · ĐẠT | **ĐẠT · ĐẠT** |
| load_auth · m2_latency | 10/10 · khách 9,5 / Bearer 10,3 ms | **10/10** · mục 2b |

Ví dụ sau sửa: "Ngành Ngôn ngữ Anh năm 2015 có xét tuyển bằng phương thức Đánh giá năng lực không…" → *Dữ liệu của ngành **Ngôn ngữ
Anh** năm 2015 không có phương thức **Đánh giá năng lực**. Phương thức có trong dữ liệu: Chuẩn.* + "Điểm chuẩn: 31.08".
"Bùi Cẩm Vân có phải là Trưởng khoa không?" → *Không, dữ liệu không ghi Bùi Cẩm Vân giữ chức vụ Trưởng khoa (ngạch/hạng giảng viên:
Giảng viên (Hạng III); đơn vị công tác: Khoa Quản trị kinh doanh).* NEUAI: "Điểm chuẩn Ngành CNTT 2025" (K2) → "ngành đó năm 2024
thì sao" → hiểu là "ngành Công nghệ thông tin năm 2024 thì sao" (trước: trả Ngôn ngữ Anh).

Ghi nhận (không phải hồi quy): #39 (template 0-LLM, 4 bản ghi) **thứ tự** bản ghi đổi giữa các lần chạy — đã như vậy từ mem4;
#88 lần 1 Final Answer của LLM "Không tìm thấy dữ liệu về ngành "Ngôn ngữ Trung Quốc"…" (không còn dòng gỡ lỗi, vẫn là LLM dao động).

## 2b. Độ trễ
`m2_latency` phần 2 (23 câu 0-LLM × 3, xen kẽ khách ↔ Bearer, thời gian tường p50 / p95): **khách 9,3 / 33,5 ms · Bearer 11,3 / 28,9 ms**
(int1: 9,5 / 10,3 p50 — trong nhiễu đo). Phần 1 (trong tiến trình): verify JWT + đọc user 0,08 ms. #21 / #70 từ ~6–59 s (agent)
xuống ~0 ms; #19 59 s → 13 s. Lưu ý chạy: security_auth (ca brute force) và load_auth làm 127.0.0.1 hết lượt đăng nhập ~60 s — chạy
load_auth / m2_latency cách nhau ≥ 65 s.

## 3. Deploy (người dùng chạy) — chỉ restart 8018
`DRY_RUN=1 bash scripts/deploy_q1.sh` → `bash scripts/deploy_q1.sh`. Rollback: `bash scripts/rollback_q1.sh` (về int1, chép lại
`frontend/chat.html` đã sao lưu). Script: kiểm MANIFEST, khóa trong `.env` (không in), unit, job admin; chép `chat.html` sang
`frontend/` (8019 đọc file tĩnh, không restart); khởi động 8018 bằng `env -u MEMORY_JWT_SECRET_ENV -u MEMORY_DATA_DIR …` để biến
của bản thử không lọt vào production; hỏi thử 5 câu + NEUAI 3 lượt; verify_all.
- Production vẫn ký JWT bằng `MEMORY_JWT_SECRET` → người đang đăng nhập **không** bị đăng xuất.
- Không đổi `general_config.json` (các cờ mới có mặc định bật trong code).
- Giao diện "Đổi mật khẩu" chưa được bấm thử bằng trình duyệt thật (máy không có trình duyệt headless) — đã kiểm cú pháp JS, đủ id,
  và API qua security_auth/unit. Thử theo `docs/C1_checklist_UI.md` mục G #41–42 trên 8924 trước khi deploy.

## 4. Lệnh khởi động bản thử (MỚI — có khóa JWT riêng)
```bash
MEMORY_ENABLE=1 MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=$PWD/data/memory_test MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST API_PORT=8923 \
  REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
```
Token đăng nhập cũ của 8923 (ký bằng khóa production) hết hiệu lực sau đổi khóa → trang 8924 tự refresh (refresh token không phải
JWT, vẫn dùng được) hoặc đăng nhập lại.
