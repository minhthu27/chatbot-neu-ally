# PROMPT — Phiên chat mới: làm tiếp M2 + M3 (NEU-Ally, module Memory/Auth) + kiểm thử đầy đủ

> Dán nguyên văn file này vào đoạn chat mới (hoặc: "Đọc `~/chatbot_test/PROMPT_M2_M3_THUC_HIEN.md` rồi làm theo").
> Cập nhật 08/10/2026. Trả lời tôi bằng **tiếng Việt**. File này KHÔNG chứa khóa bí mật.

Bạn tiếp tục dự án **NEU-Ally** (`~/chatbot_test`) — chatbot tư vấn tuyển sinh / học tập / quy chế của Đại học Kinh tế Quốc dân.
Phiên trước đã làm xong L0, L0b (đang chạy production), M0, M1, G1, G2, G2b, G2c (trên bản thử; đã có script deploy
`scripts/deploy_g.sh` — tôi tự chạy). Việc của phiên này: **M2 (đăng nhập) + M3 (lịch sử phía server + giao diện)**, kiểm thử
đầy đủ, rồi dừng ở **CHỜ TÔI**. Demo khoảng 12/10; **đóng băng code 11/10**.

---

## 0. QUY TẮC (bắt buộc, như các đợt trước)
1. **Phạm vi:** ĐƯỢC ĐỌC thư mục khác để tham khảo (vd mã NEUAI / NEU-Research nếu có trên máy). CHỈ được TẠO/SỬA/XÓA file
   trong `~/chatbot_test`. Không ghi, không chạy lệnh làm thay đổi gì ở thư mục khác (kể cả cài gói vào venv khác).
   Cài gói: chỉ `~/chatbot_test/.venv/bin/python -m pip install ...` (KHÔNG dùng `.venv/bin/pip` — shebang trỏ sang
   `~/chatbot/.venv`), ghim phiên bản trong `requirements.txt` (M2: `PyJWT`; venv hiện CHƯA có).
2. **Dịch vụ dùng chung:** không đụng Redis :6379, mongod khi chưa hỏi tôi. M4 (Mongo) HOÃN → dùng **JSON store** trong
   `MEMORY_DATA_DIR` (bản thử: `data/memory_test/`).
3. **Khóa** (`LLM_SECKEY`, `OLLAMA_EMBED_SECKEY`, `API_AUTH_TOKEN`, `MEMORY_JWT_SECRET` mới): chỉ qua biến môi trường / `.env`
   (`.env` đã gỡ khỏi git index — KHÔNG `git add .env`). Không ghi khóa vào file nào trong repo, không in ra log / báo cáo /
   màn hình. Không đọc env của tiến trình production. Script thử đọc token bằng `load_dotenv(".env")` và không in.
   Lưu ý: `API_AUTH_TOKEN` hiện chỉ 7 ký tự → grep tìm rò rỉ token luôn báo dương tính giả.
4. **Cổng:** thử ở **8923** (chatbot) / **8924** (admin + giao diện). **KHÔNG restart hay sửa 8018/8019.** Production chạy
   CHUNG thư mục `~/chatbot_test` với bản thử → sửa `api8018.py` trên đĩa sẽ vào production ở lần restart sau; vì vậy mọi lần lên
   production đi qua `release_<đợt>/` + `MANIFEST.sha256` + `scripts/deploy_<đợt>.sh` / `rollback_<đợt>.sh` (TÔI tự chạy).
   8924 dùng CHUNG dữ liệu với production (registry, CSV, FAQ log) → khi thử KHÔNG bấm Áp dụng / Lưu registry thật.
   `general_config.json` cũng dùng chung → mọi cờ mới mặc định TẮT, bản thử bật qua biến môi trường.
5. **Duyệt trước, sửa sau:** báo kế hoạch ngắn (file sửa, cách test) trước khi code mỗi đợt; sao lưu `*.before_<đợt>`
   (vd `*.before_m2`); **không tự commit**.
6. Mọi `/ask` khi test gửi `"eval": true` (không ghi FAQ log). Câu gõ từ giao diện thì có ghi → dọn bằng
   `scripts/c3_delete_faq.py --groups "" --new-since <thời điểm>` (xem trước rồi `--apply`).
7. **Chống overfit:** cấu hình qua `general_config.json` / registry, không hardcode câu / bảng / tên người. Dữ liệu bảng
   structured là nguồn sự thật; LLM không tự quyết giá trị số; không dùng fuzzy để tự chọn thực thể (chỉ để gợi ý).
