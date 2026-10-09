# PROMPT — Phiên chat mới: tiếp tục NEU-Ally (cập nhật 09/10/2026 tối)

> Dán vào chat mới: "Đọc `~/chatbot_test/PROMPT_TIEP_THEO_20261009.md` rồi làm theo". Trả lời tôi bằng **tiếng Việt**.
> File này KHÔNG chứa khóa bí mật, mật khẩu hay chuỗi kết nối. Demo khoảng 12/10; **đóng băng code 11/10**.

Bạn tiếp tục dự án **NEU-Ally** (`~/chatbot_test`) — chatbot tư vấn tuyển sinh / học tập / quy chế của Đại học Kinh tế Quốc dân.

## 0. QUY TẮC (bắt buộc)
1. **Phạm vi:** chỉ tạo / sửa / xóa trong `~/chatbot_test` (đọc nơi khác để tham khảo được). Cài gói chỉ bằng
   `~/chatbot_test/.venv/bin/python -m pip install ...` và ghim trong `requirements.txt`. Không đụng Redis :6379, mongod của máy
   khi chưa hỏi. MongoDB của NGƯỜI DÙNG (không phải của thầy) đã có trong `.env` khóa `MONGODB_URI` — dùng cho M4 (mục 3).
2. **Khóa** (`LLM_SECKEY`, `OLLAMA_EMBED_SECKEY`, `API_AUTH_TOKEN`, `MEMORY_JWT_SECRET`, `MONGODB_URI`): chỉ trong `.env` (git bỏ qua),
   KHÔNG in ra log / báo cáo / màn hình (kể cả chuỗi kết nối Mongo, user/mật khẩu trong URI). Không đọc env của tiến trình production.
3. **Cổng:** thử ở **8923** (chatbot) / **8924** (admin + giao diện `frontend_dev/`). **KHÔNG restart hay sửa 8018/8019** — lên production
   qua `release_<đợt>/` + `MANIFEST.sha256` + `scripts/deploy_<đợt>.sh` / `rollback_<đợt>.sh` (có `DRY_RUN=1`), NGƯỜI DÙNG tự chạy.
   Production và bản thử dùng CHUNG thư mục, `general_config.json`, registry, FAQ log → cờ mới mặc định TẮT.
4. **Duyệt trước, sửa sau:** đọc code + tái hiện bằng trace → báo nguyên nhân gốc + phương án → chờ duyệt → sao lưu
   `*.before_<đợt>` → làm. Ghi baseline TRƯỚC khi sửa, so trước/sau, 0 câu đúng→sai. Hồi quy quan trọng hỏng → DỪNG, báo cáo.
   **Không tự commit**, không mở rộng phạm vi.
5. Mọi `/ask` khi test gửi `"eval": true`. Câu gõ từ giao diện vào FAQ log thật → dọn bằng `scripts/c3_delete_faq.py`.
6. **Chống overfit:** cấu hình qua `general_config.json` / registry; dữ liệu bảng là nguồn sự thật; LLM không tự quyết số liệu;
   không vá theo từng câu cụ thể.
7. Tiêu chí: 0 đúng→sai; câu độc lập +≤ 5 ms p50; đường 0-LLM vẫn 0-LLM; hội thoại 45/45; bảo mật 100%; không lẫn trạng thái.
8. Người dùng **không thích emoji** trong giao diện → icon nét `.ico .ico-<tên>` (`frontend_dev/css/common.css`).
9. Bẫy so chữ: bỏ dấu thì "có" = "cô", "vậy" = "vay", "thế" = "thẻ" → so từ ngắn trên chữ CÓ DẤU.
10. Chạy nền lâu: chờ theo PID; không `pgrep -f`.

