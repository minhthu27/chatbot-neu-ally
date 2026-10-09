# M2 — Đăng nhập email/mật khẩu + JSON store + bộ ghi nền (08/10/2026)

> **Cập nhật ở M3:** cách lưu hội thoại đã đổi (1 file JSON/người ghi lại toàn bộ trong khóa chung → JSONL nối thêm + ghi ngoài
> khóa) vì làm `/ask` có Bearer chậm +18 ms khi lịch sử dài. Chi tiết: `docs/MEM_ket_qua_M3.md` mục 3.

Trạng thái: **XONG trên 8923 (bản thử) — CHỜ NGƯỜI DÙNG duyệt trước khi sang M3.** Production (8018/8019 = bản G) không đổi.
Thiết kế: `docs/MEM_bao_cao_thiet_ke_20261006.md` mục 6.1, 6.2, 6.4; quyết định Q2, Q3, Q8, Q9, Q10, Q13; điều kiện duyệt 08/10.

## 1. Đã làm
| File | Nội dung |
|---|---|
| `auth_api.py` (mới) | Blueprint gắn vào api8018: `POST /auth/register · /auth/login · /auth/refresh · /auth/logout · /auth/logout-all`, `GET /me`. Cờ tắt → 404. Bật mà thiếu `MEMORY_JWT_SECRET` (≥ 32 ký tự) → 503 (fail-closed). Mọi phản hồi `Cache-Control: no-store`. |
| `memory/auth.py` (mới) | scrypt cùng tham số NEUAI (`scrypt$16384$8$1$<salt>$<hash>`, salt 16 B, khóa 64 B; đổi định dạng NEUAI `salt:hash` là dùng được, có test). JWT HS256 (PyJWT 2.10.1) 15 phút: `sub, role, tv, jti, iat, exp, iss=neually, aud=neually-chat`; chỉ nhận HS256 (chặn `alg:none`, HS512…), bắt buộc đủ claim, `tv` phải khớp `token_version`. Refresh: chuỗi ngẫu nhiên, lưu **sha256**, 14 ngày, **xoay vòng mỗi lần dùng**; dùng lại token đã xoay → **thu hồi cả họ** (`family_id`) + audit. Khóa tạm: 5 lần sai / 15 phút → khóa 15 phút (theo email, kể cả email chưa có tài khoản → không lộ tồn tại); email không tồn tại vẫn băm giả. Rate limit riêng của auth (tách khỏi `/ask`): đăng nhập 10/phút/IP **và** 10/phút/tài khoản; đăng ký 10/giờ/IP; refresh 30/phút/IP. Miền email từ `general_config.json auth.allowed_email_domains`. Interface `AuthProvider` (+ `LocalPasswordProvider`) cho M6. |
| `memory/store.py` (mới) | `JsonMemoryStore` theo schema 6.1 trong `MEMORY_DATA_DIR`: `users.json`, `refresh_tokens.json`, `audit.jsonl`, `conv/<user_id>.json` (sessions + messages của 1 người). Ghi nguyên tử (file tạm + `os.replace`), 1 khóa; id dạng ObjectId 24 hex; phiên của người khác → coi như không có; upsert tin theo `turn_id:u/:a` (idempotent); hạn lưu 180 ngày (`expires_at`), dọn định kỳ (`purge_expired`: tin/phiên/refresh/audit quá hạn). Tự nạp lại `users.json` khi tiến trình khác (script tạo tài khoản) ghi vào. Thư mục quyền 700. |
| `memory/writer.py` (mới) | Bộ ghi nền: `Queue(1000)` + 1 luồng; trùng khóa đang chờ → bỏ; lỗi → thử lại 0,5/2/5 s rồi bỏ + đếm + log; đầy → bỏ + đếm (không chặn); `atexit` chờ ≤ 5 s; chạy `purge_expired` mỗi giờ. |
| `api8018.py` | `/ask`: đọc `Authorization: Bearer` (tùy chọn). Không có → khách như cũ; sai/hết hạn → **401 `token_expired`**. Người đăng nhập: `session_id` phải là phiên **của user đó**, nếu không thì server cấp phiên mới (không bao giờ dùng phiên người khác, audit `idor_session`); khóa trạng thái theo user trong JWT (bỏ qua `user_id` trong body); bộ nhớ ngữ cảnh luôn bật cho người đăng nhập; cache trượt (vd sau restart) → nạp `state` đã lưu; sau khi trả lời → đưa lượt vào bộ ghi nền (lỗi store chỉ log, câu trả lời vẫn trả). Khách khi auth bật: `memory.guest_policy_when_auth=login_required` → câu nối tiếp (`dependent`) trả lời mời đăng nhập + "Bạn muốn hỏi: *câu đầy đủ*?" (`meta.needs_login`, `meta.suggested_question`; phần chữ người dùng được thoát markdown), không vào FAQ log; câu "mềm" coi như độc lập; slot khách giữ RAM 15 phút (`memory.guest_state_ttl_s`), không lưu văn bản. Q10: FAQ log / feedback của người đăng nhập ghi `asker_user_id`, tên "Người dùng đăng nhập", email rỗng. Trace chỉ ghi `auth: "user"` (không id/email). |
| `general_config.json` | `memory.enable_auth=false`, `memory.guest_policy_when_auth`, `memory.guest_state_ttl_s=900`, `memory.guest_login_on_ambiguous=false`; khóa mới `auth` (miền email, độ dài mật khẩu ≥ 10, TTL token, ngưỡng khóa, rate limit, `consent_version="v1-nhap"`, `cookie_allowed_origins=[]`). Code G (production) không đọc các khóa này. |
| `scripts/mem_create_test_user.py` (mới) | Admin tạo tài khoản thử; mật khẩu nhập stdin (getpass), không in. |
| `requirements.txt`, `.env` | `PyJWT==2.10.1` (cài bằng `.venv/bin/python -m pip`). `MEMORY_JWT_SECRET` sinh ngẫu nhiên (`secrets.token_urlsafe(48)`, 64 ký tự) vào `.env` — không in; `.env` vẫn bị git bỏ qua, không bị theo dõi. |
| Test | `tests/test_auth.py`, `tests/test_store.py`, `tests/test_m2_faq.py`; `tests/eval/security_auth.{py,sh}`, `tests/eval/load_auth.py`, `tests/eval/m2_latency.py`; `tests/eval/run_dialogues.py` thêm `--login`, `--guest-lr [--ref]`. |