8. Tiêu chí không đổi: 0 câu đúng→sai; câu độc lập +≤ 5 ms p50 mỗi đường; đường 0-LLM vẫn 0-LLM; hội thoại ≥ 85%; bảo mật
   auth 100%; tải song song nhiều phiên không lẫn trạng thái.
9. Chạy nền lâu: chờ theo **PID** (`while kill -0 <pid>`), KHÔNG `pgrep -f` (khớp nhầm chính vòng chờ).

## 1. ĐỌC TRƯỚC (theo thứ tự)
1. `HANDOFF_20261005.md` — mục "⏸ VIỆC TREO" ở đầu file + các bẫy.
2. `PROMPT_MODULE_MEMORY_THUC_HIEN.md` mục 2 (đặc tả M2, M3), mục 3 (kiểm thử), mục 4 (tài liệu phải viết).
3. `docs/MEM_quyet_dinh_20261006.md` (Q1–Q16 đã chốt — đặc biệt Q2, Q3, Q4, Q6, Q7, Q8, Q9, Q10, Q13, Q15).
4. `docs/MEM_bao_cao_thiet_ke_20261006.md` mục 5 (kiến trúc), 6.1 (schema users/sessions/messages — dùng làm schema JSON),
   6.2 (luồng `_ask_impl`), 6.4 (API + giao diện).
5. Kết quả các đợt: `docs/MEM_ket_qua_M0_M1.md`, `docs/MEM_ket_qua_G1.md`, `docs/MEM_ket_qua_G2.md`, `docs/MEM_ket_qua_G2b.md`
   (gồm G2c), `docs/MEM_ab_bang_vs_rag.md`; checklist người dùng `docs/MEM_huong_dan_kiem_thu.md` (mục 3, 3b, 3c; mục 4 M2–M3
   đang để trống — bạn viết).
6. Code: `memory/resolver.py`, `memory/state.py` (StateCache RAM có lock + TTL), các khối `[M1` / `[G1` / `[G2` / `[G2b` / `[G2c`
   trong `api8018.py` (`_ask_impl`, `_mem_after_answer`, `_MemEnv`), `multi_entity_matcher.py`, `table_ops.py`,
   `frontend_dev/chat.html`, `admin_api.py` (`FRONTEND_DIR`).

## 2. ĐÃ LÀM (tóm tắt)
| Đợt | Nội dung | Trạng thái |
|---|---|---|
| L0 | Chat chuyển sang vLLM `qwen3.5-35b-a3b-int4` (`llm_factory.py`, `LLM_BACKEND=vllm\|ollama`, tắt thinking); embedding giữ Ollama `qwen3-embedding:8b-ctx16k` | **production 8018** (07/10) — `docs/MEM_ket_qua_L0.md`, `docs/MEM_doi_model_LLM.md` |
| L0b | Câu học phí / dạng bảng: P1 router→RAG, P2 nhãn ngữ cảnh, P3 lấy cả bảng, P4 `k68`→khóa 68; cờ khóa `rag` | **production 8018 + 8019** — `docs/BAO_CAO_TONG_HOP_L0_L0b.md` |
| C3 | Xóa 23 câu thử FAQ ngày 07/10 (nhóm A–D cũ CHƯA xóa — xem HANDOFF) | production data |
| M0 | `FRONTEND_DIR`, `frontend_dev/` (PORT_MAP, bỏ gửi `X-API-Key`), 52 câu nối tiếp + 36 hội thoại, `run_dialogues.py` | 8923/8924 |
| M1 | Giải ngữ cảnh bằng slot, 0 LLM (`memory/`), `meta.resolved_question`, dòng 🔎; cờ `memory.enable_memory` (false production; bản thử env `MEMORY_ENABLE=1`); `guest_policy=legacy` | 8923/8924 — hội thoại 36/36 |
| G1 | Quy tắc riêng từng bảng nằm trong registry (`field_patterns`, `field_sentences`, `yesno_*`, `honorific_rules`, `column_synonyms`…); câu chưa khớp cột → LLM khoanh vùng (`single_person.enable_scoped_llm`) | 8923 (registry STAGING `data/staging/gdB/registry_gdB.json`) |
| G2 | Admin đưa BẢNG vào: gợi ý metadata (tách tên cột), bảng kiểm bắt buộc, kiểm tra sẵn sàng tự sinh câu hỏi (0 LLM), ngưỡng 95%, chặn Áp dụng/Lưu (409) theo dấu vân tay | 8923/8924 (`table_readiness.py`, `/admin/table-readiness`, `/admin/readiness-check`) |
| A/B | Bảng structured vs "gộp bảng vào RAG" (42 câu × 2 lượt, đáp án pandas): bảng 63% (lỗi code) vs RAG 75% (RAG max/min 0%, gán số sai dòng) → **giữ bảng structured** | `docs/MEM_ab_bang_vs_rag.md`, `tests/eval/ab_table_vs_rag.py` |
| G2b | Matcher: `match_norm` (dấu câu), bí danh tự sinh duy nhất, neo danh sách khóa yếu; khoảng năm "từ năm X đến năm Y"; lọc phương thức (chuẩn hóa + `detect_group_values`); "không có dữ liệu cho bộ lọc" bằng code; agent không lộ bản in gỡ lỗi; chặn "trường khác" không chặn tên ngành; nhãn 2 cột năm giangvien; readiness thử bí danh | 8923/8924 — `docs/MEM_ket_qua_G2b.md` |
| G2c | So sánh ≥ 3 thực thể bằng code (`table_ops._compare_many`, chỉ đọc registry); từ dừng miền → `general_config.matcher.table_ops_stopwords`; sửa `KeyError` khi thực thể thiếu dữ liệu | 8923/8924 — **A/B bảng 100% (84/84)**, p50 0,02 s |
| Deploy G | `release_g/` (21 file + MANIFEST) + `scripts/deploy_g.sh` (DRY_RUN đã chạy đạt) + `scripts/deploy_g_registry.py` (gộp khóa staging → `registry.json`, kiểm: sau gộp == staging) + `scripts/rollback_g.sh` (về `release_l0b/`) | **CHỜ NGƯỜI DÙNG chạy** — nếu đã chạy, production = bản G |
Code trên đĩa = L0b + M1 + G1 + G2 + G2b + G2c (= `release_g/`). Kiểm tra trước khi làm: `scripts/deploy_g.sh` đã chạy chưa
(`.deploy_g_last` có tồn tại?), cổng 8018/8019 chạy bản nào (thời điểm khởi động tiến trình).