## 1. ĐỌC TRƯỚC
1. `HANDOFF_20261005.md` — mục "⏸ VIỆC TREO" đầu file + bẫy.
2. Kết quả các đợt: `docs/MEM_ket_qua_M2.md`, `docs/MEM_ket_qua_M3.md`, **`docs/MEM_ket_qua_mem4.md`** (mới nhất).
3. `docs/PHUONG_PHAP_NHO_NGU_CANH_VA_CA_NHAN_HOA.md` (trình bày phương pháp cho thầy), thiết kế `docs/MEM_bao_cao_thiet_ke_20261006.md`
   (mục 6.1 schema Mongo, 6.4 API), quyết định `docs/MEM_quyet_dinh_20261006.md` (Q1–Q16; Q12 Mongo).
4. Checklist người dùng: `docs/MEM_huong_dan_kiem_thu.md` mục 4 (M2/M3 — đã ĐẠT tới bước 41).

## 1b. CẬP NHẬT MỚI NHẤT (09/10 tối — ĐỌC TRƯỚC, ghi đè thông tin cũ bên dưới nếu mâu thuẫn)
- Production = **mem4, đăng nhập + nhớ ngữ cảnh BẬT** (người dùng chạy `ENABLE_AUTH=1 bash scripts/deploy_mem4.sh` 08:27, có chủ ý).
  Admin production: `11236212@st.neu.edu.vn` (vai trò admin, `data/memory_prod`).
- **int1** (NEUAI của thầy gọi 8018 nhớ được ngữ cảnh): client tin cậy header `X-Client-Key` (`integration_clients.py`,
  `general_config.json integration.clients`, khóa `NEUAI_CLIENT_KEY` trong `.env`), rate limit theo người dùng NEUAI,
  `meta.answer_status`, dựng lại ngữ cảnh từ `history`. XONG trên dev, `scripts/deploy_int1.sh` (DRY_RUN đạt) chờ người dùng chạy.
  Báo cáo `docs/MEM_ket_qua_int1.md`; gói giao thầy `docs/TICH_HOP_NEUAI.md` + `integration/neuai/`.
- Commit `e1483fa` (OCR qwen35_vllm: `pipeline_pdf.py`, `admin_api.py`) do người dùng / phiên khác làm — có trong release_int1, chưa
  restart 8019.
- BẪY: `general_config.json` (dùng chung) đang bật auth → 8923 PHẢI chạy kèm `MEMORY_DATA_DIR=$PWD/data/memory_test`.
- Unit hiện 308. Hội thoại có thêm chế độ `--neuai` (45/45).

## 2. ĐÃ HOÀN THÀNH
| Đợt | Nội dung | Trạng thái |
|---|---|---|
| L0, L0b, M1, G1, G2, G2b, G2c | vLLM qwen3.5; câu học phí / bảng; nhớ ngữ cảnh slot 0-LLM; trả lời 1 người theo registry; kiểm tra sẵn sàng bảng; matcher; so sánh N ngành (A/B 84/84) | production |
| M2 | Đăng nhập email/mật khẩu (scrypt tham số NEUAI, JWT 15 phút + refresh 14 ngày xoay vòng lưu băm, khóa 5 lần sai, rate limit), JSON store (`memory/store.py`, hội thoại JSONL nối thêm, ghi ngoài khóa), bộ ghi nền, khách khi bật auth → mời đăng nhập + gợi ý câu đầy đủ, Q10 | production (cờ TẮT) |
| M3 | Lịch sử phía server, xuất / xóa dữ liệu, giao diện đăng nhập mẫu NEU AI, vai trò student / elevated_student / teacher / admin, trang admin tab "Người dùng & thống kê" (API `/admin/users*` cần X-API-Key + Bearer admin), icon nét, `frontend_dev/vendor/`, bản nháp chính sách dữ liệu | **production = M3** (người dùng deploy 09/10 06:36, auth TẮT) |
| **mem4** | Sửa 3 lỗi nhớ ngữ cảnh người dùng gặp: "Thế/Vậy + slot"; lượt không kết quả không phá ngữ cảnh; tỉnh lược không giải được → thử quy tắc sau, chặn "các thầy", hỏi lại khi không rõ người; slot văn bản cho câu nối tiếp sau RAG, lọc CHẶT (không tự bỏ lọc). Hội thoại 45/45 (3 chế độ), hồi quy 0 đúng→sai | xong trên dev; **`scripts/deploy_mem4.sh` (DRY_RUN đạt) — CHỜ NGƯỜI DÙNG CHẠY** |
| Tài liệu | Phương pháp nhớ ngữ cảnh / cá nhân hóa + so sánh NEU-Research (`docs/PHUONG_PHAP_…`) | xong |

