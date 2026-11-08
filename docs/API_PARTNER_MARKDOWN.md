# API đối tác: file → markdown (NEU-Ally)

Đối tác gửi 1 file; hệ thống trả về **markdown cuối** của pipeline xử lý văn bản (OCR/đọc file → nhận diện loại văn bản → đánh header).
Không chunk, không hỏi đáp, **không kiểm tra xung đột**, không lưu file (xử lý trong thư mục tạm, xóa ngay sau khi xong).

## 1. Xác thực
Mọi request cần header `X-Client-Key: <khóa do NEU-Ally cấp>` (≥ 32 ký tự). Thiếu/sai → `401`.

## 2. Gọi API (1 lời gọi duy nhất)
`POST /API/RagFile`  (multipart/form-data, trường `file`)

Hệ thống **giữ kết nối cho tới khi xử lý xong** (kể cả OCR PDF scan) rồi trả luôn markdown trong response `200`. Đối tác không cần hỏi lại.

| Tham số | Mô tả |
|---|---|
| `file` | `.pdf`, `.docx`, `.txt`, `.md` (UTF-8). Tối đa 100 MB; PDF tối đa 200 trang. `.doc` cũ không hỗ trợ. |
| `?wait=<giây>` (tùy chọn) | Thời gian chờ tối đa của request (mặc định 1800 giây = 30 phút). Hết hạn mà chưa xong → `202` kèm `job_id` (xem mục 3). |

```bash
curl -H "X-Client-Key: $KEY" -F "file=@quyche.pdf" "https://<host>/API/RagFile" -o ketqua.json
```
**Lưu ý phía đối tác:** đặt timeout của HTTP client đủ lớn (≥ 30 phút cho PDF dài). Nếu có reverse proxy/nginx ở giữa cần nâng `proxy_read_timeout` tương ứng.

OCR dùng Qwen3.5-35B-A3B (vLLM, cùng hệ thống chatbot). Thời gian tham khảo (~5–6 giây/trang): PDF 4 trang ≈ 20 giây, 23 trang ≈ 2 phút 14 giây (đo thực tế); 35 trang ≈ 3–4 phút; 100 trang ≈ 10 phút; DOCX/TXT/MD vài giây.

Phản hồi:
- `200` – xong: `{"job_id": "...", "status": "done", "result": {...}}`
- `202` – quá thời gian chờ, vẫn đang xử lý: `{"job_id": "...", "status": "queued|running"}`
- Lỗi: `{"status":"error","error":{"code":"...","message":"..."}}`

### Cách 2: gửi URL file (MinIO của nền tảng) — cùng khung body với `/ask`
`POST /API/RagFile` với `Content-Type: application/json`:
```json
{
  "context": {
    "language": "vi",
    "project": "demo-project",
    "project_id": null,
    "extra_data": {
      "document": [
        {"url": "http://10.2.13.54:9000/portal/user@example.com/xxxx.pdf", "name": "Quy che.pdf"}
      ]
    }
  },
  "model_id": "FILE",
  "prompt": "",
  "user_id": "user@example.com"
}
```
- Hệ thống tự tải file từ `url` rồi xử lý như cách 1. Chỉ tải từ các host MinIO được cấu hình sẵn (không theo redirect); `name` cần có đuôi file (hoặc URL có đuôi).
- Gửi tối đa 5 file một lần: markdown ghép lại, mỗi file ngăn bằng `## Tệp: <tên>` và dòng `---`. File nào lỗi được liệt kê ở `meta.file_errors` (mỗi mục có `name`, `status`, `code`, `message`), các file còn lại vẫn trả bình thường. `meta.processed_files_count` / `failed_files_count` cho số lượng.
- Chỉ khi cả file đều lỗi mới trả lỗi (1 file: mã lỗi của chính file đó; nhiều file: `all_files_failed`).
- `model_id`, `prompt`, `user_id` không ảnh hưởng kết quả (chỉ để khớp khung nền tảng).

## 3. (Dự phòng) Lấy kết quả khi nhận 202
`GET /API/RagFile/<job_id>` (cùng header `X-Client-Key`) → `{"job_id","status": "queued|running|done|error", "result"|"error"}`.
Job giữ 1 giờ; chỉ client tạo job mới xem được. Gọi `POST ...?wait=0` nếu muốn luôn chạy kiểu này.

