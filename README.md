# NGHIÊN CỨU VÀ PHÁT TRIỂN CƠ CHẾ QUẢN TRỊ TRI THỨC NHẰM NÂNG CAO ĐỘ CHÍNH XÁC CHO HỆ THỐNG CHATBOT NEU-ALLY TẠI TRƯỜNG ĐẠI HỌC KINH TẾ QUỐC DÂN

**Tên hệ thống:** NEU-Ally — trợ lý tư vấn tuyển sinh, học tập, quy chế và tra cứu cán bộ, giảng viên của Đại học Kinh tế Quốc dân (NEU)
**Nền tảng kế thừa:** NEU-Ally phiên bản đầu, thuộc khóa luận "Xây dựng hệ thống chatbot tư vấn tuyển sinh và quy chế đào tạo tại Đại
học Kinh tế Quốc dân" (Lý Hải Long, GVHD TS. Phạm Thảo, 12/2025). Đề tài này phát triển tiếp trên hệ thống đó (xem mục 1.1).
**Phát triển:** Nhóm P.Thảo, Minh Thu · **Phiên bản API:** 1.4.0 · **Cập nhật tài liệu:** 13/10/2026

Tài liệu này mô tả kiến trúc, cấu trúc mã nguồn, cách cài đặt, vận hành, kiểm thử và triển khai hệ thống.
Ghi chú chi tiết theo từng đợt phát triển nằm trong `docs/` (xem mục 13).

---

## Mục lục