Kiểm thử cuối (09/10): unit **298/298**; must_pass 19/19; 101 câu 0 đổi đường, 0 đúng→sai (bật và tắt auth); hội thoại **45/45**
(đăng nhập, khách login_required, khách legacy); A/B bảng 84/84; readiness 100%; g2_e2e 9/9; g1_scoped 8/8; security_auth 46/46;
security_test 6/6; verify_all 0 FAIL; load_auth 10/10; lớp nhớ p50 0,27 ms.

## 3. VIỆC CHƯA HOÀN THÀNH
**Kiểm trước tiên:** đã chạy `deploy_mem4.sh` chưa (`.deploy_mem4_last`); cờ production
(`general_config.json` `memory.enable_memory` / `enable_auth`); `curl -s -o /dev/null -w '%{http_code}' 127.0.0.1:8018/me`
(404 = auth tắt, 401 = bật); git đã commit chưa (`git status`).

Trước demo (12/10, đóng băng 11/10):
1. Kiểm production sau deploy mem4 (nếu người dùng bật `ENABLE_MEMORY=1`: hội thoại "CNTT 2025 → Thế năm 2023? → Còn năm 2024?").
2. **C1 / C2 / C3** (HANDOFF "VIỆC TREO"): checklist UI, tập kịch bản demo + quay video (cập nhật `docs/C2_kich_ban_demo.md` nếu demo
   có đăng nhập / lịch sử / admin phân quyền / nhớ ngữ cảnh), dọn FAQ (nhóm A–D + câu gõ thử từ 8924).