**Refresh token (điều kiện duyệt 08/10):** mặc định trả trong JSON (trang giữ `sessionStorage`, access chỉ trong biến JS — làm ở M3);
CORS giữ nguyên vì không dùng credentials. Nhánh `MEMORY_REFRESH_COOKIE=1` (mặc định TẮT): cookie `neually_rt` HttpOnly · Secure ·
SameSite=Strict · Path=/auth, JSON không chứa refresh; CORS `/auth/*` chỉ trả `Allow-Credentials` cho origin trong
`auth.cookie_allowed_origins` (bỏ qua `"*"`). Nhánh này có unit test, chưa thử trình duyệt. Chỉ bật khi production cùng origin sau HTTPS (Q9).

### Chỗ làm khác thiết kế (lý do)
1. **Khách + câu `ambiguous` không bị mời đăng nhập** (thiết kế 6.2: dependent/ambiguous → mời). `ambiguous` = không có / sai ngữ cảnh
   (vd phiên mới hỏi "còn năm 2024 thì sao?", hỏi "cô ấy…" sau khi nói về thầy, hay câu tự đủ "…của Bùi Cẩm Vân … người nhà của cô ấy").
   Đăng nhập cũng không giải được những câu này; người đăng nhập hỏi y hệt thì đi tiếp pipeline như câu thường. Lượt chạy đầu (mời cả
   ambiguous) làm câu eval #91 đổi từ `refused:pii` sang mời đăng nhập và 2 hội thoại bị chặn nhầm. Cờ `memory.guest_login_on_ambiguous`
   (mặc định `false`) để đổi lại nếu anh/chị muốn đúng thiết kế.
