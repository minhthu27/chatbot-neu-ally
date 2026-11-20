<div align="center">

# NEU-Ally

**Trợ lý tư vấn tuyển sinh, quy chế đào tạo và tra cứu cán bộ, giảng viên của Trường Đại học Kinh tế Quốc dân**

*Hệ thống chatbot với cơ chế quản trị tri thức nhằm nâng cao độ chính xác của câu trả lời*

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-API-000000?logo=flask&logoColor=white)
![FAISS](https://img.shields.io/badge/Retrieval-FAISS%20%2B%20BM25-0A66C2)
![LLM](https://img.shields.io/badge/LLM-vLLM%20%7C%20Ollama-6E40C9)
![Version](https://img.shields.io/badge/API-v1.4.0-2EA44F)

</div>

---

## Đề tài

**Nghiên cứu và phát triển cơ chế quản trị tri thức nhằm nâng cao độ chính xác cho hệ thống chatbot NEU-Ally tại Trường Đại học Kinh tế Quốc dân.**

Đề tài phát triển tiếp trên hệ thống NEU-Ally thuộc khóa luận *"Xây dựng hệ thống chatbot tư vấn tuyển sinh và quy chế đào tạo tại Đại học Kinh tế Quốc dân"* (Lý Hải Long, GVHD TS. Phạm Thảo, 12/2025).

**Nhóm thực hiện:** P.Thảo, Minh Thu

## Mục lục

1. [Tổng quan](#1-tổng-quan)
2. [Điểm nổi bật](#2-điểm-nổi-bật)
3. [Kiến trúc hệ thống](#3-kiến-trúc-hệ-thống)
4. [Luồng trả lời câu hỏi](#4-luồng-trả-lời-câu-hỏi)
5. [Quản trị tri thức](#5-quản-trị-tri-thức)
6. [Nhớ ngữ cảnh, cá nhân hóa và tài khoản](#6-nhớ-ngữ-cảnh-cá-nhân-hóa-và-tài-khoản)
7. [Cấu trúc mã nguồn](#7-cấu-trúc-mã-nguồn)
8. [Cài đặt và khởi chạy](#8-cài-đặt-và-khởi-chạy)
9. [Cấu hình](#9-cấu-hình)
10. [Tham chiếu API](#10-tham-chiếu-api)
11. [Giao diện web](#11-giao-diện-web)
12. [Nguyên tắc thiết kế](#12-nguyên-tắc-thiết-kế)

---

## 1. Tổng quan

NEU-Ally trả lời câu hỏi của sinh viên, thí sinh và phụ huynh dựa trên hai loại tri thức:

| Loại tri thức | Nội dung | Cách lưu |
|---|---|---|
| **Có cấu trúc** | Ngành đào tạo (điểm chuẩn, chỉ tiêu theo năm và phương thức), giảng viên (chức vụ, học hàm, học vị, đơn vị) | Bảng CSV khai báo trong `registry.json` |
| **Phi cấu trúc** | Quy chế, quyết định, thông báo, hướng dẫn ở dạng PDF, DOCX, DOC, TXT, MD | Đoạn văn bản (chunk) kèm metadata, chỉ mục FAISS và BM25 |

Chỉ mục văn bản của hệ thống gồm 43 văn bản với 4.636 đoạn đang hiệu lực.

Câu trả lời về số liệu như điểm chuẩn, học phí, chỉ tiêu ảnh hưởng trực tiếp đến người hỏi, vì vậy hệ thống được thiết kế quanh hai mục tiêu: **kiểm soát chất lượng tri thức đầu vào** và **ưu tiên tính toán bằng mã nguồn trước khi dùng mô hình ngôn ngữ**.

## 2. Điểm nổi bật

| | Hướng | Cơ chế | Kết quả đo |
|---|---|---|---|
| **1** | **Quản trị tri thức** | Phát hiện trùng lặp và xung đột khi nạp văn bản, bảng mới; đối chiếu chéo văn bản với bảng; trạng thái duyệt từng đoạn; hiệu lực theo thời gian (`valid_from`, `valid_to`); câu trả lời đã duyệt tự ngừng dùng khi nguồn thay đổi; kiểm tra sẵn sàng trước khi đưa bảng vào chatbot; sao lưu, snapshot, khôi phục | Mọi văn bản và bảng mới đều qua bước kiểm tra xung đột và được quản trị viên xác nhận trước khi lên production |
| **2** | **Truy xuất kết hợp bảng và văn bản, mã nguồn trước, LLM sau** | Khớp thực thể theo registry, tra bảng trực tiếp, tính toán và so sánh bằng mã, mẫu câu trả lời cho một người, từ chối có kiểm soát; RAG lai FAISS + BM25 chỉ trên đoạn đã duyệt; LLM dùng cho RAG, câu tính toán phức tạp và tổng hợp, kèm kiểm tra số liệu (grounding) | 72/84 câu dạng bảng trả lời hoàn toàn bằng mã (p50 0,0–0,3 s); A/B bảng và RAG đạt 42/42 |
| **3** | **Nhớ ngữ cảnh hội thoại** | Theo dõi trạng thái dạng slot, viết lại câu nối tiếp thành câu độc lập; câu nối tiếp khó dùng LLM viết lại và được kiểm bằng mã; lịch sử hội thoại không đưa vào prompt trả lời | Hội thoại đa lượt đúng hoàn toàn từ 9/35 lên 45/45; câu nối tiếp khó từ 3/18 lên 17/18; thêm dưới 1 ms cho câu độc lập |

Ngoài ra hệ thống có đăng nhập và tài khoản (JWT), cá nhân hóa tối thiểu với sự đồng ý riêng của người dùng, trang quản trị đầy đủ và tích hợp với hệ thống NEUAI qua khóa client.

### So sánh với NEU-Ally phiên bản đầu

| Khía cạnh | Phiên bản đầu | Phiên bản của đề tài |
|---|---|---|
| Kiến trúc trả lời | RAG cơ bản: FAISS → prompt → LLM | Nhiều tầng, mã nguồn trước LLM sau: chốt chặn → câu đã duyệt → khớp thực thể → tra và tính trên bảng → pandas agent có grounding → RAG lai |
| Dữ liệu bảng | Bảng ngành chỉ dùng cho pandas agent; danh sách giảng viên chuyển thành câu văn rồi embedding | Giữ nguyên dạng bảng, khai báo trong `registry.json`; thêm bảng mới không cần sửa mã |
| Câu cao nhất, so sánh, tính toán | Từ khóa cố định gọi pandas agent, không kiểm tra kết quả | `table_ops.py` tính bằng mã; agent chỉ dùng khi mã không xử lý được và chỉ được nhận khi mọi con số khớp kết quả thật |
| Truy xuất văn bản | Tìm theo vector, không ngưỡng | FAISS + BM25, ngưỡng tương đồng, chỉ dùng đoạn đang hiệu lực, gắn nhãn mục, mở rộng bảng trong văn bản |
| Cập nhật tri thức | Thu thập thủ công, build lại chỉ mục | Quy trình nạp có duyệt: phát hiện trùng lặp và xung đột, đối chiếu chéo, hiệu lực theo thời gian, snapshot và khôi phục |
| Câu trả lời đã kiểm chứng | Không có | Quản trị viên duyệt một lần, trả ngay không qua LLM, tự ngừng dùng khi nguồn đổi |
| Mô hình | gpt-oss:20b (Ollama), OCR Tesseract | vLLM `qwen3.5-35b-a3b-int4`, embedding `qwen3-embedding:8b`, OCR Qwen3.5 vision |
| Ngữ cảnh hội thoại | Mỗi câu độc lập | Nhớ ngữ cảnh theo slot, viết lại câu nối tiếp |
| Quản trị | Không có giao diện | `admin_api.py` và `admin.html`: tải lên, duyệt, xung đột, bảng, FAQ, cấu hình |

## 3. Kiến trúc hệ thống

```
        NẠP TRI THỨC (quản trị viên)
 PDF ─ pipeline_pdf.py (OCR → metadata → Markdown → chunk) ──┐
 DOCX/DOC/TXT/MD ─ pipeline_docx_txt.py ─────────────────────┴─► chunks ─► conflict_detection.py
                                                                 (trùng lặp, mâu thuẫn, khác thời điểm,
                                                                  đối chiếu chéo với bảng, admin duyệt)
 CSV/XLSX/XLS ─ structured_data_pipeline.py ─► staging ─► structured_conflict_detection.py
                                                                 (so khớp theo khóa, cảnh báo chéo với RAG)
                                                                              │
                                                              POST /admin/reload-index
                                                                              ▼
 Trình duyệt (chat.html) ──┐                     ┌────────────────────────────────────────┐
 NEUAI (X-Client-Key) ─────┼─── POST /ask ──────►│ api8018.py                             │
 Reverse proxy (nginx) ────┘                     │  memory/  slot, viết lại câu, hồ sơ    │
                                                 │  Câu đã duyệt → matcher → bảng → RAG   │
                                                 │  auth_api.py  /auth/*, /me/*           │
                                                 └───────────────┬────────────────────────┘
                                                                 │ llm_factory.py
                                       vLLM (chat) · Ollama qwen3-embedding:8b (embedding)

 Trình duyệt (admin.html) ─────► admin_api.py: tải lên, duyệt, xung đột, bảng, FAQ,
                                 câu đã duyệt, cấu hình chung, snapshot, thống kê
```

| Tiến trình | Cổng mặc định | Vai trò |
|---|---|---|
| `api8018.py` | 8018 (`API_PORT`) | Máy chủ chatbot: `/ask`, `/feedback`, `/auth/*`, `/me/*`, `/admin/reload-index`, `/metadata` |
| `admin_api.py` | 8019 (`ADMIN_API_PORT`) | Máy chủ quản trị, phục vụ giao diện tĩnh (`admin.html`, `chat.html`, `chinh-sach-du-lieu.html`) |

Hai tiến trình chạy song song, dùng chung `data/`, `registry.json` và `general_config.json`; việc ghi file JSON dùng chung được khóa liên tiến trình (`json_store.py`).

**Mô hình sử dụng**

| Việc | Mô hình | Cấu hình |
|---|---|---|
| Sinh câu trả lời, router, pandas agent, viết lại câu, phân tích xung đột, trích metadata | vLLM `qwen3.5-35b-a3b-int4` (tương thích OpenAI) | `LLM_BACKEND=vllm` |
| Embedding | Ollama `qwen3-embedding:8b` | `EMBED_MODEL` |
| OCR PDF | Qwen3.5 vision (Ollama hoặc vLLM) hoặc Tesseract | `OCR_BACKEND` |

Nhánh Ollama vẫn được hỗ trợ trong `llm_factory.py`, chọn bằng `LLM_BACKEND=ollama`.

## 4. Luồng trả lời câu hỏi

Mỗi câu hỏi đi lần lượt qua các tầng sau; tầng nào trả lời được thì dừng. Các tầng không dùng LLM luôn đứng trước các tầng có LLM.

1. **Kiểm tra đầu vào**: bắt buộc có `prompt`, tối đa 1.000 ký tự; giới hạn tần suất theo IP và theo người dùng của client tích hợp.
2. **Xác định người hỏi**: Bearer JWT, `X-Client-Key` hoặc khách.
3. **Mở rộng viết tắt**: CNTT, KHMT, k68… theo `general_config.json`.
4. **Chốt chặn** (không LLM): hỏi về trường khác, jailbreak, liệt kê hàng loạt dữ liệu cá nhân, câu dự đoán.
5. **Câu trả lời đã duyệt**: khớp chính xác sau chuẩn hóa; chỉ dùng khi checksum nguồn chưa đổi.
6. **Cá nhân hóa**: điền "khóa em", "ngành em" từ hồ sơ khi người dùng đã đồng ý.
7. **Nhớ ngữ cảnh**: phân loại câu (`standalone`, `dependent`, `soft`, `ambiguous`) và viết lại câu phụ thuộc thành câu độc lập; hỏi lại khi chưa xác định được đối tượng.
8. **Khớp thực thể** (`multi_entity_matcher.py`): tìm ngành hoặc người trong câu theo `registry.json`.
9. **Nhánh bảng**, theo thứ tự ưu tiên: trả lời trực tiếp (`direct_answer.py`) → phép tính bằng mã (`table_ops.py`: đếm, so sánh, cao nhất, thấp nhất, trung bình, so sánh giữa các năm) → mẫu câu trả lời cho một người và câu có/không → tìm thêm văn bản của đúng người đó → pandas agent chỉ nhận kết quả khi mọi con số khớp kết quả thật.
10. **Router và RAG**: router chọn bảng hoặc văn bản; RAG kết hợp FAISS và BM25, ngưỡng tương đồng, chỉ dùng đoạn hiệu lực, ưu tiên phiên bản còn hiệu lực, gắn nhãn mục.
11. **Phản hồi**: `content_markdown`, `citations` (kèm checksum, dữ liệu cá nhân được che), `meta` (`answer_status`, `resolved_question`, `response_time_ms`…).

## 5. Quản trị tri thức

### 5.1. Văn bản

```
Tải lên → OCR (PDF) hoặc đọc trực tiếp → gợi ý metadata (loại văn bản, số hiệu, ngày hiệu lực)
        → quản trị viên xác nhận → sinh Markdown → rà soát → chia chunk
        → so với chunk đang hiệu lực (embedding + LLM phân loại quan hệ)
        → quản trị viên quyết định → chunk hiệu lực → dựng lại FAISS → nạp lại chỉ mục
```

| Quan hệ giữa đoạn mới và đoạn đã có | Xử lý |
|---|---|
| Trùng lặp tuyệt đối hoặc tương đối | Đề xuất bỏ đoạn mới |
| Bổ sung thông tin | Tự duyệt, ghi nhật ký, có thể xem lại |
| Khác thời điểm hoặc phạm vi áp dụng | Gắn `valid_from`, `valid_to`; khi trả lời ưu tiên phiên bản còn hiệu lực |
| Mâu thuẫn hoặc không đủ thông tin | Chờ quản trị viên quyết định: giữ, loại, sửa hoặc thay thế |
| Văn bản mâu thuẫn với giá trị trong bảng | Xung đột chéo, quản trị viên duyệt trên giao diện web |

Trạng thái đoạn (`chunk_status.py`): `active`, `cho_duyet`, `bi_bo_qua`, `vo_hieu_hoa`, `thay_the`. Chỉ thao tác xác nhận của quản trị viên mới chuyển một đoạn sang `active`.

### 5.2. Bảng

```
Tải lên CSV/XLSX/XLS → chọn khóa chính → staging → so khớp theo khóa với production (mới, trùng, thay đổi)
        → cảnh báo chéo: văn bản RAG nói giá trị khác cho cùng thực thể → quản trị viên quyết định từng dòng
        → (bảng mới) khai báo cấu hình chatbot + bảng kiểm sẵn sàng → sao lưu tự động → ghi bảng → nạp lại chỉ mục
```

Kiểm tra sẵn sàng (`table_readiness.py`) tự sinh câu hỏi từ dữ liệu bảng rồi chạy thử bằng chính đường trả lời của chatbot trước khi cho phép áp dụng.

### 5.3. Khai báo bảng bằng `registry.json`

Mỗi bảng có một mục khai báo; thêm bảng mới không cần sửa mã vì matcher, trả lời trực tiếp, phép tính, citation và kiểm tra sẵn sàng đều đọc từ đây.

| Trường | Ý nghĩa |
|---|---|
| `path`, `primary_key`, `description`, `table_kind` | Vị trí file, khóa chính, mô tả, loại bảng |
| `name_columns`, `entity_nouns` | Cột tên để khớp thực thể; danh từ gọi thực thể |
| `role_columns`, `group_columns`, `disambiguating_columns` | Chức vụ, đơn vị hoặc phương thức, cột phân biệt dòng |
| `display_columns`, `column_labels`, `column_value_aliases` | Cột hiển thị, nhãn tiếng Việt, bí danh giá trị |
| `pii_columns`, `hidden_columns` | Che hoặc ẩn khi trả lời và trong citation |
| `categorical_filters`, `comparison_defaults` | Lọc theo giá trị phân loại; mặc định khi so sánh |
| `year_column`, `column_dtypes`, `column_synonyms` | Cột năm, kiểu dữ liệu, từ đồng nghĩa của cột |
| `field_order`, `field_sentences`, `field_patterns`, `honorific_rules`, `yesno_*` | Mẫu câu trả lời bằng mã cho bảng người |

Hiện có hai bảng: `nganh` (khóa `Manganh`) và `giangvien` (khóa `email`).

## 6. Nhớ ngữ cảnh, cá nhân hóa và tài khoản

- **Giải ngữ cảnh trước, pipeline giữ nguyên.** Câu nối tiếp ("còn năm 2023 thì sao?", "thầy ấy dạy môn gì?") được viết lại thành câu độc lập rồi đi lại toàn bộ pipeline. Prompt sinh câu trả lời không nhận lịch sử nên số liệu luôn lấy từ nguồn. Giao diện hiển thị dòng "Hiểu câu hỏi là: …".
- **Trạng thái slot** (`memory/state.py`): thực thể, năm, phương thức, thuộc tính, văn bản đang bàn; lưu trong bộ nhớ, có khóa và thời hạn.
- **Câu nối tiếp khó** (`memory/llm_rewrite.py`): một cổng không dùng LLM quyết định có gọi LLM viết lại hay không; thực thể, năm và số trong câu viết lại phải xuất hiện trong câu hỏi hoặc lịch sử.
- **Cá nhân hóa tối thiểu** (`memory/profile.py`): hồ sơ gồm tên gọi, năm nhập học, mã ngành, sở thích, có đồng ý riêng; chỉ dùng để điền slot và xưng hô, không lưu mã số sinh viên, ngày sinh, số điện thoại, địa chỉ.
- **Tài khoản** (`memory/auth.py`, `auth_api.py`): mật khẩu băm scrypt; JWT HS256 15 phút; refresh token 14 ngày xoay vòng, chỉ lưu bản băm, phát hiện dùng lại để thu hồi cả họ token; khóa tạm sau 5 lần sai; chỉ nhận email thuộc miền của trường; các vai trò `student`, `elevated_student`, `teacher`, `admin`.
- **Quyền riêng tư**: người dùng xem, xuất và xóa dữ liệu của mình qua `/me/*`; quản trị viên chỉ xem số liệu tổng hợp và không đọc được nội dung hội thoại.
- **Kho lưu** (`memory/store_factory.py`): JSON (mặc định) hoặc MongoDB cùng giao diện; lịch sử được ghi nền, không chặn `/ask`.
- **Tích hợp NEUAI** (`integration_clients.py`): client gửi `X-Client-Key`, `session_id` và `user_id`; NEU-Ally chỉ giữ trạng thái slot trong bộ nhớ, theo mã đã băm, không lưu văn bản hội thoại.

## 7. Cấu trúc mã nguồn

```
.
├── api8018.py                      # Máy chủ chatbot: luồng /ask, RAG, router, agent, grounding
├── admin_api.py                    # Máy chủ quản trị
├── auth_api.py                     # Blueprint /auth/*, /me/*, /admin/users*
├── multi_entity_matcher.py         # Khớp thực thể theo registry
├── direct_answer.py                # Trả lời trực tiếp từ dòng bảng
├── table_ops.py · table_query.py   # Phép tính và truy vấn trên bảng bằng mã
├── approved_answers.py             # Câu trả lời đã duyệt, kiểm tra checksum nguồn
├── intro_answer.py · meta_route.py # Câu giới thiệu và câu về chính hệ thống
├── conflict_detection.py           # Xung đột văn bản, đối chiếu chéo, snapshot, dựng FAISS
├── structured_*.py · table_readiness.py   # Nạp bảng, xung đột bảng, kiểm tra sẵn sàng
├── pipeline_pdf.py · pipeline_docx_txt.py # Xử lý PDF và DOCX/DOC/TXT/MD
├── partner_md.py                   # API đối tác: tệp → Markdown
├── llm_factory.py                  # Client LLM theo vai trò (vLLM hoặc Ollama)
├── general_config.py/.json         # Cấu hình logic toàn hệ thống
├── registry.json                   # Khai báo bảng dữ liệu
├── memory/                         # Slot, viết lại câu, hồ sơ, xác thực, kho lưu
└── frontend/                       # chat.html, admin.html, chinh-sach-du-lieu.html
```

Dữ liệu (`data/`) không nằm trong repository; cấu trúc thư mục dữ liệu:

```
data/
├── raw/                  # tài liệu gốc
├── processed/
│   ├── txt/ · markdown/  # văn bản sau OCR/chuyển đổi, Markdown đã rà soát
│   ├── chunks/           # đoạn văn bản + metadata
│   ├── vectorstore/      # index.faiss, index.pkl
│   ├── tables/           # bảng production (*.csv)
│   ├── tables_staging/   # bảng chờ duyệt
│   └── conflict/         # manifest, nhật ký quyết định, snapshot
└── memory_prod/          # tài khoản và lịch sử hội thoại
```

## 8. Cài đặt và khởi chạy

**Yêu cầu:** Linux, Python 3.10 trở lên, máy chủ vLLM (chat) và Ollama (embedding) truy cập được; `poppler-utils` cho `pdf2image`; Tesseract (`tesseract-ocr`, `tesseract-ocr-vie`) khi dùng `OCR_BACKEND=tesseract`.

```bash
# 1. Môi trường Python
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt

# 2. Biến môi trường
cp .env.example .env && chmod 600 .env     # điền khóa theo mục 9

# 3. Dữ liệu: đặt bộ dữ liệu của hệ thống vào thư mục data/ ở gốc dự án

# 4. Khởi chạy
nohup .venv/bin/python api8018.py   > logs/api8018.log   2>&1 &
nohup .venv/bin/python admin_api.py > logs/admin_api.log 2>&1 &
```

Chạy bản thử song song, tách biệt kho tài khoản:

```bash
API_PORT=8923 MEMORY_DATA_DIR=$PWD/data/memory_test MEMORY_JWT_SECRET_ENV=MEMORY_JWT_SECRET_TEST \
  .venv/bin/python api8018.py
ADMIN_API_PORT=8924 API8018_BASE_URL=http://127.0.0.1:8923 MEMORY_DATA_DIR=$PWD/data/memory_test \
  .venv/bin/python admin_api.py
```

**Dòng lệnh**

```bash
# Văn bản PDF
python pipeline_pdf.py ocr [file.pdf]               # OCR
python pipeline_pdf.py prepare [file.txt]           # gợi ý metadata
python pipeline_pdf.py generate [file_review.json]  # sinh Markdown
python pipeline_pdf.py finalize [file_review.json]  # chia chunk

# Văn bản DOCX/DOC/TXT/MD
python pipeline_docx_txt.py docx|txt|md [file]

# Xung đột văn bản
python conflict_detection.py check-file <file.md> [base_name]
python conflict_detection.py rebuild-index
python conflict_detection.py snapshot [nhan] | list-snapshots | restore-snapshot <ten>

# Bảng
python structured_data_pipeline.py add <file> <ten_bang> [--key-cols=A,B]
python structured_data_pipeline.py status | list-tables | list-backups <ten_bang>
```

## 9. Cấu hình

### 9.1. Biến môi trường (`.env`)

`.env` không đưa vào git. Mẫu đầy đủ: `.env.example`.

| Nhóm | Biến | Ghi chú |
|---|---|---|
| Bảo mật quản trị | `API_AUTH_TOKEN` | Bắt buộc. Khóa `X-API-Key` cho mọi endpoint `/admin/*` |
| LLM chat | `LLM_BACKEND`, `LLM_BASE_URL`, `LLM_SECKEY`, `LLM_CHAT_MODEL`, `LLM_AGENT_MODEL` | `vllm` (mặc định) hoặc `ollama` |
| | `LLM_MAX_TOKENS_<ROLE>`, `LLM_TIMEOUT_<ROLE>`, `LLM_MAX_RETRIES` | `ROLE` = `SYNTH`, `AGENT`, `ROUTER`, `CONFLICT` |
| Embedding | `EMBED_MODEL`, `OLLAMA_EMBED_SECKEY` | Phải khớp mô hình đã dùng khi dựng chỉ mục |
| OCR | `OCR_BACKEND`, `OLLAMA_VISION_*`, `VLLM_OCR_*`, `OCR_DPI`, `TESSERACT_CMD` | `qwen3_5`, `qwen35_vllm`, `tesseract` |
| Máy chủ | `API_PORT`, `ADMIN_API_PORT`, `FRONTEND_DIR`, `API8018_BASE_URL` | Cổng mặc định 8018 và 8019 |
| Bảo vệ `/ask` | `ALLOWED_ORIGIN`, `RATE_LIMIT_MAX_REQUESTS`, `RATE_LIMIT_WINDOW_SECONDS`, `MAX_QUESTION_CHARS`, `TRUSTED_PROXIES` | |
| RAG | `RAG_SIMILARITY_THRESHOLD`, `REGISTRY_PATH` | Ngưỡng mặc định 0,55 |
| Bộ nhớ và tài khoản | `MEMORY_DATA_DIR`, `MEMORY_JWT_SECRET` (tên biến chọn qua `MEMORY_JWT_SECRET_ENV`), `MEMORY_STORE`, `MONGODB_URI`, `MONGO_DB` | Khóa JWT từ 32 ký tự trở lên |
| | `MEMORY_ENABLE`, `MEMORY_AUTH_ENABLE`, `MEMORY_LLM_REWRITE`, `MEMORY_PERSONALIZATION` | Ghi đè các cờ trong `general_config.json` |
| Tích hợp | `NEUAI_CLIENT_KEY` | Từ 32 ký tự trở lên |

### 9.2. `general_config.json`

Cấu hình logic dùng chung, không gắn với một bảng cụ thể: `followup_rules`, `pii_keywords`, `thresholds`, `abbreviations`, `rag`, `memory`, `single_person`, `table_readiness`, `matcher`, `auth`, `integration.clients`, `personalization`, `partner_markdown`. Chỉnh trên trang quản trị (**Cấu hình chung**) hoặc sửa file rồi gọi `/admin/reload-index`; nếu file hỏng, hệ thống báo lỗi và giữ bản đang chạy.

## 10. Tham chiếu API

### 10.1. Chatbot

```
POST /ask
Headers: Content-Type: application/json
         [Authorization: Bearer <access JWT>]    người dùng đã đăng nhập
         [X-Client-Key: <khóa client>]           client tích hợp (NEUAI)
Body:    {"prompt": "...", "session_id": "...",
          "user_id": "...", "history": [...], "profile": {...}}   ba trường cuối chỉ dành cho client tích hợp
Response 200:
  {"content_markdown": "...", "citations": [...], "session_id": "...", "status": "success",
   "meta": {"answer_status": "ok|no_result|clarify|refused|needs_login",
            "resolved_question": "...", "response_time_ms": 123, ...}}
Lỗi: 400 (thiếu hoặc quá dài), 401 (token hết hạn hoặc khóa client sai), 429 kèm Retry-After
```

| Endpoint | Mô tả |
|---|---|
| `POST /feedback` | Đánh giá câu trả lời |
| `POST /auth/register`, `login`, `refresh`, `logout`, `logout-all`, `change-password` | Tài khoản |
| `GET/DELETE /me`, `GET/PUT/DELETE /me/profile`, `POST /me/consent/personalization` | Thông tin cá nhân, hồ sơ, đồng ý cá nhân hóa |
| `GET/DELETE /me/conversations`, `GET/PATCH/DELETE /me/conversations/<sid>`, `GET /me/export` | Lịch sử hội thoại, xuất dữ liệu |
| `GET /admin/users`, `PATCH /admin/users/<uid>`, `POST /admin/users/bulk` | Quản lý tài khoản (vai trò `admin`) |
| `POST /admin/reload-index` | Nạp lại FAISS, BM25, matcher, registry, bảng và cấu hình mà không cần khởi động lại |
| `POST /admin/readiness-check`, `POST /admin/search-chunks` | Chạy thử bảng mới; tìm chunk |
| `GET /metadata` | Thông tin dịch vụ |

### 10.2. Quản trị

Mọi `/admin/*` yêu cầu `X-API-Key: <API_AUTH_TOKEN>`.

| Nhóm | Chức năng |
|---|---|
| Văn bản | Tải lên, liệt kê, xóa, chạy từng bước xử lý, theo dõi và hủy tác vụ, rà soát metadata và Markdown, chia chunk, dựng lại chỉ mục |
| Xung đột văn bản | Kiểm tra, phân tích, áp dụng quyết định, xung đột chéo văn bản với bảng |
| Bảng | Xem trước, cập nhật, cấu hình cho chatbot, kiểu dữ liệu, kiểm tra sẵn sàng, đối chiếu chéo với RAG, sao lưu và khôi phục, gỡ bảng |
| FAQ, câu đã duyệt, phản hồi | Duyệt, bỏ duyệt, trạng thái nguồn, đưa vào RAG |
| Cấu hình | Cấu hình chung, snapshot, reset, thống kê bộ nhớ |

### 10.3. API đối tác: tệp → Markdown (`partner_md.py`)

Nhận một tệp (hoặc URL tệp trên kho lưu trữ được phép) và trả về Markdown khâu cuối của pipeline. Không chia chunk, không kiểm tra xung đột, không ghi vào `data/`. Bật bằng `partner_markdown.enabled` trong `general_config.json`.

```
POST /API/RagFile
Headers: X-Client-Key: <NEUAI_CLIENT_KEY>

Cách 1: multipart/form-data, trường `file` (.pdf, .docx, .txt, .md)
Cách 2: application/json, khung giống /ask, tệp ở context.extra_data.document[].url
        (chỉ tải từ máy chủ trong partner_markdown.allowed_url_hosts)

Response 200: {"status": "done", "content_markdown": "...", "meta": {...}, "result": {"markdown": "..."}}
Tác vụ dài: 202 {"job_id": "..."} → GET /API/RagFile/<job_id> đến khi status = done
Lỗi: 401, 400, 413, 415, 502, 503
```

## 11. Giao diện web

- **`chat.html`**: hỏi đáp, dòng "Hiểu câu hỏi là…", trích dẫn nguồn, đánh giá, đăng nhập và đăng ký, lịch sử hội thoại, hồ sơ và đồng ý cá nhân hóa.
- **`admin.html`**: các tab Chatbot (hỏi thử), Tài liệu (RAG), Dữ liệu bảng, FAQ / câu đã duyệt / phản hồi, Cấu hình chung, Thống kê bộ nhớ. Nút **Snapshot** chụp toàn bộ chunk, manifest, bảng và registry; **Reset** khôi phục từ snapshot gần nhất.
- **`chinh-sach-du-lieu.html`**: chính sách dữ liệu cá nhân của hệ thống.

## 12. Nguyên tắc thiết kế

1. **Mã nguồn trước, LLM sau.** Các tầng không dùng LLM luôn đứng trước agent và RAG; tính năng mới ưu tiên mở rộng ở các tầng này thông qua cấu hình.
2. **Grounding số liệu.** Câu trả lời của pandas agent chỉ được nhận khi mọi con số, kể cả năm, khớp kết quả tính bằng mã.
3. **Lịch sử hội thoại không vào prompt trả lời.** Lịch sử chỉ dùng để viết lại câu hỏi, nhờ đó số liệu lượt trước không lẫn vào lượt sau.
4. **Hành vi nghiệp vụ nằm trong cấu hình.** Mọi hành vi mới đi qua `general_config.json` hoặc `registry.json`; không viết tên bảng, tên cột hay xử lý riêng cho từng câu hỏi trong mã.
5. **Câu trả lời đã duyệt khớp chính xác.** Không dùng embedding để tránh nhầm các câu chỉ khác năm; câu dựa trên RAG phải được duyệt lại mỗi lần dựng chỉ mục.
6. **Duyệt tự động có kiểm soát.** Quan hệ "bổ sung thông tin" được tự duyệt và ghi nhật ký; mâu thuẫn luôn chờ quản trị viên; quyết định loại bỏ có chủ đích không bị ghi đè.
7. **Hiệu lực theo thời gian.** Đoạn khác thời điểm hoặc phạm vi áp dụng mang `valid_from`, `valid_to`; khi trả lời ưu tiên phiên bản đang hiệu lực.
8. **Đồng bộ ngay.** Mọi thay đổi dữ liệu đều gọi `/admin/reload-index`; nếu máy chủ chatbot không chạy, hệ thống báo rõ.
9. **Snapshot bao trọn dữ liệu.** Loại dữ liệu mới phải được nối vào `snapshot_production()` và `restore_snapshot()` trong `conflict_detection.py`.
10. **Bảo mật.** Khóa chỉ nằm trong `.env`; không tin `X-Forwarded-For`, chỉ đọc `X-Real-IP` từ proxy tin cậy; nhật ký kiểm toán chỉ lưu bản băm email và IP.