3. Lỗi chất lượng LLM đã biết (đề xuất, chờ duyệt): agent pandas thỉnh thoảng lộ dòng gỡ lỗi (#88) hoặc trả "chưa có dữ liệu" dao
   động (#21); "Quê quán của thầy Nguyễn Trung Tuấn"; "Bùi Cẩm Vân có phải là Trưởng khoa không?".
4. Ghi nhận mem4 chưa sửa: lượt trả lời bằng câu đã duyệt (K2) không ghi `focus` → "ngành đó…" ngay sau lượt K2 có thể không giải.

**M4 — MongoDB (người dùng đã cấp `MONGODB_URI` của CHÍNH HỌ để thử; sau này tích hợp Mongo của thầy / NEUAI):**
- Báo kế hoạch trước khi làm. Gợi ý: cài + ghim `pymongo`; `MongoMemoryStore` cùng interface `JsonMemoryStore` (users,
  chat_sessions, messages, refresh_tokens, audit_log theo schema 6.1 — tên trường đã giữ để chuyển 1-1); chọn kho bằng env
  (vd `MEMORY_STORE=json|mongo`, DB `neually_test` cho bản thử / `neually_prod` sau này — Q12); index (email unique, `{user_id, updated_at}`,
  TTL `expires_at`); ghi vẫn qua bộ ghi nền, idempotent theo `_id`; script chuyển dữ liệu JSON → Mongo; đo độ trễ (+≤ 5 ms câu
  độc lập); toàn bộ test M2/M3/mem4 phải chạy lại với Mongo. KHÔNG in URI; kiểm kết nối bằng `ping` và chỉ báo "kết nối được / không".
- Không tạo user / quyền trên Mongo khi chưa hỏi; chỉ dùng DB mà URI cho phép.

Bảo mật / vận hành (người dùng quyết):
5. Commit `6c30fa5` (đã push) chứa `.env` có khóa → đổi `LLM_SECKEY`, `OLLAMA_EMBED_SECKEY`, `API_AUTH_TOKEN` (≥ 32 ký tự ngẫu nhiên).
6. `MEMORY_JWT_SECRET` dùng chung bản thử và production → nên tách. Mật khẩu admin thử `11236212@st.neu.edu.vn` đã lộ qua chat → đổi.
7. API quản trị cũ (`/admin/*`) chỉ chặn bằng X-API-Key; bắt buộc JWT admin cho toàn bộ — sau demo.
8. HTTPS (Q9) + chính sách dữ liệu được duyệt (Q7) TRƯỚC khi mở đăng nhập cho sinh viên thật.

Sau demo: M5 cá nhân hóa (hồ sơ 4 trường, chỉ điền slot, có đồng ý); M6 SSO Microsoft / OTP (Q13); LLM viết lại câu mơ hồ
(`memory.enable_llm_rewrite`); G2 cho văn bản; G3/P5 (chunker giữ bảng, build lại FAISS); dọn `data/memory_test`.

## 4. KHỞI ĐỘNG BẢN THỬ
```bash
cd ~/chatbot_test
kill $(ss -ltnp | grep -E ':89(23|24) ' | grep -o 'pid=[0-9]*' | cut -d= -f2)
MEMORY_ENABLE=1 MEMORY_AUTH_ENABLE=1 MEMORY_DATA_DIR=$PWD/data/memory_test API_PORT=8923 \
  REGISTRY_PATH=$PWD/data/staging/gdB/registry_gdB.json nohup .venv/bin/python api8018.py > logs/api8923_dev.<đợt>.log 2>&1 &
MEMORY_DATA_DIR=$PWD/data/memory_test FRONTEND_DIR=frontend_dev ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 \
  nohup .venv/bin/python admin_api.py > logs/admin8924_dev.<đợt>.log 2>&1 &
```
Bỏ `MEMORY_AUTH_ENABLE=1` để thử như production (auth tắt). Tài khoản admin thử: `11236212@st.neu.edu.vn` (vai trò admin);
đổi vai trò: `scripts/mem_set_role.py`; tạo tài khoản: `scripts/mem_create_test_user.py`.

## 5. KIỂM THỬ (mỗi đợt, 8923/8924, so baseline trước sửa)
Unit `PATH=.venv/bin:$PATH bash tests/run_all.sh` (298) · `tests/eval/must_pass.py` (19/19) · `tests/eval/run_eval_http.py` → so
`tests/eval/after_mem4on2_20261009.json` / `after_mem4off2_20261009.json` (0 đổi đường, đọc từng câu khác, khác do LLM → chạy lại) ·
`tests/eval/run_dialogues.py` (45/45; `--login`, `--guest-lr --ref tests/eval/dialogues_m2off_20261008.json`, `--only <id>`) ·
`AB_MODES=A … tests/eval/ab_table_vs_rag.py OUT --runs 2` (84/84; chấm lại chế độ A bằng `grade()`) · readiness 2 bảng ·
`tests/eval/g2_e2e.py` · `tests/eval/g1_scoped.py` · `verify_all.sh` · `tests/eval/security_test.sh` · `tests/eval/security_auth.sh`
(46/46; > 2 lần/giờ thì restart 8923) · `tests/eval/load_auth.py` · `tests/eval/m2_latency.py` (+ đo resolver trên 101 câu × 4 trạng thái).

## 6. BẮT ĐẦU
1. Đọc mục 1; `git status`, `git log -3`; kiểm cổng 8018/8019/8923/8924 (chỉ xem); kiểm deploy mem4 + cờ production.
2. Hỏi người dùng làm gì trước trong mục 3 (gợi ý: kiểm production → C1/C2/C3 cho demo → M4 Mongo nếu còn thời gian trước 11/10,
   hoặc sau demo), báo kế hoạch ngắn, chờ duyệt.