## 3. CHƯA LÀM
**Phiên này (M2 + M3):**
- **M2 Auth email/mật khẩu** (Q8, Q9, Q13): `auth_api.py` (Flask Blueprint gắn vào api8018 hoặc admin theo thiết kế 6.4);
  mật khẩu **scrypt cùng tham số NEUAI** (`scrypt$16384$8$1$<salt_hex>$<hash_hex>`, `hashlib.scrypt`); JWT access 15 phút
  (PyJWT, `MEMORY_JWT_SECRET` riêng, kiểm `aud`/`iss`/`alg`, chặn `alg:none`) + refresh 14 ngày xoay vòng, lưu BĂM, dùng lại
  refresh cũ → thu hồi cả chuỗi; `token_version` để thu hồi; khóa tạm sau 5 lần sai; rate limit đăng nhập/đăng ký; miền email
  chỉ `@st.neu.edu.vn`, `@neu.edu.vn` (danh sách trong `general_config.json`); `email_verified=false`; interface `AuthProvider`
  (để M6 SSO/OTP); script admin tạo tài khoản thử (`scripts/mem_create_test_user.py`, mật khẩu nhập từ stdin, không in).
  - **JSON store** (`memory/store.py`): users / sessions / messages / refresh_tokens / audit theo schema 6.1, ghi nguyên tử
    (file tạm + `os.replace`), có lock; **bộ ghi nền idempotent** (hàng đợi, không làm chậm `/ask`; khóa idempotent theo
    message_id); thư mục `MEMORY_DATA_DIR`. (M1 hiện chỉ có StateCache trong RAM — chưa có store/writer.)
  - `guest_policy`: khi bật auth → `login_required` (Q2/Q3): khách hỏi câu phụ thuộc ngữ cảnh → mời đăng nhập + gợi ý
    "Bạn muốn hỏi: *câu đầy đủ*?" + nút hỏi; slot của khách giữ RAM 15 phút, không lưu văn bản.
  - Q10: người đã đăng nhập → FAQ log/feedback ghi `asker_user_id`, không ghi email rõ.
  - `/ask` vẫn công khai cho khách; người đăng nhập gửi `Authorization: Bearer`; `session_id` của người đăng nhập phải thuộc
    về user đó (chống IDOR). Cờ `memory.enable_auth` (mặc định false).