2. **`/ask` với `session_id` không thuộc user → cấp phiên mới** (thay vì 404) để trang cũ / phiên hết hạn vẫn hỏi được; không lộ, không
   dùng ngữ cảnh của người khác (test IDOR). Các API `/me/conversations/<id>` ở M3 sẽ trả 404 như thiết kế.
3. **Đăng ký email đã có → 409 "Email này đã được đăng ký"** (lộ email đã đăng ký; chặn bằng giới hạn 10/giờ/IP). Hết lộ khi có OTP (M6).
   Đăng nhập thì lỗi chung, không lộ.
4. JSON store: tin nhắn lưu theo file từng người (`conv/<user_id>.json`) thay cho 1 "collection" — tên trường giữ như schema Mongo 6.1.

## 2. Kết quả kiểm thử (8923; 8924 trỏ 8923)
Chạy ở **2 chế độ**: TẮT (code M2, không có `MEMORY_AUTH_ENABLE`, `enable_auth=false` — như production sẽ chạy) và BẬT
(`MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=data/memory_test`). Cả hai có `MEMORY_ENABLE=1` như bản thử M1.

| Tiêu chí | Kết quả |
|---|---|
| Unit | **262/262 PASS** (225 cũ + 37 mới: `test_auth` 21, `test_store` 13 (gồm 3 bộ ghi nền), `test_m2_faq` 3) |
| Cờ TẮT: `/auth/*`, `/me` | 404; Bearer bị bỏ qua; không tạo store |
| must_pass | **19/19** (TẮT) · **19/19** (BẬT, 2 lần) |
| Hồi quy 101 câu so `after_g2c` | TẮT: 0 lỗi · **0 câu đổi đường** · **0 câu đường 0-LLM đổi nội dung** · 41 câu khác chữ, đều ở đường LLM. BẬT (sau sửa ambiguous, `after_m2on2`): 0 lỗi · 0 đổi đường · 0 câu 0-LLM đổi · 42 khác chữ (LLM). |
| Câu khác baseline | 35 câu khác G2c ở **cả 3 lượt** M2 → **cả 35 câu G2c cũng đã khác G2b** (dao động LLM có sẵn, cùng đường). Dò "mới nói không có / hết không có" qua 3 lượt: chỉ #50 "Bùi Cẩm Vân có phải là Trưởng khoa không?" — cả 3 lượt vẫn nói "chưa ghi nhận giữ chức Trưởng khoa" (khác chữ; lỗi LLM đã biết). **0 câu đúng→sai.** |
| Hội thoại khách legacy (TẮT) | **36/36 (75/75 lượt)** |
| Hội thoại người đăng nhập (BẬT, `--login`) | **36/36 (75/75)** ×2 |
| Hội thoại khách `login_required` (BẬT) | **36/36 (75/75)**: câu nối tiếp → mời đăng nhập + gợi ý; câu độc lập không bị mời nhầm (lượt chạy trước khi sửa ambiguous: 32/36) |
| A/B bảng (chế độ A, 42 câu × 2) | **100% (84/84)**, p50 0,02 s, 72/84 câu 0-LLM (G2c: 84/84). `ab_regrade.py` lỗi chia 0 khi chỉ có chế độ A — đã chấm lại trực tiếp bằng `grade()`. |
| Readiness 2 bảng | nganh **100% (60/60)** · giangvien **100% (115/115)** |
| g2_e2e · g1_scoped | **9/9** · **7/8** (dao động có sẵn từ G1: "SĐT Nguyễn Quang Huy") |
| verify_all | **0 FAIL** (22 PASS, 1 WARN như trước) — cả TẮT và BẬT |
| security_test.sh | 6/6 (TẮT và BẬT) |
| **security_auth.sh (mới)** | **34/34 PASS**: miền email (3) · thiếu đồng ý · token sửa payload / sửa chữ ký / `alg:none` / hết hạn / sai aud / sai iss / HS512 / khóa khác / user giả / tv cũ trên cả `/ask` và `/me` → 401 `token_expired` · khách không Bearer vẫn trả lời · IDOR (B gắn `session_id` + `user_id` của A → phiên khác, không dùng ngữ cảnh A; lịch sử A chỉ có tin của A, không lọt file B; audit `idor_session`) · khách câu nối tiếp → `needs_login` + gợi ý · XSS: `<img onerror>` trong câu hỏi bị thoát trong gợi ý · `application/json` + `no-store` · refresh xoay vòng · dùng lại refresh cũ → 401 + họ bị thu hồi + audit · logout thu hồi refresh · logout-all → access cũ chết ngay · khóa sau 5 lần sai (đúng mật khẩu vẫn khóa, `Retry-After`) · lỗi chung · brute force > 10/phút/IP → 429 (`X-Forwarded-For` không lách) · log không chứa mật khẩu / token / email thử. Thiếu secret → 503: unit test (không dựng tiến trình thứ 2 vì máy thiếu RAM). |
| Tải | `load_test` 10 câu song song: ĐẠT · `load_auth`: **10 người đăng nhập song song, 10/10** — câu nối tiếp giải đúng ngành của chính mình, lịch sử đúng người, đủ 4 tin |
| Độ trễ (trong tiến trình) | auth TẮT: +0,0007 ms · auth BẬT khách: +0,002 ms · Bearer (verify JWT + đọc user): **0,08 ms** p50 (0,09 p95) · `ensure_session` 0,009 ms · đưa vào hàng đợi 0,002 ms → **≪ 5 ms** |
| Độ trễ HTTP (23 câu 0-LLM × 3, xen kẽ khách ↔ Bearer) | server p50 khách 9,0 ms / Bearer 4,5 ms; tường 14,4 / 13,2 ms — chênh lệch nằm trong nhiễu (Bearer không chậm hơn) |
| Bảo vệ dữ liệu | email / băm mật khẩu chỉ trong `data/memory_test` (700); refresh lưu băm; log chỉ có email công khai của giảng viên (dữ liệu bảng, có từ trước), không có email tài khoản / mật khẩu / JWT; mọi `/ask` khi test gửi `eval:true` (không ghi FAQ log), không gọi `/feedback` thật |

