"""[partner_md] API đối tác: 1 file vào -> markdown cuối của pipeline ra. KHÔNG kiểm tra xung đột, KHÔNG chunk,
KHÔNG ghi vào data/ (mọi thứ trong thư mục tạm, xóa ngay sau khi xong).

    POST /API/RagFile   (header X-Client-Key; multipart: file)
        -> MẶC ĐỊNH ĐỒNG BỘ: giữ kết nối tới khi OCR/xử lý xong rồi trả 200 {job_id, status:"done", result} (hoặc lỗi 4xx/5xx).
           Chờ tối đa `default_wait_s` (mặc định 30 phút); quá hạn -> 202 {job_id, status} (job vẫn chạy tiếp).
           ?wait=<giây> đổi thời gian chờ; ?wait=0 -> trả 202 ngay (chế độ không đồng bộ).
    GET  /API/RagFile/<job_id>  -> {job_id, status: queued|running|done|error, result|error}   (dự phòng khi 202)

Khâu cuối = đúng kết quả bước `generate` của pipeline_pdf.generate_markdown_for_review:
    PDF  : OCR -> gợi ý loai_van_ban -> markup_headers
    DOCX : python-docx đọc trực tiếp (markdown đã chính xác, không đánh header lại)
    TXT/MD: nếu đã có header '#' thì dùng thẳng, ngược lại markup_headers
Cấu hình: general_config.json khóa `partner_markdown` (mặc định TẮT). Xác thực: X-Client-Key như integration_clients.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse

from flask import Blueprint, Response, request

import integration_clients

bp = Blueprint("partner_md", __name__)

ALLOWED_EXT = (".pdf", ".docx", ".txt", ".md")
DEFAULTS = {"enabled": False, "max_mb": 100, "max_pages": 200, "max_workers": 2,
            "job_ttl_s": 3600, "ocr_backend": "qwen35_vllm", "default_wait_s": 1800, "max_wait_s": 3600, "max_docx_unzipped_mb": 100,
            "allowed_url_hosts": ["10.2.13.54:9000"], "max_urls": 5, "download_timeout_s": 120}
NOTICE = "Nội dung do hệ thống tự sinh, chưa qua rà soát của quản trị viên và chưa kiểm tra xung đột."

_get_config = lambda: {}          # noqa: E731  (được init() thay)
_jobs: dict = {}
_lock = threading.Lock()
_pool = None
_pool_workers = 0


def _json(body, status: int = 200) -> Response:
    """JSON giữ nguyên tiếng Việt (không escape \\uXXXX) cho dễ đọc ở Postman/curl; chỉ áp dụng cho endpoint này."""
    return Response(json.dumps(body, ensure_ascii=False), status=status, mimetype="application/json")


def init(get_config_fn):
    global _get_config
    _get_config = get_config_fn


def _cfg() -> dict:
    out = dict(DEFAULTS)
    out.update(((_get_config() or {}).get("partner_markdown")) or {})
    return out


def _executor(workers: int) -> ThreadPoolExecutor:
    global _pool, _pool_workers
    with _lock:
        if _pool is None or workers != _pool_workers:
            _pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="partner_md")
            _pool_workers = workers
        return _pool


class FileRejected(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(code)
        self.code, self.message, self.status = code, message, status


def validate_upload(name: str, data: bytes, cfg: dict) -> str:
    """Trả đuôi file hợp lệ (đã chữ thường) hoặc ném FileRejected. Không tin tên file / Content-Type."""
    ext = os.path.splitext(name or "")[1].lower()
    if ext == ".doc":
        raise FileRejected("doc_unsupported", "Chưa hỗ trợ .doc cũ; hãy lưu thành .docx.", 415)
    if ext not in ALLOWED_EXT:
        raise FileRejected("bad_extension", f"Chỉ nhận {', '.join(ALLOWED_EXT)}.", 415)
    if not data:
        raise FileRejected("empty_file", "File rỗng.")
    if len(data) > int(cfg["max_mb"]) * 1024 * 1024:
        raise FileRejected("too_large", f"File vượt {cfg['max_mb']} MB.", 413)
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise FileRejected("bad_content", "Nội dung không phải PDF.", 415)
    if ext == ".docx" and not data.startswith(b"PK\x03\x04"):
        raise FileRejected("bad_content", "Nội dung không phải DOCX.", 415)
    if ext in (".txt", ".md"):
        if b"\x00" in data[:4096]:
            raise FileRejected("bad_content", "Nội dung không phải văn bản.", 415)
        try:
            data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise FileRejected("bad_encoding", "Văn bản phải mã hóa UTF-8.", 415)
    return ext


def _check_docx_zip(path: str, cfg: dict):
    try:
        with zipfile.ZipFile(path) as z:
            total = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        raise FileRejected("bad_content", "DOCX hỏng.", 415)
    if total > int(cfg["max_docx_unzipped_mb"]) * 1024 * 1024:
        raise FileRejected("too_large", "DOCX giải nén quá lớn.", 413)


def _load_pipeline(cfg: dict):
    """Import pipeline_pdf; lần đầu ép OCR backend theo cfg['ocr_backend'] (mặc định qwen35_vllm = Qwen3.5-35B-A3B qua vLLM 8037,
    giống hệ thống 8019) mà KHÔNG sửa .env. pipeline_pdf đọc OCR_BACKEND lúc import nên chỉ có tác dụng nếu chưa import."""
    if "pipeline_pdf" not in sys.modules and cfg.get("ocr_backend"):
        os.environ["OCR_BACKEND"] = str(cfg["ocr_backend"])
    import pipeline_pdf as P
    return P


def ocr_preflight(P) -> None:
    """Kiểm nhanh (5 giây) máy chủ OCR còn sống trước khi nhận PDF; không thì báo 503 ngay thay vì để đối tác chờ vô hạn."""
    backend = getattr(P, "OCR_BACKEND", "")
    if backend not in ("qwen3_5", "qwen35_vllm"):
        return
    import requests
    try:
        if backend == "qwen3_5":
            ok = requests.get(f"{P.OLLAMA_VISION_SERVER}/api/tags", timeout=5).status_code == 200
        else:
            key = os.getenv("LLM_SECKEY") or os.getenv("OLLAMA_SECKEY", "research")
            ok = requests.get(f"{P.VLLM_OCR_BASE_URL}/models", headers={"x-ollama-seckey": key},
                              timeout=5).status_code == 200
    except Exception:
        ok = False
    if not ok:
        raise FileRejected("ocr_unavailable", "Máy chủ OCR tạm thời không sẵn sàng, vui lòng thử lại sau.", 503)


def file_to_final_markdown(path: str, ext: str, cfg: dict) -> dict:
    """Chạy khâu markdown cuối. Import pipeline muộn (nặng, có side effect tạo thư mục)."""
    P = _load_pipeline(cfg)

    if ext == ".pdf":
        from pdf2image import pdfinfo_from_path
        ocr_preflight(P)
        try:
            pages = int(pdfinfo_from_path(path, poppler_path=P.POPPLER_PATH).get("Pages", 0))
        except Exception:
            raise FileRejected("bad_content", "Không đọc được PDF.", 415)
        if pages > int(cfg["max_pages"]):
            raise FileRejected("too_many_pages", f"PDF {pages} trang, tối đa {cfg['max_pages']}.", 413)
        text, da_chinh_xac = P.ocr_one_pdf(path), False
    elif ext == ".docx":
        _check_docx_zip(path, cfg)
        import pipeline_docx_txt as D
        text, da_chinh_xac = D.convert_to_markdown_text(path), True
    else:
        with open(path, encoding="utf-8-sig") as f:
            text = f.read().replace("\r\n", "\n")
        da_chinh_xac = P._doan_markdown_da_chinh_xac(text)

    meta = P.extract_document_metadata(text[:2000]) or {}
    loai = meta.get("loai_van_ban")
    if loai not in P.LOAI_VAN_BAN_OPTIONS:
        loai = "Khác"
    md = text if da_chinh_xac else P.markup_headers(text, loai)
    return {"markdown": md, "metadata": {**meta, "loai_van_ban": loai}, "markdown_da_chinh_xac": da_chinh_xac}


def _ext_of(name: str, url: str = "") -> str:
    ext = os.path.splitext(name or "")[1].lower()
    return ext if ext in ALLOWED_EXT + (".doc",) else os.path.splitext(urlparse(url).path)[1].lower() or ext


def fetch_url(url: str, name: str, dest_dir: str, idx: int, cfg: dict):
    """Tải 1 file từ URL (MinIO của nền tảng) về thư mục tạm. CHỈ host nằm trong cfg['allowed_url_hosts'] (chống SSRF),
    không theo redirect, giới hạn dung lượng và thời gian. Trả (path, ext)."""
    import requests
    u = urlparse(str(url or ""))
    allowed = {str(h).strip().lower() for h in (cfg.get("allowed_url_hosts") or [])}
    if u.scheme not in ("http", "https") or not u.netloc or u.netloc.lower() not in allowed:
        raise FileRejected("url_not_allowed", "Địa chỉ file không nằm trong danh sách được phép.", 400)
    limit = int(cfg["max_mb"]) * 1024 * 1024
    try:
        r = requests.get(url, stream=True, allow_redirects=False, timeout=(5, int(cfg["download_timeout_s"])))
        if r.status_code != 200:
            raise FileRejected("download_failed", f"Không tải được file (HTTP {r.status_code}).", 502)
        data = b""
        for chunk in r.iter_content(1024 * 1024):
            data += chunk
            if len(data) > limit:
                raise FileRejected("too_large", f"File vượt {cfg['max_mb']} MB.", 413)
    except FileRejected:
        raise
    except Exception:
        raise FileRejected("download_failed", "Không tải được file từ địa chỉ đã cho.", 502)
    ext = validate_upload("x" + _ext_of(name, url), data, cfg)
    path = os.path.join(dest_dir, f"input{idx}{ext}")
    with open(path, "wb") as out:
        out.write(data)
    return path, ext


def _run_job(job_id: str, tmpdir: str, items: list, cfg: dict):
    """items: [{name, path, ext} | {name, url}] — xử lý lần lượt; 1 file lỗi không làm hỏng file khác."""
    with _lock:
        _jobs[job_id]["status"] = "running"
    t0 = time.time()
    done, errors = [], []
    try:
        for i, it in enumerate(items):
            name = it.get("name") or f"file{i + 1}"
            try:
                path, ext = (it["path"], it["ext"]) if "path" in it else fetch_url(it["url"], name, tmpdir, i, cfg)
                res = file_to_final_markdown(path, ext, cfg)
                done.append({"name": name, **res})
            except FileRejected as e:
                errors.append({"name": name, "status": e.status, "code": e.code, "message": e.message})
            except Exception as e:                           # không lộ chi tiết nội bộ cho đối tác
                print(f"[partner_md] job {job_id} file {name!r} lỗi: {e!r}")
                errors.append({"name": name, "status": 500, "code": "processing_failed", "message": "Xử lý file thất bại."})
        if not done:
            e0 = errors[0]
            upd = {"status": "error", "http": e0["status"] if len(errors) == 1 else 502,
                   "error": {"code": e0["code"] if len(errors) == 1 else "all_files_failed",
                             "message": e0["message"] if len(errors) == 1 else "Không xử lý được file nào.",
                             "file_errors": errors}}
        else:
            if len(done) == 1:
                res = {k: v for k, v in done[0].items() if k != "name"}
            else:
                res = {"markdown": "\n\n---\n\n".join(f"## Tệp: {d['name']}\n\n{d['markdown']}" for d in done),
                       "metadata": done[0]["metadata"],
                       "markdown_da_chinh_xac": all(d["markdown_da_chinh_xac"] for d in done),
                       "files": done}
            res.update({"notice": NOTICE, "response_time_ms": int((time.time() - t0) * 1000),
                        "processed_files_count": len(done), "failed_files_count": len(errors),
                        "file_errors": errors})
            upd = {"status": "done", "result": res}
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)
    with _lock:
        _jobs[job_id].update(upd, finished=time.time())


def _purge(ttl: int):
    now = time.time()
    with _lock:
        for k in [k for k, j in _jobs.items() if now - j.get("created", now) > ttl]:
            _jobs.pop(k, None)


def _auth():
    cfg = _get_config()
    try:
        client = integration_clients.client_from_headers(request.headers, cfg)
    except integration_clients.ClientError as e:
        return None, (_json({"status": "error", "error": {"code": e.code, "message": e.message}}), e.status)
    if client is None:
        return None, (_json({"status": "error", "error": {"code": "missing_client_key",
                                                              "message": "Thiếu header X-Client-Key."}}), 401)
    return client, None


def _err(code, msg, status):
    return _json({"status": "error", "error": {"code": code, "message": msg}}), status


def _items_from_json(cfg: dict):
    """Chế độ URL (cùng khung body với /ask của nền tảng): {"context": {"extra_data": {"document": [{"url","name"}]}}, ...}"""
    body = request.get_json(silent=True)
    docs = (((body or {}).get("context") or {}).get("extra_data") or {}).get("document") if isinstance(body, dict) else None
    if not isinstance(docs, list) or not docs:
        raise FileRejected("missing_file", "Thiếu context.extra_data.document (danh sách {url, name}).", 400)
    if len(docs) > int(cfg["max_urls"]):
        raise FileRejected("too_many_files", f"Tối đa {cfg['max_urls']} file mỗi lần.", 400)
    items = []
    for d in docs:
        if not isinstance(d, dict) or not d.get("url"):
            raise FileRejected("missing_file", "Mỗi tài liệu cần có 'url'.", 400)
        items.append({"url": str(d["url"]), "name": str(d.get("name") or "")[:200]})
    return items


@bp.route("/API/RagFile", methods=["POST"])
def submit():
    cfg = _cfg()
    if not cfg["enabled"]:
        return _err("disabled", "Tính năng chưa được bật.", 404)
    client, bad = _auth()
    if bad:
        return bad
    limit = int(cfg["max_mb"]) * 1024 * 1024
    tmpdir = None
    try:
        if request.is_json:                                   # chế độ URL (MinIO của nền tảng)
            items = _items_from_json(cfg)
        else:                                                 # chế độ gửi trực tiếp (multipart)
            if request.content_length and request.content_length > limit + 64 * 1024:
                return _err("too_large", f"File vượt {cfg['max_mb']} MB.", 413)
            f = request.files.get("file")
            if f is None:
                return _err("missing_file", "Thiếu trường multipart 'file' (hoặc body JSON có context.extra_data.document).", 400)
            data = f.read(limit + 1)
            ext = validate_upload(f.filename, data, cfg)
            tmpdir = tempfile.mkdtemp(prefix="partner_md_")
            path = os.path.join(tmpdir, "input" + ext)        # tên cố định, không dùng tên của đối tác
            with open(path, "wb") as out:
                out.write(data)
            items = [{"name": os.path.basename(f.filename or ""), "path": path, "ext": ext}]
    except FileRejected as e:
        return _err(e.code, e.message, e.status)

    _purge(int(cfg["job_ttl_s"]))
    job_id = uuid.uuid4().hex
    tmpdir = tmpdir or tempfile.mkdtemp(prefix="partner_md_")
    with _lock:
        _jobs[job_id] = {"status": "queued", "created": time.time(), "client": client.get("name")}
    fut = _executor(int(cfg["max_workers"])).submit(_run_job, job_id, tmpdir, items, cfg)

    try:
        wait = float(request.args.get("wait", cfg["default_wait_s"]))
    except ValueError:
        wait = float(cfg["default_wait_s"])
    wait = min(max(wait, 0), float(cfg["max_wait_s"]))
    if wait:
        try:
            fut.result(timeout=wait)
        except Exception:
            pass
    body, _ = _job_view(job_id)
    if body["status"] == "done":
        return _json(body), 200
    if body["status"] == "error":
        with _lock:
            http = _jobs[job_id].get("http", 500)
        return _json(body), http
    return _json(body), 202


def _job_view(job_id: str):
    with _lock:
        j = _jobs.get(job_id)
        if not j:
            return None, 404
        out = {"job_id": job_id, "status": j["status"]}
        for k in ("result", "error"):
            if k in j:
                out[k] = j[k]
        if j["status"] == "done":                       # cùng khung với response của /ask để bên thầy đọc quen
            r = j["result"]
            out.update({"session_id": "", "content_markdown": r["markdown"],
                        "meta": {"model": "FILE_MARKDOWN", "response_time_ms": r.get("response_time_ms"),
                                 "loai_van_ban": (r.get("metadata") or {}).get("loai_van_ban"),
                                 "markdown_da_chinh_xac": r.get("markdown_da_chinh_xac"),
                                 "processed_files_count": r.get("processed_files_count"),
                                 "failed_files_count": r.get("failed_files_count"),
                                 "file_errors": r.get("file_errors") or [],
                                 "notice": r.get("notice")},
                        "attachments": None})
    return out, 200


@bp.route("/API/RagFile/<job_id>", methods=["GET"])
def fetch(job_id):
    cfg = _cfg()
    if not cfg["enabled"]:
        return _err("disabled", "Tính năng chưa được bật.", 404)
    client, bad = _auth()
    if bad:
        return bad
    with _lock:
        j = _jobs.get(job_id)
        owner = j.get("client") if j else None
    if not j or owner != client.get("name"):                  # job của client khác -> coi như không tồn tại
        return _err("not_found", "Không có job này (hoặc đã hết hạn).", 404)
    body, _ = _job_view(job_id)
    return _json(body)