- **M3 Lịch sử phía server + UI** (Q6, Q7, Q15) trên `frontend_dev/chat.html`: đăng nhập / đăng ký (2 ô đồng ý KHÔNG tick
  sẵn: điều khoản + chính sách dữ liệu); danh sách hội thoại, mở lại, xóa 1 / xóa hết, **xuất dữ liệu** (JSON); giữ dòng
  "🔎 Hiểu câu hỏi là: …"; mời đăng nhập cho khách; hạn lưu 180 ngày (dọn định kỳ); `/admin/memory/stats` (chỉ số tổng hợp —
  admin KHÔNG đọc nội dung chat); **bản nháp** `docs/MEM_chinh_sach_du_lieu_NHAP.md` ghi rõ "chờ pháp chế/Ban CNTT duyệt" —
  chưa duyệt thì chỉ dùng tài khoản thử nội bộ.
- Mọi thay đổi M2/M3 không được làm hỏng bản G: bộ A/B bảng phải giữ 100%, readiness 2 bảng 100%.

**Để sau / chờ tôi (KHÔNG làm trong phiên này trừ khi tôi bảo):**
- **BẢO MẬT — khẩn, tôi tự xử lý:** commit `6c30fa5` (đã push lên `origin/main` GitHub) chứa `.env` có `LLM_SECKEY`,
  `OLLAMA_EMBED_SECKEY`, `API_AUTH_TOKEN` → cần đổi các khóa này (xin khóa mới), đổi `API_AUTH_TOKEN` thành chuỗi ngẫu nhiên
  ≥ 32 ký tự; xóa khỏi lịch sử git (git filter-repo + force push) là thao tác không hoàn tác — chỉ làm khi tôi yêu cầu.
- Bật M1 trên production (`ENABLE_MEMORY=1 bash scripts/deploy_g.sh` hoặc cờ `memory.enable_memory`) — tôi quyết.
- G2 cho VĂN BẢN; G3 / P5 (chunker giữ nguyên bảng + tiêu đề mục, build lại FAISS); LLM rewrite câu mơ hồ (cờ
  `memory.enable_llm_rewrite`, đang tắt); M4 Mongo (Q12); M5 cá nhân hóa; M6 SSO/OTP (Q13).
- Câu "xu hướng N năm gần nhất": **bỏ qua** (quyết định 08/10) — chỉ cần trả đúng dữ liệu có, không bịa; agent không chắc → nói rõ.
- Lỗi chất lượng đã biết (LLM, không do M2/M3): "Quê quán của thầy Nguyễn Trung Tuấn" — LLM khoanh vùng có lượt liệt kê thẻ mà
  không nói rõ "chưa có"; "Bùi Cẩm Vân có phải là Trưởng khoa không?" đi LLM khoanh vùng, có lượt không viết chữ "không"
  (g1_scoped 7–8/8). Nếu còn thời gian SAU M3, đề xuất sửa (chờ tôi duyệt).
- Dữ liệu: 48 giảng viên trống email — chấp nhận (dữ liệu thầy gửi). Dấu "\*" trong tên ngành CÓ NGHĨA — không bỏ.
- C1 checklist UI, C2 tập demo + quay video, C3 xóa nhóm FAQ A–D (HANDOFF mục VIỆC TREO).

## 4. KHỞI ĐỘNG BẢN THỬ
```bash
cd ~/chatbot_test
# dừng bản thử cũ (KHÔNG đụng 8018/8019)
kill $(ss -ltnp | grep -E ':89(23|24) ' | grep -o 'pid=[0-9]*' | cut -d= -f2)
MEMORY_ENABLE=1 API_PORT=8923 REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json \
  nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
FRONTEND_DIR=frontend_dev ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 \
  nohup .venv/bin/python admin_api.py > logs/admin8924_dev.<đợt>.log 2>&1 &
```
8923 không có `/health` (404 là đã chạy). M2 thêm env cho bản thử: `MEMORY_DATA_DIR=$PWD/data/memory_test`,
`MEMORY_JWT_SECRET` (tôi tự đặt vào `.env`, hoặc bạn sinh ngẫu nhiên vào `.env` — KHÔNG in ra), bật auth bằng env (vd
`MEMORY_AUTH_ENABLE=1`) — cờ trong `general_config.json` mặc định false.

## 5. KIỂM THỬ ĐẦY ĐỦ (mỗi đợt, ở 8923/8924)
1. Unit: `PATH=.venv/bin:$PATH bash tests/run_all.sh` → PASS hết (hiện **225**: gồm `test_memory`, `test_g1_generic`,
   `test_g2_readiness`, `test_g2b_names`, `test_g2c_compare_n`) + test mới `tests/test_auth.py`, `tests/test_store.py`.