Tệp kết quả: `tests/eval/after_m2off_20261008.json`, `after_m2on_20261008.json` (trước sửa ambiguous), `after_m2on2_20261008.json`,
`dialogues_m2off_*`, `dialogues_m2on_login_*`, `dialogues_m2on_guestlr_*`, `ab_table_vs_rag_m2_A_20261008.json`.

## 3. Bẫy / lưu ý mới
- Giới hạn đăng ký 10/giờ/IP đếm cả lượt sai, trong RAM → `security_auth.sh` tốn 4 lượt/lần; chạy > 2 lần/giờ thì restart 8923.
  Ca brute force làm 127.0.0.1 bị chặn đăng nhập ~60 s sau khi chạy.
- `scripts/mem_create_test_user.py` chạy khi 8923 đang chạy cũng được (store tự nạp lại `users.json` theo mtime).
- Mật khẩu tài khoản thử tự động (sec.a, sec.b, load.u*) ở `data/memory_test_creds.json` (600, git bỏ qua) — dọn cùng `data/memory_test`.
- Bật auth nên bật kèm memory: khách `login_required` chỉ có hiệu lực khi memory bật (`MEMORY_ENABLE=1` / `enable_memory`); người đăng
  nhập luôn có bộ nhớ ngữ cảnh.
- Production: chưa có `data/memory_prod`; KHÔNG bật auth trước khi có HTTPS + chính sách dữ liệu được duyệt (Q7, Q9).

## 4. Chưa làm (M3)
Giao diện đăng nhập/đăng ký/lịch sử trên `frontend_dev/chat.html` (escape mọi nội dung, refresh 1 lần khi 401), `/me/conversations*`,
`/me/export`, `DELETE /me`, `/admin/memory/stats`, bản nháp chính sách dữ liệu, checklist giao diện mục 4 `MEM_huong_dan_kiem_thu.md`.