Khi `status=done`, ngoài `result` còn có các trường cùng khung với các API khác của NEU-Ally: `session_id` (rỗng), `content_markdown` (= `result.markdown`), `meta` (`model`, `response_time_ms`, `loai_van_ban`, `markdown_da_chinh_xac`, `notice`), `attachments` (null). Có thể chỉ đọc `content_markdown`.

## 4. Nội dung `result`
```json
{
  "markdown": "# Quy định ...\n\n## Điều 1. ...",
  "metadata": {"loai_van_ban": "Quy định", "so_hieu": "...", "tieu_de": "...", "ngay_ban_hanh": null, "co_quan_ban_hanh": null, "do_tin_cay": "thap"},
  "markdown_da_chinh_xac": true,
  "notice": "Nội dung do hệ thống tự sinh, chưa qua rà soát của quản trị viên và chưa kiểm tra xung đột.",
  "response_time_ms": 2738
}
```
`Với PDF, markdown có dòng `===== TRANG n =====` đánh dấu từng trang (đúng đầu ra của pipeline).
`markdown_da_chinh_xac`: `true` nếu markdown lấy trực tiếp từ file (DOCX, hoặc TXT/MD đã có header); `false` nếu hệ thống tự đánh header (PDF/OCR, TXT thuần).

## 5. Mã lỗi
| HTTP | `error.code` | Ý nghĩa |
|---|---|---|
| 400 | `missing_file`, `empty_file`, `too_many_files`, `url_not_allowed` | Thiếu/rỗng file, quá số file, địa chỉ URL không được phép |
| 401 | `missing_client_key`, `invalid_client_key` | Khóa thiếu/sai |
| 404 | `not_found`, `disabled` | Không có job / tính năng chưa bật |
| 413 | `too_large`, `too_many_pages` | Quá dung lượng/số trang |
| 502 | `download_failed`, `all_files_failed` | Không tải được file từ URL / không file nào xử lý được |
| 503 | `ocr_unavailable` | Máy chủ OCR tạm ngừng (PDF); thử lại sau |
| 415 | `bad_extension`, `bad_content`, `bad_encoding`, `doc_unsupported` | File không hợp lệ |
| 500 | `processing_failed` | Xử lý thất bại (lỗi nội bộ) |


---

# Hướng dẫn chạy thử (nội bộ)

Không đụng 8018/8019. Chạy app thử riêng (cổng 8961), cần máy chủ OCR + Ollama đang chạy:

```bash
cd ~/chatbot_test
cat > /tmp/run_partner.py <<'EOF'
import sys; sys.path.insert(0, "/home/thaop06/chatbot_test")
from flask import Flask
import partner_md as PM
cfg = {"integration": {"clients": [{"name": "neuai", "key_env": "PK1", "enabled": True}]},
       "partner_markdown": {"enabled": True}}
PM.init(lambda: cfg)
app = Flask(__name__); app.register_blueprint(PM.bp); app.run(port=8961)
EOF
export PK1=$(printf 'k%.0s' $(seq 40))        # khóa thử, ≥ 32 ký tự
.venv/bin/python /tmp/run_partner.py &        # chờ ~10 giây
curl -H "X-Client-Key: $PK1" -F "file=@/đường/dẫn/file.docx" "http://127.0.0.1:8961/API/RagFile"
```
Thử PDF scan: gọi như trên, lệnh sẽ chờ tới khi OCR xong rồi in markdown (thêm `-m 3600` nếu PDF dài). Nếu nhận `503 ocr_unavailable` nghĩa là máy chủ OCR (`OLLAMA_VISION_SERVER` trong `.env`) đang tắt. Dừng server thử: `kill %1`.

Chạy qua API thật (8923): trong `general_config.json` đặt `partner_markdown.enabled=true`, đặt `NEUAI_CLIENT_KEY` (≥ 32 ký tự) trong env khi khởi động 8923, rồi gọi như trên với cổng 8923.

Unit test: `.venv/bin/python -m unittest tests.test_partner_md`