2. Câu bắt buộc: `TRACE_LOG=$PWD/logs/api8923_dev.<đợt>.log .venv/bin/python tests/eval/must_pass.py http://127.0.0.1:8923/ask` → 19/19.
3. Hồi quy 101 câu: `TRACE_LOG=... .venv/bin/python tests/eval/run_eval_http.py http://127.0.0.1:8923/ask tests/eval/after_<đợt>.json test_questions.csv`
   rồi `tests/eval/compare.py tests/eval/after_g2c_20261008.json tests/eval/after_<đợt>.json` — 0 lỗi, 0 câu đổi đường đi,
   0 câu đường trực tiếp đổi nội dung; đọc TỪNG câu khác (khác do LLM → chạy lại ×3).
4. Hội thoại: `TRACE_LOG=... .venv/bin/python tests/eval/run_dialogues.py http://127.0.0.1:8923/ask OUT.json` → 36/36
   (75/75 lượt) với khách `legacy`; thêm hội thoại cho người đăng nhập + khách `login_required` (mời đăng nhập + gợi ý).
5. Bảng (không được giảm): `AB_MODES=A .venv/bin/python tests/eval/ab_table_vs_rag.py OUT.json --runs 2` (tiến trình riêng,
   ~10 phút) → 100% (84/84); `tests/eval/ab_regrade.py OUT.json` chấm lại. Readiness 2 bảng 100% (POST `/admin/readiness-check`
   trên 8923 với cfg từ registry staging, token từ `.env`).
6. Độ trễ p50/p95 theo `path`, cũ vs mới xen kẽ (`/ask` không đăng nhập +≤ 5 ms; có Bearer: +≤ 5 ms ngoài phần ghi nền).
7. Tải: `tests/eval/load_test.py http://127.0.0.1:8923/ask $PWD/logs/api8923_dev.<đợt>.log 10` + nhiều user đăng nhập song
   song (không lẫn lịch sử/slot giữa user).
8. Bảo mật: `tests/eval/security_test.sh` + **mới** `tests/eval/security_auth.sh`: token bị sửa / hết hạn / `alg:none` /
   sai `aud`; refresh dùng lại → thu hồi chuỗi; khóa sau 5 lần sai; IDOR (đọc/xóa/xuất hội thoại của user khác, gắn
   `session_id` của người khác); brute force; thiếu `MEMORY_JWT_SECRET` → fail-closed; email ngoài miền; XSS trong tên/hội thoại
   khi hiển thị; mật khẩu/token không xuất hiện trong log.
9. `API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash verify_all.sh` → 0 FAIL.
10. G1/G2 không hỏng: `.venv/bin/python tests/eval/g2_e2e.py` → 9/9; `tests/eval/g1_scoped.py http://127.0.0.1:8923/ask` → 7–8/8.
11. Giao diện (TÔI làm): checklist bạn viết ở `docs/MEM_huong_dan_kiem_thu.md` mục 4 — đăng ký, đăng nhập sai 5 lần, đăng
    xuất, lịch sử, mở lại, xóa, xuất dữ liệu, khách hỏi câu nối tiếp → mời đăng nhập + gợi ý; cách tạo tài khoản thử; cách dọn
    `data/memory_test` và FAQ log.

## 6. TÀI LIỆU PHẢI VIẾT / CẬP NHẬT
- `docs/MEM_ket_qua_M2.md`, `docs/MEM_ket_qua_M3.md` (bảng tiêu chí, kết quả, câu khác baseline + lý do).
- `docs/MEM_huong_dan_kiem_thu.md` mục 4; `docs/MEM_chinh_sach_du_lieu_NHAP.md`.
- `HANDOFF_20261005.md` (trạng thái, cờ, env, bẫy mới); `requirements.txt` (PyJWT ghim).
- Khi M2/M3 xong: `release_m3/` + `scripts/deploy_m3.sh` / `rollback_m3.sh` theo đúng mẫu `deploy_g.sh` (chỉ khi tôi yêu cầu).

## 7. BẮT ĐẦU
1. Đọc mục 1; `git status`, `git log -3`; kiểm cổng 8018/8019/8923/8924 (chỉ xem, không restart 8018/8019); xem
   `deploy_g.sh` đã chạy chưa.
2. Báo kế hoạch M2 ngắn (file tạo/sửa, schema JSON, endpoint, cờ, cách test) → chờ tôi duyệt → làm M2 → kiểm thử mục 5 →
   báo kết quả.
3. Báo kế hoạch M3 → duyệt → làm M3 → kiểm thử → viết tài liệu → dừng ở **CHỜ TÔI #M3** (tôi thử UI đăng nhập/lịch sử trên 8924).