1. [Giới thiệu và đóng góp chính](#1-giới-thiệu-và-đóng-góp-chính)
2. [Kiến trúc tổng quan](#2-kiến-trúc-tổng-quan)
3. [Luồng trả lời câu hỏi `/ask`](#3-luồng-trả-lời-câu-hỏi-ask)
4. [Quản trị tri thức: nạp dữ liệu và phát hiện xung đột](#4-quản-trị-tri-thức-nạp-dữ-liệu-và-phát-hiện-xung-đột)
5. [Nhớ ngữ cảnh, cá nhân hóa và tài khoản](#5-nhớ-ngữ-cảnh-cá-nhân-hóa-và-tài-khoản)
6. [Cấu trúc mã nguồn](#6-cấu-trúc-mã-nguồn)
7. [Cấu trúc thư mục dữ liệu](#7-cấu-trúc-thư-mục-dữ-liệu)
8. [Cài đặt](#8-cài-đặt)
9. [Cấu hình](#9-cấu-hình)
10. [API](#10-api)
11. [Vận hành](#11-vận-hành)
12. [Kiểm thử](#12-kiểm-thử)
13. [Tài liệu liên quan](#13-tài-liệu-liên-quan)
14. [Quyết định kiến trúc cần biết trước khi sửa code](#14-quyết-định-kiến-trúc-cần-biết-trước-khi-sửa-code)

---

## 1. Giới thiệu và đóng góp chính

Chatbot tư vấn của trường trả lời trên hai loại tri thức:

- **Dữ liệu có cấu trúc** (bảng): ngành đào tạo với điểm chuẩn và chỉ tiêu theo năm và phương thức (`nganh`), giảng viên với chức vụ,
  học hàm, học vị, đơn vị (`giangvien`).
- **Dữ liệu phi cấu trúc** (văn bản): quy chế, quyết định, thông báo, hướng dẫn… ở dạng PDF, DOCX, DOC, TXT, MD. Chỉ mục FAISS production hiện có
  43 văn bản, 4.636 đoạn (chunk) `active` (đếm ngày 13/10/2026 theo `source_file` trong `data/processed/vectorstore/index.pkl`).

Câu trả lời sai về số liệu (điểm chuẩn, học phí, chỉ tiêu) gây hại trực tiếp cho người hỏi. Đề tài vì vậy tập trung vào độ chính xác,
qua hai đóng góp chính và một phần mở rộng:

| | Hướng | Cơ chế | Kết quả đo |
|---|---|---|---|
| **Chính** | **Quản trị tri thức** | Phát hiện trùng lặp và xung đột khi nạp văn bản và bảng mới, đối chiếu chéo văn bản ↔ bảng, trạng thái duyệt của từng đoạn, hiệu lực theo thời gian (`valid_from`/`valid_to`), câu trả lời đã duyệt (K2) tự ngừng dùng khi nguồn đổi, kiểm tra sẵn sàng trước khi đưa bảng vào chatbot, sao lưu, snapshot và khôi phục | Mọi văn bản hoặc bảng mới phải qua bước kiểm tra xung đột và được quản trị viên xác nhận trước khi lên production |
| **Chính** | **Truy xuất kết hợp bảng – văn bản (code trước, LLM sau)** | Khớp thực thể theo registry (Tầng 0), tra bảng trực tiếp, phép tính và so sánh bằng code, mẫu câu trả lời cho một người, từ chối có kiểm soát; RAG lai FAISS + BM25 chỉ trên đoạn đã duyệt; LLM chỉ dùng cho RAG, câu tính toán phức tạp và tổng hợp, kèm kiểm tra số liệu (grounding) | 72/84 câu dạng bảng trả lời hoàn toàn bằng code (p50 0,0–0,3 s); A/B 42/42 |
| Mở rộng | **Nhớ ngữ cảnh hội thoại** | Theo dõi trạng thái dạng slot và viết lại câu nối tiếp thành câu độc lập (0 LLM). Câu nối tiếp khó mới gọi LLM viết lại, kết quả được kiểm bằng code. Lịch sử hội thoại **không** đưa vào prompt trả lời | Hội thoại đa lượt đúng hoàn toàn: 9/35 → 45/45; câu nối tiếp khó: 3/18 → 17/18; thêm < 1 ms cho câu độc lập |

Ngoài ra hệ thống có đăng nhập và tài khoản (JWT), cá nhân hóa tối thiểu có đồng ý riêng, và tích hợp với hệ thống NEUAI qua khóa
client.

### 1.1. So sánh với NEU-Ally phiên bản đầu

| Khía cạnh | NEU-Ally phiên bản đầu (code chính thức `api8022.py` + `combined2026`) | Phiên bản của đề tài này |
|---|---|---|
| Kiến trúc trả lời | RAG cơ bản: FAISS top-k = 4 (khóa luận ghi k = 8) → prompt → LLM | Nhiều tầng, code trước LLM sau: chốt chặn → câu đã duyệt (K2) → khớp thực thể → tra/tính trên bảng bằng code → pandas agent có grounding → RAG lai (mục 3) |
| Dữ liệu bảng | Bảng ngành dạng rộng (68 ngành × 29 cột) chỉ dùng cho pandas agent; danh sách giảng viên chuyển mỗi dòng thành một câu văn rồi embedding như văn bản (1.055/2.371 chunk, không có `source`) | Bảng giữ nguyên dạng bảng, khai báo trong `registry.json` (ngành, giảng viên), thêm bảng mới không cần sửa code |
| Câu cao nhất / so sánh / tính toán | 6 từ khóa cố định → pandas agent (`qwen2.5-coder:14b`; khóa luận ghi 7b), không kiểm tra kết quả; câu không chứa từ khóa đi RAG | `table_ops.py` tính bằng code; agent chỉ dùng khi code không xử lý được, và chỉ nhận khi mọi con số khớp kết quả thật |
| Truy xuất văn bản | Chỉ tìm theo vector, không ngưỡng; chunk cố định 1.000–1.500/200 ký tự | FAISS + BM25, ngưỡng tương đồng, chỉ dùng đoạn `active`, ưu tiên bản còn hiệu lực, gắn nhãn mục, mở rộng bảng trong văn bản |
| Cập nhật tri thức | Thu thập thủ công, build lại index; không kiểm tra trùng lặp hay mâu thuẫn | Quy trình nạp có duyệt: phát hiện trùng lặp/xung đột, đối chiếu chéo bảng ↔ văn bản, hiệu lực theo thời gian, snapshot và khôi phục (mục 4) |
| Câu trả lời đã kiểm chứng | Không có | K2: admin duyệt một lần, trả ngay không qua LLM, tự ngừng dùng khi nguồn đổi |
| Mô hình | gpt-oss:20b qua Ollama; embedding `qwen3-embedding:8b` (khóa luận ghi OpenAI); OCR Tesseract | vLLM qwen3.5-35b-a3b-int4; embedding qwen3-embedding:8b tự host; OCR Qwen3.5 vision (giữ Tesseract làm phương án) |
| Ngữ cảnh hội thoại | Không có, mỗi câu độc lập (stateless) | Có, là phần mở rộng (mục 5) |
| Quản trị | Không có giao diện quản trị | `admin_api.py` + `admin.html`: upload, duyệt, xung đột, bảng, FAQ, cấu hình |

---

## 2. Kiến trúc tổng quan

```
                    ┌────────────────────────── NẠP TRI THỨC (admin) ──────────────────────────┐
[PDF] ─ pipeline_pdf.py (OCR → metadata → Markdown → chunk) ─┐
[DOCX/DOC/TXT/MD] ─ pipeline_docx_txt.py ────────────────────┴─► chunks/*.json ─► conflict_detection.py
                                                                   (trùng lặp / mâu thuẫn / khác thời điểm;
                                                                    đối chiếu chéo với bảng; admin duyệt)
                                                                                 │ rebuild FAISS
[CSV/XLSX/XLS] ─ structured_data_pipeline.py ─► tables_staging ─► structured_conflict_detection.py
                                                                   (so khớp theo khóa; cảnh báo chéo với RAG)
                                                                                 │ ghi tables/*.csv + registry.json
                                                                                 ▼
                                                                     POST /admin/reload-index
                    └──────────────────────────────────────────────────────────────────────────┘
                                                                                 ▼
 Trình duyệt (chat.html) ──┐                          ┌─────────────────────────────────────────┐
 NEUAI (X-Client-Key) ─────┼──── POST /ask ──────────►│ api8018.py (cổng 8018)                  │
 chatts.neu.edu.vn (nginx)─┘                          │  memory/ (slot, viết lại câu, hồ sơ)    │
                                                      │  K2 → matcher → bảng (code) → agent/RAG │
                                                      │  auth_api.py: /auth/*, /me/*            │
                                                      └───────────────┬─────────────────────────┘
                                                                      │ llm_factory.py
                                              vLLM qwen3.5-35b-a3b-int4 (chat) · Ollama qwen3-embedding:8b (embedding)

 Trình duyệt quản trị (admin.html) ──────────────────►  admin_api.py (cổng 8019): upload, duyệt, xung đột, bảng, FAQ,
                                                         câu đã duyệt, cấu hình chung, snapshot/reset, thống kê bộ nhớ
```

| Tiến trình | Cổng production | Cổng bản thử | Vai trò |
|---|---|---|---|
| `api8018.py` | 8018 | 8923 (`API_PORT=8923`) | Máy chủ chatbot: `/ask`, `/feedback`, `/auth/*`, `/me/*`, `/admin/reload-index`, `/metadata` |
| `admin_api.py` | 8019 | 8924 (`ADMIN_API_PORT=8924`) | Máy chủ quản trị và phục vụ giao diện tĩnh (`admin.html`, `chat.html`, `chinh-sach-du-lieu.html`) |

Hai tiến trình chạy song song, dùng chung `data/`, `registry.json` và `general_config.json`. Việc ghi file JSON dùng chung được khóa
liên tiến trình (`json_store.py`).

**Mô hình đang dùng**

| Việc | Mô hình | Cấu hình |
|---|---|---|
| Sinh câu trả lời, router, pandas agent, viết lại câu khó, phân tích xung đột, trích metadata | vLLM `qwen3.5-35b-a3b-int4` (OpenAI-compatible) | `LLM_BACKEND=vllm`, `LLM_*` |
| Embedding (FAISS) | Ollama `qwen3-embedding:8b-ctx16k` | `EMBED_MODEL` (đổi model thì phải build lại toàn bộ index) |
| OCR PDF | Qwen3.5 vision (Ollama hoặc vLLM) hoặc Tesseract | `OCR_BACKEND=qwen3_5` · `qwen35_vllm` · `tesseract` |

Nhánh Ollama `qwen2.5:14b-instruct-ctx16k` vẫn giữ trong `llm_factory.py`. Muốn quay lại chỉ cần đặt `LLM_BACKEND=ollama` rồi khởi động
lại (xem `docs/MEM_doi_model_LLM.md`).

---

## 3. Luồng trả lời câu hỏi `/ask`

Mỗi câu hỏi đi lần lượt qua các tầng dưới đây. Tầng nào trả lời được thì dừng ở đó. Các tầng 0-LLM luôn đứng trước tầng có LLM.

1. **Kiểm tra đầu vào**: bắt buộc có `prompt`, tối đa 1.000 ký tự. Rate limit theo IP: 15 câu/phút cho khách. Client NEUAI được tính
   theo từng người dùng. Sau proxy, IP thật lấy từ `X-Real-IP` (`client_ip.py`).
2. **Xác định người hỏi**: Bearer JWT (người đã đăng nhập) / `X-Client-Key` (client tích hợp) / khách.
3. **Mở rộng viết tắt**: CNTT, KHMT, k68 → khóa 68… theo `general_config.json` khóa `abbreviations`.
4. **Chốt chặn** (0 LLM): hỏi về trường khác, jailbreak, liệt kê hàng loạt dữ liệu cá nhân, câu dự đoán (ví dụ "năm sau điểm chuẩn bao
   nhiêu").
5. **Câu trả lời đã duyệt (K2)**: khớp chính xác sau khi chuẩn hóa. Chỉ dùng khi checksum nguồn (dòng bảng, hoặc chunk cùng fingerprint
   index) chưa đổi; nguồn đã đổi thì quay lại pipeline và báo admin "cần duyệt lại".
6. **Cá nhân hóa** (nếu bật và người dùng đồng ý): "học phí khóa em" → "học phí khóa 66", "ngành em" → mã ngành trong hồ sơ.
7. **Nhớ ngữ cảnh**: phân loại câu thành `standalone` / `dependent` / `soft` / `ambiguous`, rồi viết lại câu phụ thuộc thành câu độc lập
   bằng slot. Câu khó đi qua cổng 0-LLM rồi mới tới LLM viết lại (~0,4 s, kiểm bằng code). Không xác định được người hoặc ngành đang nói
   tới thì hỏi lại. Khách hỏi câu phụ thuộc ngữ cảnh khi đăng nhập đang bật thì nhận lời mời đăng nhập, kèm gợi ý câu đầy đủ.
8. **Khớp thực thể (Tầng 0, `multi_entity_matcher.py`)**: tìm ngành hoặc người trong câu theo `registry.json`.
9. **Nhánh bảng** (theo thứ tự ưu tiên):
   - trả lời trực tiếp bằng dữ liệu (`direct_answer.py`);
   - phép tính tổng quát bằng code (`table_ops.py`): đếm, so sánh N ngành, cao nhất/thấp nhất, trung bình, so một ngành giữa hai năm,
     năm chưa có dữ liệu;
   - mẫu câu trả lời cho một người theo độ chi tiết câu hỏi; câu có/không ("X có phải Trưởng khoa không?");
   - hỏi thứ bảng không có (ví dụ kinh nghiệm làm việc) → tìm thêm văn bản của đúng người đó, hoặc LLM khoanh vùng trong dòng dữ liệu
     của người đó;
   - pandas agent (LLM), chỉ nhận kết quả khi mọi con số khớp kết quả code thật.
10. **Router + RAG**: router (LLM) chọn bảng hoặc văn bản. RAG kết hợp FAISS + BM25, ngưỡng `RAG_SIMILARITY_THRESHOLD`, chỉ dùng chunk
    `active`, ưu tiên phiên bản còn hiệu lực, mở rộng bảng trong văn bản, gắn nhãn mục. Câu nối tiếp về một văn bản thì tìm trong
    đúng văn bản đó.
11. **Phản hồi**: `content_markdown`, `citations` (bảng có checksum, PII đã che; văn bản có số hiệu), `meta` (`answer_status`,
    `resolved_question`, `response_time_ms`…). Lượt hỏi–đáp ghi vào FAQ log; lịch sử của người đã đăng nhập được ghi nền, bất đồng bộ.

---

## 4. Quản trị tri thức: nạp dữ liệu và phát hiện xung đột

### 4.1. Văn bản (phi cấu trúc)

```
upload → OCR (PDF) / đọc trực tiếp (DOCX/DOC/TXT/MD) → gợi ý metadata (loại văn bản, số hiệu, ngày hiệu lực…)
       → ADMIN xác nhận loại → sinh Markdown → ADMIN rà soát / sửa → finalize (chunk, trạng thái "cho_duyet")
       → conflict_detection: so với chunk đang active (embedding + LLM phân loại quan hệ)
       → ADMIN quyết định → chunk "active" → rebuild FAISS → /admin/reload-index
```

Các quan hệ được phân loại khi so một đoạn mới với đoạn đã có:

| Quan hệ | Xử lý |
|---|---|
| Trùng lặp tuyệt đối / tương đối | Đề xuất bỏ đoạn mới |
| Bổ sung thông tin (không xung đột) | Tự duyệt, có log; xem lại hoặc ghi đè bằng `review-auto` |
| Khác thời điểm / phạm vi áp dụng | Gắn `valid_from`/`valid_to`; khi trả lời ưu tiên phiên bản còn hiệu lực |
| Mâu thuẫn thực sự / không đủ thông tin | Chờ admin quyết định (giữ / loại / sửa đoạn / thay thế) |
| Văn bản mâu thuẫn với giá trị trong bảng | **Xung đột chéo**: admin duyệt trên web (giữ đoạn / loại đoạn / sửa đoạn / sửa bảng theo văn bản) |

Trạng thái chunk (`chunk_status.py`): `active`, `cho_duyet`, `bi_bo_qua`, `vo_hieu_hoa`, `thay_the`. Chỉ thao tác xác nhận tường minh
của admin mới chuyển một chunk sang `active`.

### 4.2. Bảng (có cấu trúc)

```
upload .csv/.xlsx/.xls → chọn khóa chính → staging → so khớp theo khóa với production (mới / trùng / thay đổi)
       → cảnh báo chéo: văn bản RAG đang nói giá trị khác cho cùng thực thể → ADMIN quyết định từng dòng
       → (bảng mới) khai báo cấu hình cho chatbot + bảng kiểm "sẵn sàng" → sao lưu tự động → ghi tables/*.csv
       → /admin/reload-index
```

Kiểm tra sẵn sàng (`table_readiness.py`, `/admin/readiness-check`): hệ thống tự sinh câu hỏi từ dữ liệu bảng rồi chạy thử bằng chính
đường trả lời của chatbot, trước khi cho phép áp dụng. Loại bảng gồm `nguoi` (một dòng một người), `thuc_the` (một dòng một thực thể)
và `chuoi_thoi_gian` (nhiều dòng một thực thể, theo năm hoặc phương thức).

### 4.3. `registry.json`

Mỗi bảng có một mục khai báo. Thêm bảng mới **không cần sửa code**: matcher, `direct_answer`, `table_ops`, citation và kiểm tra sẵn
sàng đều đọc từ đây.

| Trường | Ý nghĩa |
|---|---|
| `path`, `primary_key`, `description`, `table_kind` | Vị trí file, khóa chính (dùng cho cả matcher và so khớp xung đột), mô tả, loại bảng |
| `name_columns`, `entity_nouns` | Cột tên để khớp thực thể; danh từ gọi thực thể ("ngành", "thầy/cô") |
| `role_columns`, `group_columns`, `disambiguating_columns` | Chức vụ, đơn vị / phương thức; cột phân biệt dòng |
| `display_columns`, `column_labels`, `column_value_aliases` | Cột hiển thị, nhãn tiếng Việt, bí danh giá trị |
| `pii_columns`, `hidden_columns` | Che hoặc ẩn khi trả lời và trong citation |
| `categorical_filters`, `comparison_defaults` | Lọc theo giá trị phân loại; mặc định khi so sánh (ví dụ phương thức "Chuẩn") |
| `has_related_text_corpus`, `extra_instructions` | Có văn bản liên quan để tìm thêm; chỉ dẫn bổ sung cho LLM |
| `year_column`, `column_dtypes`, `column_synonyms` | Cột năm (bảng chuỗi thời gian), kiểu dữ liệu cột, từ đồng nghĩa của cột |
| `field_order`, `field_sentences`, `field_patterns`, `honorific_rules`, `role_subject_column`, `yesno_*` | Mẫu câu trả lời bằng code cho bảng người: thứ tự trường, câu mẫu, danh xưng, câu hỏi có/không |

Hiện có 2 bảng: `nganh` (khóa `Manganh`) và `giangvien` (khóa `email`). Bảng mới thêm qua web có form khai báo đầy đủ các trường này.
Bảng đã có thì sửa qua nút **Cấu hình cho chatbot**. Thêm bằng CLI thuần chỉ tạo được mục cơ bản, phải bổ sung sau.

---

## 5. Nhớ ngữ cảnh, cá nhân hóa và tài khoản

Phương pháp chi tiết và lý do lựa chọn (so sánh với NEU-Research): `docs/PHUONG_PHAP_NHO_NGU_CANH_VA_CA_NHAN_HOA.md`.

- **Nguyên lý "giải ngữ cảnh trước, pipeline giữ nguyên"**: câu nối tiếp ("còn năm 2023 thì sao?", "thầy ấy dạy môn gì?", "kể thêm")
  được viết lại thành câu độc lập rồi đi lại toàn bộ pipeline ở mục 3. Prompt sinh câu trả lời không nhận lịch sử, nên số liệu luôn lấy
  từ nguồn, không lẫn với lượt trước. Giao diện hiện dòng "Hiểu câu hỏi là: …".
- **Trạng thái slot** (`memory/state.py`): thực thể đang nói tới, năm, phương thức, thuộc tính, văn bản đang bàn, câu đã giải của lượt
  trước. Lưu trong RAM, có khóa và TTL.
- **Câu nối tiếp khó** (`memory/llm_rewrite.py`): "so với năm ngoái?", "ngành hỏi lúc nãy", "tóm tắt lại". Một cổng 0-LLM quyết định có
  gọi LLM viết lại hay không (timeout 3 s). Thực thể, năm và số trong câu viết lại phải có trong câu hỏi hoặc lịch sử, nếu không thì giữ
  hành vi cũ.
- **Cá nhân hóa tối thiểu** (`memory/profile.py`): hồ sơ 4 trường (tên gọi, năm nhập học, mã ngành, sở thích), có đồng ý riêng. Hồ sơ
  chỉ dùng để điền slot và xưng hô, không làm đổi số liệu. Không lưu MSSV, ngày sinh, số điện thoại, địa chỉ.
- **Tài khoản** (`memory/auth.py`, `auth_api.py`):
  - mật khẩu băm scrypt cùng tham số với NEUAI;
  - JWT HS256 sống 15 phút, refresh token 14 ngày xoay vòng và chỉ lưu bản băm; dùng lại token đã xoay thì thu hồi cả họ token;
  - khóa tạm sau 5 lần sai, rate limit riêng cho đăng nhập;
  - chỉ nhận email thuộc miền `st.neu.edu.vn`, `neu.edu.vn`;
  - vai trò `student` / `elevated_student` / `teacher` / `admin`.
  Người dùng xem, xuất và xóa được dữ liệu của mình (`/me/*`); admin chỉ xem số liệu tổng hợp. Chính sách dữ liệu hiển thị ở
  `chinh-sach-du-lieu.html`.
- **Kho lưu** (`memory/store_factory.py`): `MEMORY_STORE=json` (mặc định, production dùng `data/memory_prod/`) hoặc `mongo`
  (`memory/mongo_store.py`, cùng interface). Lịch sử được ghi nền (`memory/writer.py`), idempotent, không chặn `/ask`.
- **Client tích hợp** (`integration_clients.py`, `integration/neuai/`): NEUAI gửi `X-Client-Key`, `session_id` cố định và `user_id`.
  NEU-Ally chỉ giữ trạng thái slot trong RAM 30 phút theo id đã băm, không lưu văn bản hội thoại. Hướng dẫn: `docs/TICH_HOP_NEUAI.md`.

Các cờ bật/tắt nằm trong `general_config.json` khóa `memory` (`enable_memory`, `enable_auth`, `enable_llm_rewrite`, `guest_policy_when_auth`…)
và khóa `personalization.enabled`. Biến môi trường `MEMORY_ENABLE`, `MEMORY_AUTH_ENABLE`, `MEMORY_LLM_REWRITE`, `MEMORY_PERSONALIZATION`
ghi đè các cờ này khi chạy bản thử.

---

## 6. Cấu trúc mã nguồn

### 6.1. Máy chủ

| File | Vai trò |
|---|---|
| `api8018.py` | Máy chủ chatbot (Flask): toàn bộ luồng `/ask`, RAG (FAISS + BM25), router, pandas agent, grounding, FAQ log, `/feedback`, `/admin/reload-index`, `/admin/readiness-check`, `/admin/search-chunks`, `/metadata` |
| `auth_api.py` | Blueprint `/auth/*`, `/me/*`, `/admin/users*` gắn vào `api8018.py` (cùng tiến trình, dùng chung kho) |
| `admin_api.py` | Máy chủ quản trị (Flask): upload và các bước xử lý văn bản, xung đột, bảng, FAQ và câu đã duyệt, phản hồi người dùng, cấu hình chung, test case, snapshot/reset, thống kê bộ nhớ; phục vụ giao diện từ `FRONTEND_DIR` |

### 6.2. Trả lời câu hỏi

| File | Vai trò |
|---|---|
| `multi_entity_matcher.py` | Tầng 0: khớp thực thể cho mọi bảng trong `registry.json`, đọc CSV đúng kiểu dữ liệu |
| `direct_answer.py` | Trả lời trực tiếp từ dòng bảng cho câu tra cứu đơn giản (0 LLM) |
| `table_ops.py` | Phép tính tổng quát trên bảng bằng code: đếm, so sánh, cao nhất/thấp nhất, năm chưa có dữ liệu… |
| `approved_answers.py` | K2: câu trả lời đã duyệt, chống dùng câu đã cũ bằng checksum nguồn |
| `patterns.py` | Regex chung (năm, khoảng năm, mã ngành, email), mở rộng viết tắt |
| `llm_factory.py` | Tạo client LLM cho 5 vai trò (synth, agent, router, conflict, metadata); vLLM hoặc Ollama, trần token, timeout |
| `general_config.py` · `general_config.json` | Đọc/ghi cấu hình chung: luật nối tiếp, từ khóa PII, ngưỡng, viết tắt, RAG, memory, auth, tích hợp, cá nhân hóa |
| `source_checksum.py` | Checksum nguồn bảng và che PII cho citation (dùng chung giữa chatbot và admin) |
| `client_ip.py` | IP thật sau reverse proxy tin cậy (`X-Real-IP`, `TRUSTED_PROXIES`) |
| `integration_clients.py` | Xác thực client tích hợp (`X-Client-Key`), rate limit theo người dùng của client |
| `stdout_capture.py` | Bắt stdout theo từng luồng, tránh log của request này lọt vào câu trả lời của request khác |
| `json_store.py` | Đọc/ghi JSON nguyên tử, khóa liên tiến trình, không ghi đè file hỏng |
| `contacts.json` | Thông tin liên hệ đơn vị dùng trong câu trả lời |

### 6.3. Bộ nhớ và tài khoản (`memory/`)

| File | Vai trò |
|---|---|
| `resolver.py` | Phân loại câu nối tiếp và viết lại bằng slot (0 LLM) |
| `state.py` | Trạng thái hội thoại theo phiên (RAM, lock, TTL) |
| `llm_rewrite.py` | Tầng LLM cho câu nối tiếp khó, kiểm kết quả bằng code |
| `profile.py` | Hồ sơ cá nhân hóa tối thiểu |
| `auth.py` | Băm mật khẩu, JWT, refresh token, khóa tạm, rate limit đăng nhập |
| `store.py` · `mongo_store.py` · `store_factory.py` | Kho JSON / MongoDB, chọn kho qua `MEMORY_STORE` |
| `writer.py` | Bộ ghi nền (hàng đợi, idempotent, thử lại) |
| `stats.py` | Thống kê tổng hợp cho admin, chỉ trả số |

### 6.4. Nạp dữ liệu và xung đột

| File | Vai trò |
|---|---|
| `pipeline_pdf.py` | PDF: `ocr` → `prepare` (gợi ý metadata) → `generate` (Markdown) → `finalize` (chunk) |
| `pipeline_docx_txt.py` | DOCX/DOC/TXT/MD: đưa vào hàng đợi chung, dùng lại các bước của `pipeline_pdf.py` |
| `conflict_detection.py` | Xung đột văn bản, đối chiếu chéo với bảng, manifest, rebuild FAISS, snapshot/khôi phục |
| `structured_conflict_detection.py` | Lõi so khớp bảng theo khóa và đối chiếu chéo hai chiều; đọc/ghi bảng tập trung ở `load_table_df()`/`save_table_df()` |
| `structured_data_pipeline.py` | CLI nạp và cập nhật bảng, sao lưu và khôi phục, các lệnh `*-web` cho giao diện |
| `table_readiness.py` | Gợi ý nhãn cột, bảng kiểm bắt buộc, dấu vân tay bảng |
| `chunk_status.py` | Quy ước trạng thái và định danh chunk |
| `registry.json` | Khai báo cấu hình từng bảng (mục 4.3) |

### 6.5. Giao diện, tích hợp, công cụ

| Đường dẫn | Nội dung |
|---|---|
| `frontend/` | Giao diện **production** do 8019 phục vụ: `chat.html` (hỏi–đáp, đăng nhập, lịch sử, hồ sơ), `admin.html` (quản trị), `chinh-sach-du-lieu.html`, `css/`, `vendor/` (marked, DOMPurify) |
| `frontend_dev/` | Bản giao diện đang phát triển, dùng cho 8924 (`FRONTEND_DIR=frontend_dev`); khi deploy thì chép sang `frontend/` |
| `integration/neuai/` | `neu.agent.ts`, `agentControllers.diff`, `smoke_test.mjs` cho phía NEUAI |
| `scripts/` | `build_vectorstore.py`, `verify_all.sh`, `delete_file_clean.py`, `check_chunks_detail.py`, `calibrate_thresholds.py`, `mem_*.py` (tạo tài khoản thử, đổi vai trò, chuyển JSON → Mongo), `c3_*.py` / `snapshot_faq.py` / `diff_faq_snapshot.py` (dọn và so FAQ log), `deploy_*.sh` / `rollback_*.sh` đang dùng; `scripts/_cu/` là các script deploy cũ, chỉ giữ để tra cứu |
| `tests/` | 36 file unit test + `tests/eval/` (bộ đánh giá hồi quy, hội thoại, bảo mật, tải) |
| `thu_nghiem/` | Thử nghiệm OCR (so sánh Tesseract, PaddleOCR, Qwen-VL…) và dữ liệu bảng mẫu để thử luồng xung đột |
| `docs/` | Báo cáo thiết kế, kết quả từng đợt, hướng dẫn kiểm thử, tích hợp, triển khai |
| `HANDOFF_20261005.md`, `PROMPT_TIEP_THEO_20261010.md` | Nhật ký bàn giao và trạng thái mới nhất (đầu file là mới nhất) |
| `deploy/`, `_archive/`, `logs/` | Bản release, mốc deploy, bản chụp quay lui; sao lưu cũ; log máy chủ. Không đưa vào git |

---

## 7. Cấu trúc thư mục dữ liệu

`data/` không có trong git (dung lượng lớn, chứa dữ liệu thật).

```
data/
├── raw/                    # tài liệu gốc: pdf/ docx/ doc/ txt/ md/ excel/ structured_upload/
├── processed/
│   ├── txt/                # văn bản sau OCR / chuyển đổi + *_review.json (metadata chờ xác nhận)
│   ├── markdown/           # Markdown đã rà soát
│   ├── chunks/             # *.json — đoạn văn bản + metadata (trang_thai, valid_from/valid_to…); _backups/
│   ├── vectorstore/        # index.faiss, index.pkl, fingerprint.txt
│   ├── tables/             # bảng production *.csv (+ bản sao lưu *.bak_<thời gian>.csv)
│   ├── tables_staging/     # bảng đang chờ duyệt
│   └── conflict/           # manifest.json, decision_log*.jsonl, embedding_cache.pkl, pending_cross/, snapshots/
├── memory_prod/            # tài khoản + lịch sử hội thoại của production (kho JSON)
├── memory_test/            # tương tự, cho bản thử 8923
└── staging/                # dữ liệu tạm của các đợt xử lý
```

FAQ log, phản hồi người dùng và câu trả lời đã duyệt cũng nằm trong `data/processed/`. Các thư mục con được module tự tạo khi chưa có.
Chỉ cần chuẩn bị nội dung trong `data/raw/`, hoặc giải nén bộ dữ liệu có sẵn (mục 8).

---

## 8. Cài đặt

Yêu cầu: Linux, Python 3.10 trở lên, truy cập được máy chủ vLLM và Ollama embedding. `poppler-utils` cho `pdf2image`; Tesseract
(`tesseract-ocr`, `tesseract-ocr-vie`) chỉ cần khi `OCR_BACKEND=tesseract`.

```bash
# 1. Môi trường
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# 2. Dữ liệu: tải data.zip và giải nén vào gốc dự án → <gốc>/data/
#    https://drive.google.com/file/d/1znt2tZMa5YVF2vEcV2_y27XEBl3F4Tbs/view?usp=sharing

# 3. Biến môi trường
cp .env.example .env && chmod 600 .env    # điền khóa (mục 9.1)

# 4. Chỉ mục FAISS (chỉ khi chưa có data/processed/vectorstore/ hoặc vừa đổi EMBED_MODEL)
.venv/bin/python scripts/build_vectorstore.py
```

---

## 9. Cấu hình

### 9.1. Biến môi trường (`.env`)

`.env` không đưa vào git và không được in khóa ra log hay báo cáo. Mẫu: `.env.example`.

| Nhóm | Biến | Mặc định / ghi chú |
|---|---|---|
| Bảo mật admin | `API_AUTH_TOKEN` | **Bắt buộc.** Khóa `X-API-Key` cho mọi endpoint `/admin/*` (dùng chung cho 8018 và 8019) |
| LLM chat | `LLM_BACKEND` | `vllm` (mặc định) hoặc `ollama` |
| | `LLM_BASE_URL`, `LLM_SECKEY`, `LLM_CHAT_MODEL`, `LLM_AGENT_MODEL` | `http://10.2.13.58:8037/vllm/v1`, header `x-ollama-seckey`, `qwen3.5-35b-a3b-int4`; agent mặc định dùng chung model chat |
| | `LLM_MAX_TOKENS_<ROLE>`, `LLM_TIMEOUT_<ROLE>`, `LLM_MAX_RETRIES` | ROLE = `SYNTH`/`AGENT`/`ROUTER`/`CONFLICT`; mặc định 1024/512/128/512 token, 60/60/15/120 s, 1 lần thử lại |
| | `OLLAMA_SERVER`, `OLLAMA_SECKEY`, `CHAT_MODEL`, `AGENT_MODEL`, `AGENT_KEEP_ALIVE`, `METADATA_MODEL`, `CONFLICT_LLM_BACKEND`, `CONFLICT_LLM_MODEL` | Chỉ dùng cho nhánh Ollama cũ |
| Embedding | `EMBED_MODEL`, `OLLAMA_EMBED_SECKEY` | `qwen3-embedding:8b-ctx16k`; phải khớp model đã dùng khi build index |
| OCR | `OCR_BACKEND`, `OLLAMA_VISION_*`, `VLLM_OCR_*`, `OCR_DPI`, `TESSERACT_CMD`, `TESSERACT_LANG`, `POPPLER_PATH` | `qwen3_5` (Qwen3.5:4b vision qua Ollama), `qwen35_vllm`, `tesseract` |
| Máy chủ | `API_PORT`, `ADMIN_API_PORT`, `FRONTEND_DIR`, `API8018_BASE_URL` | `8018`, `8019`, `frontend`, `http://127.0.0.1:8018` (địa chỉ admin gọi `/admin/reload-index`) |
| Bảo vệ `/ask` | `ALLOWED_ORIGIN`, `RATE_LIMIT_MAX_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS`, `FEEDBACK_RATE_LIMIT_MAX`, `MAX_QUESTION_CHARS`, `TRUSTED_PROXIES` | `""` (chặn CORS lạ), `15`/`60`, `10`, `1000`, `127.0.0.1,::1` |
| RAG | `RAG_SIMILARITY_THRESHOLD`, `REGISTRY_PATH` | `0.55` (hiệu chỉnh lại khi đổi model embedding: `scripts/calibrate_thresholds.py`) |
| Bộ nhớ / tài khoản | `MEMORY_DATA_DIR` | Production `data/memory_prod`; **bản thử bắt buộc `data/memory_test`** |
| | `MEMORY_JWT_SECRET` (tên biến chọn qua `MEMORY_JWT_SECRET_ENV`) | ≥ 32 ký tự; bản thử dùng khóa riêng (ví dụ `MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST`) |
| | `MEMORY_STORE`, `MONGODB_URI`, `MONGO_DB` | `json` (mặc định) hoặc `mongo`; DB mặc định `neually_test` |
| | `MEMORY_ENABLE`, `MEMORY_AUTH_ENABLE`, `MEMORY_LLM_REWRITE`, `MEMORY_PERSONALIZATION`, `MEMORY_REFRESH_COOKIE` | Ghi đè cờ trong `general_config.json` |
| Tích hợp | `NEUAI_CLIENT_KEY` | ≥ 32 ký tự; tên biến khai ở `general_config.json` → `integration.clients[].key_env` |

### 9.2. `general_config.json`

Cấu hình logic toàn hệ thống, không gắn với một bảng cụ thể. Sửa trên trang quản trị (**Cấu hình chung**) hoặc sửa file rồi gọi
`/admin/reload-index`; file JSON hỏng thì hệ thống báo lỗi và giữ bản cũ đang chạy. Các khóa chính: `followup_rules`, `pii_keywords`,
`thresholds` (ngưỡng K2 / liên quan), `abbreviations`, `rag` (cờ L0b: mở rộng bảng, nhãn mục, fallback router), `memory` (mục 5),
`single_person`, `table_readiness`, `matcher`, `auth`, `integration.clients`, `personalization`.

> **Chống overfit:** mọi hành vi nghiệp vụ mới phải đi qua `general_config.json` hoặc `registry.json`. Không viết tên bảng, tên cột hay
> vá riêng cho từng câu hỏi trong code. Dữ liệu bảng là nguồn sự thật.

---

## 10. API

### 10.1. Chatbot (`api8018.py`)

```
POST /ask
Headers: Content-Type: application/json
         [Authorization: Bearer <access JWT>]     — người đã đăng nhập
         [X-Client-Key: <khóa client>]           — client tích hợp (NEUAI)
Body:    {"prompt": "...", "session_id": "...",
          "user_id": "...", "history": [...], "profile": {...}}   — 3 trường cuối: chỉ client tích hợp
Response 200:
  {"content_markdown": "...", "citations": [...], "session_id": "...", "status": "success",
   "meta": {"answer_status": "ok|no_result|clarify|refused|needs_login",
            "resolved_question": "...", "resolved_from_profile": [...],
            "source": "approved|...", "response_time_ms": 123, ...}}
Lỗi: 400 (thiếu prompt / quá dài), 401 (token hết hạn / khóa client sai), 429 + Retry-After
```

| Endpoint | Mô tả |
|---|---|
| `POST /feedback` | Người dùng đánh giá câu trả lời (👍/👎, góp ý) |
| `POST /auth/register` · `login` · `refresh` · `logout` · `logout-all` · `change-password` | Tài khoản |
| `GET/DELETE /me`, `GET/PUT/DELETE /me/profile`, `POST /me/consent/personalization` | Thông tin cá nhân, hồ sơ, đồng ý cá nhân hóa |
| `GET/DELETE /me/conversations`, `GET/PATCH/DELETE /me/conversations/<sid>`, `GET /me/export` | Lịch sử hội thoại, xuất dữ liệu |
| `GET /admin/users`, `PATCH /admin/users/<uid>`, `POST /admin/users/bulk` | Quản lý tài khoản (vai trò admin) |
| `POST /admin/reload-index` | Nạp lại FAISS, BM25, matcher, registry, bảng, `general_config.json` mà không cần restart (`X-API-Key`) |
| `POST /admin/readiness-check`, `POST /admin/search-chunks` | Chạy thử bảng mới bằng đường trả lời thật; tìm chunk |
| `GET /metadata` | Thông tin dịch vụ (tên, phiên bản, model, câu hỏi mẫu) |

Hợp đồng tích hợp đầy đủ cho NEUAI: `docs/TICH_HOP_NEUAI.md`.

### 10.2. Quản trị (`admin_api.py`)

Mọi `/admin/*` yêu cầu `X-API-Key: <API_AUTH_TOKEN>`. Khi bật đăng nhập, giao diện quản trị còn yêu cầu tài khoản có vai trò `admin`.

| Nhóm | Endpoint |
|---|---|
| Văn bản | `/admin/upload`, `/admin/files`, `/admin/delete-file`, `/admin/start-step`, `/admin/job/<id>`, `/admin/cancel-job/<id>`, `/admin/active-jobs`, `/admin/review-meta`, `/admin/markdown`, `/admin/prepare-md`, `/admin/chunks`, `/admin/save-all`, `/admin/rag-in`, `/admin/process`, `/admin/rebuild-index` |
| Xung đột văn bản | `/admin/start-check`, `/admin/check-conflict`, `/admin/analyze-conflict`, `/admin/analyze-chunk-pairs`, `/admin/apply-decisions`, `/admin/pending`, `/admin/status`, `/admin/step-status`, `/admin/pending-cross-conflicts`, `/admin/apply-cross-conflict-decisions` |
| Bảng | `/admin/tables`, `/admin/table-preview`, `/admin/table-update`, `/admin/table-config`, `/admin/update-table-config`, `/admin/apply-table-dtypes`, `/admin/preview-structured-table`, `/admin/analyze-structured-upload`, `/admin/recheck-cross-rag`, `/admin/table-readiness`, `/admin/apply-structured-decisions`, `/admin/table-backups`, `/admin/restore-table-backup`, `/admin/remove-structured-table` |
| FAQ, câu đã duyệt, phản hồi | `/admin/faq`, `/admin/faq/status`, `/admin/faq/delete`, `/admin/faq/approve`, `/admin/faq/unapprove`, `/admin/approved-answers`, `/admin/source-status`, `/admin/approve-source`, `/admin/faq/push-to-rag`, `/admin/feedback`, `/admin/feedback/status`, `/admin/feedback/push-to-rag` |
| Cấu hình, test | `/admin/general-config` (GET/POST), `/admin/general-config/apply`, `/admin/test-cases`, `/admin/run-test-case`, `/admin/snapshot`, `/admin/latest-snapshot`, `/admin/reset-test`, `/admin/memory/stats` |

### 10.2b. API đối tác: file → markdown (`partner_md.py`)

Một file (hoặc URL file trên MinIO) vào, markdown khâu cuối của pipeline ra. Không chunk, không hỏi đáp, **không kiểm tra xung đột**,
không ghi vào `data/` (xử lý trong thư mục tạm, xóa ngay sau khi xong). Mặc định TẮT: `general_config.json` → `partner_markdown.enabled`.

```
POST /API/RagFile
Headers: X-Client-Key: <NEUAI_CLIENT_KEY trong .env, >= 32 ký tự>

Cách 1 — gửi file trực tiếp:  multipart/form-data, trường `file` (.pdf .docx .txt .md; tối đa 100 MB, PDF tối đa 200 trang; không nhận .doc)
Cách 2 — gửi URL (MinIO):     Content-Type: application/json, cùng khung body với /ask
  {"context": {"language": "vi", "project": "demo-project", "project_id": null,
               "extra_data": {"document": [{"url": "http://10.2.13.54:9000/...pdf", "name": "Quy che.pdf"}]}},
   "model_id": "FILE", "prompt": "", "user_id": "user@example.com"}
  Chỉ tải từ host trong `partner_markdown.allowed_url_hosts`, không theo redirect; tối đa 5 file/lần.

Response 200 (đồng bộ: giữ kết nối tới khi OCR xong, mặc định chờ tối đa 30 phút — đặt timeout phía gọi >= 30 phút):
  {"session_id": "", "status": "done", "content_markdown": "# ... markdown khâu cuối ...",
   "meta": {"model": "FILE_MARKDOWN", "response_time_ms": 133837, "loai_van_ban": "Quyết định",
            "markdown_da_chinh_xac": false, "processed_files_count": 1, "failed_files_count": 0,
            "file_errors": [], "notice": "..."}, "attachments": null, "result": {"markdown": "..."}}
  Nhiều file: markdown ghép, mỗi file ngăn bằng "## Tệp: <tên>" và "---"; file lỗi nằm ở meta.file_errors, file còn lại vẫn trả.
  Quá thời gian chờ (hoặc ?wait=0): 202 {"job_id": "..."} → GET /API/RagFile/<job_id> (cùng header) tới khi status = done.
Lỗi: 401 thiếu/sai khóa · 400 thiếu file / url_not_allowed · 413 quá dung lượng/số trang · 415 file không hợp lệ ·
     502 download_failed / all_files_failed · 503 ocr_unavailable (máy chủ OCR tạm ngừng)
```

PDF dùng OCR Qwen3.5-35B-A3B qua vLLM 8037 (`partner_markdown.ocr_backend`, không đổi `.env`), khoảng 5–6 giây/trang (23 trang ≈ 2 phút 14 giây).
DOCX/TXT/MD vài giây. Khoá thử nhanh: `curl -m 1800 -H "X-Client-Key: $KEY" -F "file=@quyche.pdf" http://<host>:8018/API/RagFile`.

### 10.3. Giao diện web

- **`chat.html`**: hỏi–đáp, hiển thị "Hiểu câu hỏi là…", citation, đánh giá, đăng nhập / đăng ký, lịch sử hội thoại, hồ sơ và đồng ý
  cá nhân hóa.
- **`admin.html`**: bấm **Cấu hình** để nhập địa chỉ Admin (8019), Chat (8018) và API Key; key được làm sạch và kiểm tra ngay khi lưu,
  lưu trong `localStorage`. Các tab:
  - Chatbot (hỏi thử);
  - Tài liệu (RAG): upload, chạy từng bước, chờ kiểm tra xung đột, xung đột chéo;
  - Dữ liệu bảng: phân tích xung đột, bảng kiểm sẵn sàng, cấu hình cho chatbot, sao lưu và khôi phục;
  - FAQ / câu đã duyệt / phản hồi;
  - Cấu hình chung;
  - Test cases;
  - Thống kê bộ nhớ.
- **Snapshot / Reset test** (đầu mọi trang): Snapshot chụp chunk, manifest, mọi bảng `.csv` và `registry.json`. Reset khôi phục từ
  snapshot gần nhất rồi rebuild FAISS một lần. Luôn bấm Snapshot trước khi thử nghiệm. Nếu không có snapshot, Reset chỉ dọn được văn
  bản có tiền tố `test_`, bảng thì không hoàn tác được.

---

## 11. Vận hành

### 11.1. Khởi động

```bash
# Production
nohup .venv/bin/python api8018.py   > logs/api8018.log   2>&1 &
nohup .venv/bin/python admin_api.py > logs/admin_api.log 2>&1 &

# Bản thử (song song, KHÔNG đụng kho tài khoản production)
API_PORT=8923 MEMORY_DATA_DIR=$PWD/data/memory_test MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST \
  nohup .venv/bin/python api8018.py > logs/api8923.log 2>&1 &
ADMIN_API_PORT=8924 FRONTEND_DIR=frontend_dev API8018_BASE_URL=http://127.0.0.1:8923 \
  MEMORY_DATA_DIR=$PWD/data/memory_test nohup .venv/bin/python admin_api.py > logs/admin_api_8924.log 2>&1 &
```

> **Lưu ý:** `general_config.json` dùng chung giữa bản thử và production. Bản thử thiếu `MEMORY_DATA_DIR=data/memory_test` sẽ ghi vào
> kho tài khoản production.

### 11.2. Lệnh CLI

```bash
# Văn bản PDF
python pipeline_pdf.py ocr [file.pdf]                 # OCR (batch nếu không truyền file)
python pipeline_pdf.py prepare [file.txt]              # gợi ý metadata → *_review.json
python pipeline_pdf.py generate [file_review.json]     # sinh Markdown theo loại văn bản đã xác nhận
python pipeline_pdf.py finalize [file_review.json]     # cắt chunk

# Văn bản DOCX/DOC/TXT/MD
python pipeline_docx_txt.py docx|txt|md [file]
python pipeline_docx_txt.py list
python pipeline_docx_txt.py detail <base_name>

# Xung đột văn bản
python conflict_detection.py bootstrap                  # chỉ chạy 1 lần khi khởi tạo
python conflict_detection.py check-file <file.md> [base_name]
python conflict_detection.py check <base_name>
python conflict_detection.py list-pending | status | prune | reset-cache
python conflict_detection.py review-auto <base_name>
python conflict_detection.py rebuild-index
python conflict_detection.py revert-doc <base_name>
python conflict_detection.py cleanup-test [prefix]
python conflict_detection.py snapshot [nhan] | list-snapshots | latest-snapshot | restore-snapshot <ten>

# Bảng
python structured_data_pipeline.py add <file> <ten_bang> [--key-cols=A,B] [--auto safe|replace]
python structured_data_pipeline.py status | list-tables
python structured_data_pipeline.py discard-staging <ten_file>
python structured_data_pipeline.py remove-table <ten_bang>
python structured_data_pipeline.py list-backups <ten_bang>
python structured_data_pipeline.py restore-backup <ten_bang> <file_backup>
# analyze-web / apply-web / recheck-cross-web / get-config-web / update-config-web: admin_api.py gọi ngầm

# Tiện ích
python scripts/build_vectorstore.py                     # build FAISS từ toàn bộ chunk active
python scripts/delete_file_clean.py <base_name>         # xóa hẳn 1 văn bản (tự snapshot trước)
python scripts/check_chunks_detail.py                   # liệt kê trạng thái chunk theo văn bản
bash   scripts/verify_all.sh                            # kiểm tra nhanh production (API_BASE/ADM_BASE cho bản thử)
MEMORY_DATA_DIR=$PWD/data/memory_test python scripts/mem_create_test_user.py --email ...   # tạo tài khoản thử
MEMORY_DATA_DIR=... python scripts/mem_set_role.py --email ... --role admin                # đổi vai trò
```

### 11.3. Quy trình triển khai

1. Sửa code và giao diện (`frontend_dev/`) → kiểm thử trên **8923/8924** (mục 12). Ghi baseline trước khi sửa và so sánh trước/sau;
   không được có câu nào từ đúng thành sai.
2. Đóng gói `deploy/releases/release_<đợt>/` kèm `MANIFEST.sha256`; viết `scripts/deploy_<đợt>.sh` và `scripts/rollback_<đợt>.sh`.
3. Chạy thử không thay đổi gì: `DRY_RUN=1 bash scripts/deploy_<đợt>.sh`, rồi chạy thật `bash scripts/deploy_<đợt>.sh`. Script chỉ restart
   cổng cần thiết và ghi mốc vào `deploy/state/<đợt>_last`.
4. Nếu có sự cố: `bash scripts/rollback_<đợt>.sh`.

Bản sao lưu từng đợt đặt cạnh file với hậu tố `*.before_<đợt>`; dọn định kỳ bằng `scripts/don_dep_20261013.py`, file được chuyển vào
`_archive/`.

Phương án tên miền, HTTPS và tường lửa cho 8018/8019 (đang hoãn): `docs/S9_HTTPS_PROXY_TUONG_LUA.md`.

---

## 12. Kiểm thử

| Bộ | Lệnh | Kết quả gần nhất (13/10) |
|---|---|---|
| Unit test (không cần LLM) | `bash tests/run_all.sh` | 377/377 |
| Câu bắt buộc đúng | `python tests/eval/must_pass.py ...` | 19/19 |
| Hồi quy 101 câu | `python tests/eval/run_eval_http.py http://127.0.0.1:8923/ask out.json tests/eval/test_questions.csv` → `python tests/eval/compare.py <truoc>.json out.json` | 0 câu đổi đường trả lời, 0 lộ bản in gỡ lỗi |
| Hội thoại đa lượt (45) | `python tests/eval/run_dialogues.py ...` (đăng nhập / khách / NEUAI) | 45/45 · 45/45 · 45/45 |
| Câu nối tiếp khó | `tests/eval/dialogues_hard.json` | 26/27 |
| A/B bảng ↔ RAG | `python tests/eval/ab_table_vs_rag.py` | 42/42 (36 câu 0-LLM) |
| End-to-end | `profile_e2e.py`, `g2_e2e.py`, `g1_scoped.py` | 15/15 · 9/9 · 8/8 |
| Bảo mật | `bash tests/eval/security_test.sh`, `python tests/eval/security_auth.py` | 6/6 · 52/52 |
| Tải | `python tests/eval/load_auth.py` | 10/10 (10 người song song) |
| Tích hợp NEUAI | `node integration/neuai/smoke_test.mjs` | ĐẠT |
| Kiểm tra hệ thống | `API_BASE=http://127.0.0.1:8923 ADM_BASE=http://127.0.0.1:8924 bash scripts/verify_all.sh` | 22 PASS · 1 WARN · 0 FAIL |

Quy ước khi kiểm thử:

- Mọi `/ask` gửi `"eval": true` để không ghi FAQ log và không bị rate limit (chỉ có tác dụng từ IP nội bộ).
- Câu đi qua agent hoặc RAG có thể khác nhau giữa các lần chạy, nên phải đọc từng câu, không chỉ đếm số câu khác.
- Hướng dẫn chi tiết: `docs/MEM_huong_dan_kiem_thu.md`, `docs/HUONG_DAN_TEST_NHO_NGU_CANH.md`, `docs/C1_checklist_UI.md`.
- Dữ liệu bảng mẫu để thử luồng xung đột: `thu_nghiem/du_lieu_thay_doi/`.

---

## 13. Tài liệu liên quan

| Tài liệu | Nội dung |
|---|---|
| `docs/PHUONG_PHAP_NHO_NGU_CANH_VA_CA_NHAN_HOA.md` | Phương pháp nhớ ngữ cảnh và cá nhân hóa, so sánh với NEU-Research, số liệu đo |
| `docs/MEM_bao_cao_thiet_ke_20261006.md`, `docs/MEM_quyet_dinh_20261006.md` | Thiết kế module Memory / Auth và các quyết định đã chốt |
| `docs/MEM_ket_qua_*.md`, `docs/BAO_CAO_TONG_HOP_L0_L0b.md` | Kết quả từng đợt (L0, L0b, G1, G2, M0–M4, mem4, int1, q1, cq1+m5, y2030) |
| `docs/MEM_doi_model_LLM.md` | Chuyển từ Ollama qwen2.5 sang vLLM qwen3.5, cách quay lại |
| `docs/MEM_ab_bang_vs_rag.md` | So sánh trả lời bằng bảng và bằng RAG |
| `docs/MEM_chinh_sach_du_lieu_NHAP.md` | Chính sách dữ liệu cá nhân (Luật 91/2025/QH15, NĐ 356/2025/NĐ-CP) |
| `docs/TICH_HOP_NEUAI.md` | Hợp đồng API cho NEUAI |
| `docs/S9_HTTPS_PROXY_TUONG_LUA.md` | Phương án tên miền, HTTPS, tường lửa |
| `docs/C2_kich_ban_demo.md`, `docs/C3_don_faq.md` | Kịch bản demo; dọn FAQ log |
| `docs/lich_su/`, `docs/tham_khao/` | Prompt các đợt cũ; tư liệu tham khảo (lịch sử NEU) |

---

## 14. Quyết định kiến trúc cần biết trước khi sửa code

1. **Code trước, LLM sau.** Tầng 0-LLM (K2, matcher, trả lời trực tiếp, `table_ops`, mẫu câu cho một người, từ chối) luôn đứng trước
   agent và RAG. Thêm tính năng mới thì ưu tiên mở rộng tầng 0-LLM qua cấu hình.
2. **Grounding số liệu.** Câu trả lời cuối của pandas agent chỉ được nhận khi mọi con số (kể cả năm) khớp kết quả code thật. Bản in gỡ
   lỗi của agent bị lọc trước khi trả về.
3. **Lịch sử hội thoại không vào prompt trả lời.** Lịch sử chỉ dùng để viết lại câu hỏi. Đổi nguyên tắc này sẽ làm số liệu lượt trước lẫn
   vào câu trả lời lượt sau.
4. **Bảng hiện lưu bằng `.csv`** trong `data/processed/tables/`. Đọc/ghi tập trung ở `load_table_df()`/`save_table_df()`
   (`structured_conflict_detection.py`); khi chuyển sang CSDL thật chỉ cần thay hai hàm này.
5. **Duyệt tự động có kiểm soát.** Quan hệ "bổ sung thông tin" được tự duyệt và ghi log, xem lại bằng `review-auto`. Mâu thuẫn thì luôn
   chờ admin. Quyết định loại bỏ có chủ đích của admin không bị các cặp so sánh khác ghi đè.
6. **Hiệu lực theo thời gian.** `valid_from`/`valid_to` gắn cho đoạn khác thời điểm hoặc phạm vi áp dụng; khi trả lời, hệ thống ưu tiên
   phiên bản đang có hiệu lực.
7. **Đồng bộ ngay.** Mọi thay đổi dữ liệu đều gọi `/admin/reload-index`. Nếu máy chủ chatbot không chạy, hệ thống báo rõ, không âm thầm
   bỏ qua.
8. **Câu đã duyệt (K2) khớp chính xác, không dùng embedding.** Embedding coi "2025" và "2026" gần giống nhau (0,895), dễ trả nhầm năm.
   Mỗi lần rebuild index, mọi câu K2 dựa trên RAG phải được duyệt lại.
9. **File sao lưu (`*.bak_<thời gian>`) không được đặt trong thư mục bị quét** (ví dụ chunk sao lưu vào `chunks/_backups/`). Nếu không,
   chúng sẽ bị hiểu nhầm thành văn bản mới. `list_all_chunk_base_names()` có lọc thêm `.bak_` để phòng sai sót.
10. **Snapshot/Reset phải bao mọi loại dữ liệu.** Loại dữ liệu mới thêm sau này phải được nối vào `snapshot_production()` và
    `restore_snapshot()` (`conflict_detection.py`).
11. **Bảo mật.**
    - Khóa chỉ để trong `.env`, không ghi ra log, báo cáo hay git.
    - Không tin `X-Forwarded-For`; chỉ đọc `X-Real-IP` từ proxy tin cậy.
    - Audit chỉ lưu bản băm email và IP.
    - Admin không đọc được nội dung hội thoại của người dùng.
12. **Giao diện.** Không dùng emoji; dùng icon nét `.ico .ico-<tên>` (`css/common.css`). Sửa ở `frontend_dev/` trước, deploy mới chép
    sang `frontend/`.
