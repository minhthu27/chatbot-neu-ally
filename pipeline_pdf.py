"""
Pipeline OCR -> Markdown -> Chunk cho corpus văn bản hành chính.

4 lệnh con (ocr, prepare, generate, finalize), mỗi lệnh hỗ trợ cả batch
(không tham số) và 1 file (có tham số):
    python pipeline_pdf.py ocr                               # OCR batch toàn bộ thư mục PDF
    python pipeline_pdf.py ocr <duong_dan.pdf>                # OCR đúng 1 file PDF
    python pipeline_pdf.py prepare                            # gợi ý metadata batch
    python pipeline_pdf.py prepare <duong_dan.txt>            # gợi ý metadata cho 1 file -> _review.json
    python pipeline_pdf.py generate                           # sinh markdown batch (sau khi xác nhận loai_van_ban)
    python pipeline_pdf.py generate <duong_dan_review.json>   # sinh markdown cho 1 file
    python pipeline_pdf.py finalize                           # chunk batch toàn bộ file đã có markdown
    python pipeline_pdf.py finalize <duong_dan_review.json>   # chunk 1 file

File này CHỈ xử lý PDF. Xử lý .docx/.doc/.txt nằm ở file riêng
'pipeline_docx_txt.py' - dùng chung prepare/generate/finalize ở đây, vì cả
2 nguồn đều ghi kết quả vào cùng 1 thư mục .txt.

THỨ TỰ XỬ LÝ: OCR -> gợi ý loại văn bản -> USER XÁC NHẬN loại -> SINH markdown
hoàn chỉnh theo loại đã xác nhận -> USER RÀ SOÁT markdown (sửa trực tiếp nếu
cần) -> Save (finalize) -> chunk.

    1. ocr       : OCR -> .txt
    2. prepare   : .txt -> gợi ý metadata (loai_van_ban...) trong _review.json
       ---> USER MỞ FILE, XÁC NHẬN/SỬA 'metadata_xac_nhan.loai_van_ban' <---
    3. generate  : dùng loai_van_ban ĐÃ XÁC NHẬN -> sinh markdown hoàn chỉnh
       ---> USER MỞ FILE, RÀ SOÁT/SỬA TRỰC TIẾP markdown <---
    4. finalize  : dùng markdown đã rà soát -> chunk cuối cùng

QUAN TRỌNG: chạy lại 'generate' trên 1 file ĐÃ có markdown sẽ GHI ĐÈ, MẤT
mọi sửa tay trước đó - chỉ chạy 'generate' TRƯỚC KHI bắt đầu sửa tay markdown.

KIẾN TRÚC CHÍNH:
1. OCR có 2 phương án, chọn qua biến OCR_BACKEND trong .env (KHÔNG đổi cú
   pháp lệnh CLI, chỉ đổi cách xử lý bên trong 'ocr'):
   - OCR_BACKEND=qwen3_5 (mặc định) - Qwen3.5:4b vision self-host qua Ollama
     (server riêng OLLAMA_VISION_SERVER, KHÁC server Ollama text của RAG).
     MIỄN PHÍ, không gửi dữ liệu ra ngoài, tự đánh dấu markdown header
     (#, ##, ###) dựa trên độ quan trọng thị giác. Đã test QĐ-713.pdf 8 trang
     (có bảng phụ lục + chữ viết tay): đúng 12/12 trường mấu chốt, ~6.2s/trang.
   - OCR_BACKEND=tesseract - Tesseract (tự host, MIỄN PHÍ). Đọc SAI số hiệu/
     ngày viết tay, KHÔNG giữ cấu trúc bảng, KHÔNG tự đánh header - cần admin
     soát tay kỹ hơn ở 'prepare'.
2. Nếu OCR đã có header thật (qwen3_5) -> dùng thẳng. Regex theo loai_van_ban
   là lưới an toàn CHO MỌI trường hợp (kể cả OCR bằng prompt cũ, hoặc backend
   tesseract không tự đánh header).
3. Chunk theo header + xử lý bảng riêng (không cắt ngang, 1 dòng dữ liệu/chunk
   để tăng độ chính xác truy vấn).

Cài đặt:
    pip install requests pdf2image langchain-text-splitters pytesseract
    # requests CHỈ cần nếu dùng OCR_BACKEND=qwen3_5 (mặc định) - gọi Ollama
    # vision API. KHÔNG cần cài binary hệ thống nào.
    # pytesseract CHỈ cần nếu dùng OCR_BACKEND=tesseract - còn cần cài
    # binary hệ thống (không cài qua pip được):
    #   Ubuntu/Debian: sudo apt install tesseract-ocr tesseract-ocr-vie

Server Ollama vision (KHÁC server 8037):
    OLLAMA_VISION_SERVER=http://10.2.13.58:11434
    OLLAMA_VISION_MODEL=qwen3.5:4b
"""

import os
import re
import sys
import json
import time
import base64
import tempfile                              
from io import BytesIO
from pathlib import Path
from typing import Optional
from pdf2image import convert_from_path
from dotenv import load_dotenv
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage
from PIL import Image

load_dotenv()

# ============================================================
# [FIX C1] ATOMIC WRITE — ghi file an toàn, không bao giờ để
# file production ở trạng thái nửa vời khi process crash giữa chừng.
#
# VẤN ĐỀ TRƯỚC ĐÂY: open(path, "w").write(content) ghi TRỰC TIẾP vào file
# đích. Nếu process bị kill giữa chừng (OOM, disk full, admin Ctrl+C,
# Ollama crash) → file .md / chunks.json bị ghi dở dang, content mất một
# phần, production dùng bản hỏng mà không ai biết.
#
# CÁCH LÀM MỚI: ghi vào file .tmp cùng thư mục → fsync → validate đọc lại
# được và có nội dung → os.replace() atomic (POSIX rename guarantee). Nếu
# bất kỳ bước nào fail → xóa .tmp, file gốc KHÔNG bị đụng.
# ============================================================

def _atomic_write_text(path: str, content: str):
    """Ghi text ATOMICALLY. File production KHÔNG bị đụng nếu crash giữa chừng."""
    path = str(path)
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)

    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp_",
                                suffix=os.path.basename(path) + ".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())            # buộc OS flush ra đĩa TRƯỚC rename
        # Validate: đọc lại được + có nội dung
        with open(tmp, encoding="utf-8") as f:
            if not f.read().strip():
                raise ValueError(f"Nội dung ghi ra rỗng, hủy ghi: {path}")
        os.replace(tmp, path)               # atomic trên cùng filesystem
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _atomic_write_json(path: str, data):
    """Atomic write cho JSON - validate parse được trước khi rename."""
    path = str(path)
    folder = os.path.dirname(path) or "."
    os.makedirs(folder, exist_ok=True)

    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".tmp_",
                                suffix=os.path.basename(path) + ".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        # Validate: parse lại được
        with open(tmp, encoding="utf-8") as f:
            json.load(f)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise

# ============================================================
# LỰA CHỌN BACKEND OCR — self-host hoàn toàn (không gửi dữ liệu ra ngoài,
# không tốn phí). Đổi qua biến OCR_BACKEND trong .env.
#   OCR_BACKEND=qwen3_5   (mặc định) — Qwen3.5:4b vision qua Ollama self-host
#                          (server riêng, xem OLLAMA_VISION_SERVER). Đã test
#                          QĐ-713.pdf 8 trang: đúng 12/12 trường mấu chốt,
#                          ~6.2s/trang. Tự đánh dấu markdown header giống
#                          qwen3_5 cũ (qua prompt OCR_PROMPT).
#   OCR_BACKEND=tesseract — Tesseract (tự host, MIỄN PHÍ). Đọc SAI số hiệu/
#                          ngày viết tay, KHÔNG giữ cấu trúc bảng, KHÔNG tự
#                          đánh header. Cần admin soát kỹ hơn ở 'prepare'.
# ============================================================
OCR_BACKEND = os.getenv("OCR_BACKEND", "qwen3_5").strip().lower()
if OCR_BACKEND not in ("qwen3_5", "qwen35_vllm", "tesseract"):
    raise ValueError(f"OCR_BACKEND='{OCR_BACKEND}' không hợp lệ trong .env - chỉ nhận "
                      f"'qwen3_5' (mặc định, self-host qua Ollama vision), "
                      f"'qwen35_vllm' (qwen3.5-35b-a3b-int4 qua vLLM 8037) hoặc "
                      f"'tesseract' (self-host, soát tay kỹ hơn).")

if OCR_BACKEND in ("qwen3_5", "qwen35_vllm"):
    import requests
    # Server Ollama VISION — KHÁC server Ollama text ở 8037 (chỉ có model text
    # như qwen2.5:14b-instruct-ctx16k). Server 11434 chạy các model có vision.
    OLLAMA_VISION_SERVER = os.getenv("OLLAMA_VISION_SERVER", "http://10.2.13.58:11434")
    OLLAMA_VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "qwen3.5:4b")
    OLLAMA_VISION_TIMEOUT = int(os.getenv("OLLAMA_VISION_TIMEOUT", "180"))
    OLLAMA_VISION_NUM_PREDICT = int(os.getenv("OLLAMA_VISION_NUM_PREDICT", "4000"))
    # Resize ảnh trước khi gửi — giảm vision context, tránh model bị cắt output
    # ở các trang nhiều bảng (đã kiểm chứng QĐ-713 trang 30: 1915 ký tự vs 65).
    OLLAMA_VISION_MAX_DIM = int(os.getenv("OLLAMA_VISION_MAX_DIM", "1600"))
    # num_ctx phải ≥ vision_token + num_predict. Với MAX_DIM=1600: ~1500+4000=5500
    # → 8192 đủ. Nếu nâng MAX_DIM lên 2200-2400 (đọc bảng phụ lục nét hơn):
    # vision token ~3000 → cần num_ctx ≥ 8192, nên set 12288 hoặc 16384.
    OLLAMA_VISION_NUM_CTX = int(os.getenv("OLLAMA_VISION_NUM_CTX", "8192"))   
    # [OCR35] qwen35_vllm: cùng máy chủ/khóa với chat của api8018 (llm_factory: LLM_BASE_URL, LLM_SECKEY)
    VLLM_OCR_BASE_URL = os.getenv("LLM_BASE_URL", "http://10.2.13.58:8037/vllm/v1").rstrip("/")
    VLLM_OCR_MODEL = os.getenv("VLLM_OCR_MODEL") or os.getenv("LLM_CHAT_MODEL") or "qwen3.5-35b-a3b-int4"
    VLLM_OCR_TIMEOUT = int(os.getenv("VLLM_OCR_TIMEOUT", "240"))
    VLLM_OCR_MAX_TOKENS = int(os.getenv("VLLM_OCR_MAX_TOKENS", "4000"))
    pytesseract = None    
    TESSERACT_LANG = None
    
else:
    import pytesseract
    _env_tesseract_cmd = os.getenv("TESSERACT_CMD", "").strip()
    if _env_tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = _env_tesseract_cmd
    TESSERACT_LANG = os.getenv("TESSERACT_LANG", "vie")
    requests = None
# Client Ollama riêng cho bước gợi ý metadata — KHÔNG dùng chung với vision
# client vì 2 API khác nhau. format="json" buộc Ollama chỉ trả JSON hợp lệ.


# ============================================================
# CẤU HÌNH (chỉnh lại cho đúng máy bạn)
# ============================================================

# ============================================================
# CẤU HÌNH POPPLER — auto-detect theo OS.
#   1. POPPLER_PATH trong .env (nếu set + tồn tại)
#   2. Windows mặc định: D:\poppler\poppler-26.02.0\Library\bin
#   3. None → để pdf2image tự tìm trong PATH hệ thống (Linux: apt install poppler-utils)
# ============================================================
_env_poppler = os.getenv("POPPLER_PATH", "").strip()
_win_poppler = r"D:\poppler\poppler-26.02.0\Library\bin"
if _env_poppler and Path(_env_poppler).exists():
    POPPLER_PATH = _env_poppler
elif Path(_win_poppler).exists():
    POPPLER_PATH = _win_poppler
else:
    POPPLER_PATH = None
    
BASE = Path(__file__).resolve().parent
input_pdf_folder = str(BASE / "data" / "raw" / "pdf")   # 24 file PDF gốc
output_txt_folder = str(BASE / "data" / "processed" / "txt")
output_md_folder = str(BASE / "data" / "processed" / "markdown")
output_chunk_folder = str(BASE / "data" / "processed" / "chunks")
log_path = str(BASE / "data" / "processed" / "ocr_batch_log.json")

OLLAMA_SERVER = os.getenv("OLLAMA_SERVER", "http://10.2.13.58:8037/ollama")
OLLAMA_SECKEY = os.getenv("OLLAMA_SECKEY", "research")
OLLAMA_CLIENT_KWARGS = {"headers": {"x-ollama-seckey": OLLAMA_SECKEY}}
METADATA_MODEL = os.getenv("METADATA_MODEL", "qwen2.5:14b-instruct-ctx16k")
# [L0-MODEL-SWITCH 07/10] Ollama qwen2.5:14b-instruct-ctx16k mất trên 10.2.13.58 → chuyển vLLM qwen3.5.
# Để quay lại model cũ: LLM_BACKEND=ollama (+ METADATA_MODEL cũ) trong .env — llm_factory tạo đúng
# client dưới đây (xem docs/MEM_doi_model_LLM.md).
# metadata_llm = ChatOllama(
#     model=METADATA_MODEL,
#     temperature=0,
#     base_url=OLLAMA_SERVER,
#     format="json",
#     client_kwargs=OLLAMA_CLIENT_KWARGS,
# )
import llm_factory  # [L0-MODEL-SWITCH 07/10]
metadata_llm = llm_factory.make_chat("metadata")

# DPI mặc định 300 (đủ nét cho văn bản hành chính). Có thể override qua
# OCR_DPI trong .env nếu muốn giảm xuống 200 cho PDF scan nhẹ hơn.
# Ảnh gửi API dùng JPEG q=85 (thay vì PNG) để giảm ~10x dung lượng request.
DPI = int(os.getenv("OCR_DPI", "300"))
JPEG_QUALITY = int(os.getenv("OCR_JPEG_QUALITY", "85"))

MAX_CHARS_PER_PAGE_WARNING = 15000  # cảnh báo runaway generation (từng gặp 1 trang ra 4 triệu ký tự)
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
TABLE_MAX_ROWS_PER_CHUNK = 1  # mỗi chunk = tiêu đề cột + ĐÚNG 1 dòng dữ liệu (có căn cứ nghiên cứu)

for folder in (output_txt_folder, output_md_folder, output_chunk_folder):
    os.makedirs(folder, exist_ok=True)

LOAI_VAN_BAN_OPTIONS = [
    "Quyết định",
    "Quy chế",
    "Quy định",
    "Quy trình",
    "Nội quy",
    "Thông báo",
    "Hướng dẫn sử dụng",
    "Công văn",
    "Kế hoạch",
    "Giới thiệu",
    "Hỏi đáp",
    "Tài liệu giới thiệu / tuyển sinh",
    "Khác",
]

OCR_PROMPT = """Trích xuất toàn bộ văn bản trong ảnh này thành markdown có cấu trúc, giữ nguyên xuống dòng và định dạng gốc.

QUY TẮC ĐÁNH DẤU HEADER (áp dụng cho MỌI loại văn bản, không cần biết trước đây là loại gì):
- Đánh giá dựa trên ĐỘ QUAN TRỌNG THỊ GIÁC bạn nhìn thấy trong ảnh: cỡ chữ lớn hơn, in đậm, in hoa, căn giữa, có khoảng cách tách biệt với đoạn văn xung quanh - đó là dấu hiệu của 1 header, bất kể nó là "Điều", "Chương", tên ngành học, mục La Mã, hay tiêu đề mục trong brochure.
- '#' cho tiêu đề/mục LỚN NHẤT của trang (thường xuất hiện 1 lần đầu văn bản hoặc là ranh giới phần lớn, vd tên Chương, PHỤ LỤC, tên Trường/Khoa trong danh mục ngành).
- '##' cho mục con cấp 2 (vd Điều, mục La Mã I/II/III, tên 1 ngành/chương trình đào tạo cụ thể trong danh mục).
- '###' cho mục con cấp 3 nếu có phân cấp sâu hơn (vd mục số thập phân 1.1/2.3, tên 1 môn học cụ thể trong chương trình đào tạo).
- KHÔNG đánh header cho các dòng liệt kê/gạch đầu dòng thông thường bên trong 1 mục - chỉ đánh header cho các dòng thực sự đóng vai trò ranh giới/tiêu đề của 1 phần nội dung mới.
- Nếu 1 trang không có header rõ ràng nào (vd trang bìa, trang toàn bảng), không cần ép phải có header.

QUY TẮC BẢNG BIỂU:
- Giữ cấu trúc bảng bằng markdown (| ô | ô |) CHỈ áp dụng cho bảng dữ liệu thật (có hàng/cột rõ ràng, ô chứa dữ liệu).
- Nếu 1 bảng bị ngắt ngang do hết trang và tiếp tục ở ảnh/trang sau, hãy LẶP LẠI đúng dòng tiêu đề cột khi bắt đầu OCR ảnh đó, để bảng ở mỗi trang tự đủ nghĩa.

QUY TẮC SƠ ĐỒ/FLOWCHART (quan trọng - KHÔNG ép vào bảng):
- Nếu ảnh là sơ đồ khối/flowchart (các ô hình chữ nhật nối bằng mũi tên mô tả quy trình, không phải bảng dữ liệu), KHÔNG cố diễn đạt thành bảng markdown.
- Thay vào đó, mô tả bằng danh sách các bước tuần tự theo đúng thứ tự mũi tên chỉ dẫn, ví dụ:
  "Bước 1: [nội dung ô 1] -> Bước 2: [nội dung ô 2] -> Bước 3: [nội dung ô 3]"
  Nếu có rẽ nhánh (2 mũi tên từ 1 ô), mô tả rõ điều kiện rẽ nhánh, ví dụ:
  "Nếu [điều kiện A]: -> [bước tiếp theo A]. Nếu [điều kiện B]: -> [bước tiếp theo B]."

Chỉ trả về văn bản gốc đã đánh dấu markdown, không thêm giải thích hay bình luận.

QUY TẮC CHÉP CHÍNH XÁC (ưu tiên cao hơn các quy tắc trên nếu mâu thuẫn):
- Chép ĐÚNG từng ký tự nhìn thấy trong ảnh. KHÔNG tự sửa chính tả, KHÔNG đoán theo ngữ cảnh, KHÔNG thêm hoặc bớt dấu tiếng Việt.
- Nếu gặp chuỗi viết liền không dấu (kiểu camelCase/snake_case, vd tenLoaiThuChi, soDinhDanhCaNhan): chép NGUYÊN VĂN — không thêm dấu, không chèn khoảng trắng vào giữa.
- Bảng CHỈ xuất bằng markdown (| ô | ô |). TUYỆT ĐỐI KHÔNG dùng LaTeX (\\begin{tabular}, \\hline, \\textbf{...}), KHÔNG dùng HTML (<table>, <tr>, <!-- -->).
- Mỗi hàng bảng nằm trên MỘT dòng duy nhất; ô có nhiều dòng chữ thì nối bằng dấu cách."""

METADATA_SCHEMA_PROMPT = """Bạn là trợ lý trích xuất metadata cho văn bản hành chính/pháp lý tiếng Việt.
Đọc đoạn văn bản dưới đây (thường lấy từ 1-2 trang đầu, nơi chứa quốc hiệu và trích yếu) và trả về CHÍNH XÁC 1 JSON object với các trường sau:

{
  "loai_van_ban": "Quyết định" | "Quy chế" | "Quy định" | "Quy trình" | "Nội quy" | "Thông báo" | "Hướng dẫn sử dụng" | "Công văn" | "Kế hoạch" | "Giới thiệu" | "Hỏi đáp" | "Tài liệu giới thiệu / tuyển sinh" | "Khác",
  "tieu_de": string,
  "so_hieu": string | null,
  "ngay_ban_hanh": string | null,
  "co_quan_ban_hanh": string | null,
  "do_tin_cay": "cao" | "thap"
}

QUAN TRỌNG:
- loai_van_ban PHẢI là 1 trong các giá trị chuẩn liệt kê trên.
- Chỉ trả về JSON, không thêm giải thích.
- Nếu không chắc chắn 1 trường nào đó, trả về null cho trường đó thay vì bịa.
- ngay_ban_hanh phải là ngày *ban hành* của chính văn bản này, không phải ngày của văn bản trích dẫn/căn cứ bên trong.
"""


# ============================================================
# BƯỚC 1 — OCR (batch folder hoặc 1 file)
# ============================================================

def image_to_base64_pure(image):
    """Encode ảnh sang JPEG base64 THUẦN — KHÔNG có prefix 'data:image/jpeg;base64,'.
    Ollama vision API (qwen3.5:4b) nhận base64 thô trong field "images",
    KHÔNG chấp nhận data URL (sẽ báo lỗi 400).

    [FIX 2026-09-27] Resize ảnh xuống max cạnh OLLAMA_VISION_MAX_DIM (mặc
    định 1600px) TRƯỚC khi encode. Lý do: nếu gửi thẳng ảnh 300 DPI
    (~2480×3508px, ~0.7MB JPEG), vision context bị ngốn quá nhiều → model
    chỉ còn ít token để sinh output → với trang có bảng nhiều cột (như
    trang 30 QĐ-713) output bị cắt còn vài chục ký tự. Đã kiểm chứng: cùng
    model qwen3.5:4b, ảnh resize 1600px cho ~1915 ký tự trang 6, ảnh gốc
    300 DPI chỉ ra 65 ký tự."""
    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    w, h = image.size
    if max(w, h) > OLLAMA_VISION_MAX_DIM:
        scale = OLLAMA_VISION_MAX_DIM / max(w, h)
        new_size = (int(w * scale), int(h * scale))
        image = image.resize(new_size, Image.LANCZOS)
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    size_mb = len(buf.getvalue()) / 1024 / 1024
    b64 = base64.b64encode(buf.getvalue()).decode("utf-8")
    return b64, size_mb


def strip_code_fence(text: str) -> str:
    """Lột bỏ dấu ```markdown (hoặc ```) mở/đóng thừa mà model đôi khi tự ý bọc
    quanh toàn bộ nội dung trả về - phát hiện thực tế xảy ra ở ~2/3 số trang
    của 1 văn bản, gây nhiễu nội dung chunk nếu không lột bỏ."""
    text = text.strip()
    text = re.sub(r"^```(?:markdown)?\s*\n?", "", text)
    text = re.sub(r"\n?```\s*$", "", text)
    return text



_BAD_OUTPUT_PATTERNS = (
    r"\\begin\{tabular\}", r"\\hline", r"\\textbf\{",
    r"<!--", r"<table", r"<tr>",
)

def is_bad_output(text: str) -> bool:
    """True nếu output chứa LaTeX/HTML — model 4B hay trôi về 2 dạng này khi
    gặp bảng phức tạp. Chỉ để QUYẾT ĐỊNH RETRY — KHÔNG sửa nội dung text."""
    return any(re.search(p, text) for p in _BAD_OUTPUT_PATTERNS)

def looks_like_repetition(text: str, do_dai_bat_thuong: int = 6000) -> bool:
    """Phát hiện lỗi lặp vô hạn - CHỈ coi là garbage thật khi ĐỒNG THỜI thỏa 2
    điều kiện: (1) có cụm ký tự lặp lại nhiều lần, VÀ (2) độ dài output PHÌNH
    TO BẤT THƯỜNG (vd trang 38 từng gặp phình tới 66.164 ký tự).

    Lý do bắt buộc cả 2 điều kiện: chỉ dựa vào (1) từng gây CHẶN NHẦM (false
    positive) với biểu mẫu hành chính thật có cấu trúc lặp hợp lệ (vd nhiều
    dòng 'Họ và tên: .......................' điền chỗ trống, checkbox lặp lại
    theo từng tiêu chí) - nhưng các trang đó có độ dài BÌNH THƯỜNG (1-3 nghìn
    ký tự), không hề phình to như garbage thật. Yêu cầu thêm điều kiện (2) để
    phân biệt 2 trường hợp mà không cần liệt kê hết mọi ký tự có thể gây lặp
    hợp lệ (dấu chấm, gạch dưới, checkbox...)."""
    if len(text) <= do_dai_bat_thuong:
        return False

    compact = re.sub(r"\s+", "", text)
    if re.search(r"(.{8,40}?)\1{15,}", compact):
        return True
    if re.search(r"(.{2,7}?)\1{25,}", compact):
        return True
    return False


def ocr_page_qwen35(image, max_retries: int = 2):
    """OCR 1 trang bằng Qwen3.5:4b qua Ollama vision self-host — MIỄN PHÍ,
    không gửi dữ liệu ra ngoài, không bịa số liệu (đã kiểm chứng QĐ-713).

    Chiến lược retry:
    - Lỗi network/timeout → retry NGAY (không tăng penalty).
    - Text rỗng (thường do thinking mode bị cắt giữa chừng) → retry.
    - Phát hiện lặp/bị cắt → retry (giới hạn 2 lần thử).
    """
    for attempt in range(max_retries + 1):
        try:
            b64, size_mb = image_to_base64_pure(image)
            payload = {
                "model": OLLAMA_VISION_MODEL,
                "prompt": OCR_PROMPT,
                "images": [b64],              # Ollama nhận base64 THUẦN, không prefix
                "stream": False,
                "think": False,                # tắt thinking mode (quan trọng cho qwen3.5)
                "options": {
                    "temperature": 0,
                    "num_predict": OLLAMA_VISION_NUM_PREDICT,
                    "num_ctx": OLLAMA_VISION_NUM_CTX,       

                },
            }
            t0 = time.time()
            r = requests.post(
                f"{OLLAMA_VISION_SERVER}/api/generate",
                json=payload,
                timeout=OLLAMA_VISION_TIMEOUT,
            )
            # Ollama bản cũ không hỗ trợ field "think" → 400, retry không có "think".
            if r.status_code == 400 and "think" in r.text.lower():
                payload.pop("think", None)
                r = requests.post(
                    f"{OLLAMA_VISION_SERVER}/api/generate",
                    json=payload,
                    timeout=OLLAMA_VISION_TIMEOUT,
                )

            if r.status_code != 200:
                print(f"    ✗ Attempt {attempt+1}: HTTP {r.status_code} — {r.text[:200]}")
                if attempt < max_retries:
                    time.sleep(2)
                    continue
                return (f"[CẢNH BÁO TỰ ĐỘNG: Lỗi API OCR (Ollama) sau {max_retries+1} lần thử. "
                        f"HTTP {r.status_code}. Kiểm tra Ollama vision server "
                        f"({OLLAMA_VISION_SERVER}) và model '{OLLAMA_VISION_MODEL}'. "
                        f"CẦN SOÁT TAY ẢNH GỐC.]")

            data = r.json()
            text = strip_code_fence((data.get("response") or "").strip())
            el = time.time() - t0
            print(f"    → Attempt {attempt+1}: ảnh {size_mb:.1f}MB, nhận {len(text)} ký tự, "
                  f"{el:.1f}s")

        except requests.exceptions.Timeout:
            print(f"    ✗ Attempt {attempt+1}: TIMEOUT sau {OLLAMA_VISION_TIMEOUT}s")
            if attempt < max_retries:
                time.sleep(2)
                continue
            return (f"[CẢNH BÁO TỰ ĐỘNG: Timeout OCR sau {max_retries+1} lần thử. "
                    f"Kiểm tra Ollama vision server ({OLLAMA_VISION_SERVER}) còn "
                    f"chạy không. CẦN SOÁT TAY ẢNH GỐC.]")

        except Exception as e:
            print(f"    ✗ Attempt {attempt+1}: LỖI — {type(e).__name__}: {e}")
            if attempt < max_retries:
                time.sleep(2)
                continue
            return (f"[CẢNH BÁO TỰ ĐỘNG: Lỗi OCR (Ollama) sau {max_retries+1} lần thử. "
                    f"Chi tiết: {type(e).__name__}: {str(e)[:300]}. "
                    f"CẦN SOÁT TAY ẢNH GỐC.]")

        # Text rỗng → retry (đôi khi do thinking mode bật lúc đầu)
        if not text.strip():
            print(f"    ✗ Attempt {attempt+1}: model trả về RỖNG")
            if attempt < max_retries:
                time.sleep(1)
                continue
            return (f"[CẢNH BÁO TỰ ĐỘNG: Model trả về RỖNG sau {max_retries+1} lần thử. "
                    f"CẦN SOÁT TAY ẢNH GỐC.]")

        # Phát hiện lặp vô hạn
        if looks_like_repetition(text):
            print(f"    ⚠ Attempt {attempt+1}: NGHI LẶP (len={len(text)}) — thử lại")
            if attempt < max_retries:
                time.sleep(1)
                continue

        # Retry nếu model trôi về LaTeX/HTML (vi phạm quy tắc trong OCR_PROMPT).
        # Hết lượt retry vẫn bad → VẪN TRẢ VỀ (thà có nội dung còn hơn chặn cả trang).
        if is_bad_output(text):
            print(f"    ⚠ Attempt {attempt+1}: output chứa LaTeX/HTML — thử lại")
            if attempt < max_retries:
                time.sleep(1)
                continue

        return text

    return (f"[CẢNH BÁO TỰ ĐỘNG: Không OCR được sau {max_retries + 1} lần thử. "
            f"CẦN KIỂM TRA TAY LẠI ẢNH GỐC.]")

def ocr_page_tesseract(image) -> str:
    """
    OCR 1 trang bằng Tesseract (Option 2 - tự host, MIỄN PHÍ, không gửi dữ
    liệu ra ngoài). KHÔNG dùng LLM nên KHÔNG có rủi ro bịa nội dung - nhưng
    (đã kiểm chứng qua test thực tế so sánh phương án OCR trên chính văn
    bản có số hiệu viết tay + bảng phụ lục) có 3 đánh đổi RÕ RÀNG:
      1. ĐỌC SAI số hiệu/ngày tháng VIẾT TAY (vd '713' -> '+44'/'743') -
         BẮT BUỘC admin xác nhận thủ công phần này ở bước 'prepare' (đã có
         sẵn quy trình, giờ trở thành bước kiểm tra bắt buộc, không còn là
         chỉnh sửa vặt).
      2. KHÔNG giữ đúng cấu trúc bảng dữ liệu phức tạp (thứ tự cột có thể
         sai, nhiều lỗi chính tả hơn) - cần đối chiếu tay với bản gốc cho
         các trang có bảng, hoặc dùng công cụ trích bảng chuyên biệt riêng
         (vd Camelot) nếu bảng quan trọng.
      3. KHÔNG tự đánh dấu header markdown (#, ##, ###) như qwen3_5 - bước
         'generate' sẽ dựa hoàn toàn vào regex theo loai_van_ban (lưới an
         toàn có sẵn), không có tín hiệu thị giác bổ sung.
    Không cần retry theo kiểu "runaway generation" như GPT (Tesseract
    không sinh sinh văn bản mới, chỉ đọc ký tự có sẵn trong ảnh) - chỉ cần
    bắt lỗi kỹ thuật (thiếu binary/gói ngôn ngữ, ảnh hỏng).
    """
    try:
        text = pytesseract.image_to_string(image, lang=TESSERACT_LANG)
        text = text.strip()
        if not text:
            return ("[CẢNH BÁO TỰ ĐỘNG: Tesseract trả về RỖNG - trang có thể là ảnh trắng/scan quá mờ. "
                     "CẦN SOÁT TAY ẢNH GỐC.]")
        return text
    except Exception as e:
        return (f"[CẢNH BÁO TỰ ĐỘNG: Lỗi Tesseract - {type(e).__name__}: {str(e)[:300]}. "
                f"Kiểm tra đã cài 'tesseract-ocr' + gói ngôn ngữ '{TESSERACT_LANG}' "
                f"(vd: sudo apt install tesseract-ocr tesseract-ocr-{TESSERACT_LANG}) chưa, "
                f"hoặc TESSERACT_CMD trong .env có đúng đường dẫn không. CẦN SOÁT TAY ẢNH GỐC.]")

def find_suspicious_pages(full_text: str) -> list:
    """Liệt kê số trang có dấu hiệu cần soát tay:
    - Còn LaTeX/HTML sau khi đã retry hết
    - Bảng có số cột không nhất quán (nghi model nhầm cột)
    CHỈ ĐỂ CẢNH BÁO — KHÔNG sửa gì."""
    suspicious, current_page = [], 0
    in_table, n_cols = False, None
    for line in full_text.split("\n"):
        m = re.match(r"^=+\s*TRANG\s+(\d+)\s*=+$", line.strip())
        if m:
            current_page = int(m.group(1))
            in_table, n_cols = False, None
            continue
        s = line.strip()
        if is_bad_output(s) and current_page and current_page not in suspicious:
            suspicious.append(current_page)
        if s.startswith("|") and not set(s) <= set("|-: "):
            cols = len(s.strip("|").split("|"))
            if in_table and n_cols is not None and cols != n_cols:
                if current_page and current_page not in suspicious:
                    suspicious.append(current_page)
            else:
                n_cols, in_table = cols, True
        elif not s.startswith("|"):
            in_table, n_cols = False, None
    return suspicious


def ocr_page_vllm(image, max_retries: int = 2):
    """[OCR35] OCR 1 trang bằng qwen3.5-35b-a3b-int4 (đa phương thức) qua vLLM 8037,
    API OpenAI-compatible, ảnh gửi dạng data URL base64. Retry giống ocr_page_qwen35."""
    key = os.getenv("LLM_SECKEY") or os.getenv("OLLAMA_SECKEY", "research")
    last = ""
    for attempt in range(max_retries + 1):
        try:
            b64, size_mb = image_to_base64_pure(image)
            payload = {
                "model": VLLM_OCR_MODEL,
                "temperature": 0,
                "max_tokens": VLLM_OCR_MAX_TOKENS,
                "chat_template_kwargs": {"enable_thinking": False},
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": OCR_PROMPT},
                    {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + b64}},
                ]}],
            }
            t0 = time.time()
            r = requests.post(f"{VLLM_OCR_BASE_URL}/chat/completions",
                              headers={"x-ollama-seckey": key}, json=payload,
                              timeout=VLLM_OCR_TIMEOUT)
            if r.status_code != 200:
                last = f"HTTP {r.status_code} — {r.text[:200]}"
                print(f"    ✗ Attempt {attempt+1}: {last}")
                if attempt < max_retries:
                    time.sleep(2)
                    continue
                return (f"[CẢNH BÁO TỰ ĐỘNG: Lỗi API OCR (vLLM) sau {max_retries+1} lần thử. "
                        f"{last[:120]}. Kiểm tra {VLLM_OCR_BASE_URL} và model '{VLLM_OCR_MODEL}'. "
                        f"CẦN SOÁT TAY ẢNH GỐC.]")
            text = (r.json()["choices"][0]["message"].get("content") or "").strip()
            text = strip_code_fence(llm_factory.strip_think(text)).strip()
            print(f"    → Attempt {attempt+1}: ảnh {size_mb:.1f}MB, nhận {len(text)} ký tự, "
                  f"{time.time()-t0:.1f}s")
        except Exception as e:
            print(f"    ✗ Attempt {attempt+1}: LỖI — {type(e).__name__}: {e}")
            if attempt < max_retries:
                time.sleep(2)
                continue
            return (f"[CẢNH BÁO TỰ ĐỘNG: Lỗi OCR (vLLM) sau {max_retries+1} lần thử. "
                    f"Chi tiết: {type(e).__name__}: {str(e)[:300]}. CẦN SOÁT TAY ẢNH GỐC.]")

        if not text:
            print(f"    ✗ Attempt {attempt+1}: model trả về RỖNG")
            if attempt < max_retries:
                time.sleep(1)
                continue
            return (f"[CẢNH BÁO TỰ ĐỘNG: Model trả về RỖNG sau {max_retries+1} lần thử. "
                    f"CẦN SOÁT TAY ẢNH GỐC.]")
        if looks_like_repetition(text) and attempt < max_retries:
            print(f"    ⚠ Attempt {attempt+1}: NGHI LẶP (len={len(text)}) — thử lại")
            time.sleep(1)
            continue
        if is_bad_output(text) and attempt < max_retries:
            print(f"    ⚠ Attempt {attempt+1}: output chứa LaTeX/HTML — thử lại")
            time.sleep(1)
            continue
        return text

    return (f"[CẢNH BÁO TỰ ĐỘNG: Không OCR được sau {max_retries + 1} lần thử. "
            f"CẦN KIỂM TRA TAY LẠI ẢNH GỐC.]")


def ocr_page(image, max_retries: int = 2):
    """Dispatcher theo OCR_BACKEND - nơi DUY NHẤT quyết định dùng backend nào,
    để ocr_one_pdf() gọi 1 hàm chung mà không cần biết đang chạy backend nào."""
    if OCR_BACKEND == "tesseract":
        return ocr_page_tesseract(image)
    if OCR_BACKEND == "qwen35_vllm":
        return ocr_page_vllm(image, max_retries=max_retries)
    return ocr_page_qwen35(image, max_retries=max_retries)

def _log_suspicious_summary(full_text: str):
    """Log tổng kết trang nghi vấn — gọi ở CẢ 2 nhánh return của ocr_one_pdf
    để không bỏ sót cảnh báo khi pdfinfo fail (nhánh fallback)."""
    suspicious = find_suspicious_pages(full_text)
    if suspicious:
        print(f"  ⚠️ {len(suspicious)} trang nghi vấn đề (LaTeX/HTML còn sót "
              f"hoặc số cột bảng không nhất quán): {suspicious}")
        print(f"     → soát tay trong .txt trước khi sang bước 'prepare'.")

def ocr_one_pdf(pdf_path: str) -> str:
    """OCR 1 file PDF. Xử lý theo BATCH để giới hạn peak RAM.

    [FIX OOM] Với PDF 191 trang @ 300 DPI, cách load hết mọi trang cùng lúc
    cần ~5GB RAM → OOM killer kill giữa chừng, không có traceback. Batch 5
    trang giới hạn peak RAM còn ~130MB + buffer base64, đủ an toàn cho VM
    nhỏ. Đổi lại: mỗi batch mở lại file PDF (chậm hơn ~2-3% tổng thời gian,
    không đáng kể so với thời gian OCR của Ollama)."""
    from pdf2image import pdfinfo_from_path

    # Đọc số trang TRƯỚC khi convert (pdfinfo rất nhẹ, không load ảnh)
    try:
        info = pdfinfo_from_path(pdf_path, poppler_path=POPPLER_PATH)
        total_pages = int(info.get("Pages", 0))
    except Exception as e:
        print(f"  [!] Không đọc được pdfinfo ({e}) — fallback convert 1 lần.")
        total_pages = 0

    full_text = ""

    # Fallback: hành vi cũ (chỉ an toàn với PDF ít trang)
    if total_pages == 0:
        images = convert_from_path(pdf_path, dpi=DPI, poppler_path=POPPLER_PATH)
        for i, image in enumerate(images):
            page_num = i + 1
            text = _ocr_and_log(image, page_num, len(images))
            full_text += f"\n\n===== TRANG {page_num} =====\n\n" + text
        _log_suspicious_summary(full_text)      
        return full_text

    # Xử lý theo batch
    BATCH = 5
    for start in range(1, total_pages + 1, BATCH):
        end = min(start + BATCH - 1, total_pages)
        try:
            images = convert_from_path(
                pdf_path, dpi=DPI, poppler_path=POPPLER_PATH,
                first_page=start, last_page=end,
            )
        except Exception as e:
            print(f"  ✗ Lỗi convert batch {start}-{end}: {e}")
            full_text += (f"\n\n===== TRANG {start}-{end} =====\n\n"
                          f"[CẢNH BÁO TỰ ĐỘNG: convert_from_path lỗi cho batch này "
                          f"({type(e).__name__}: {e}). CẦN SOÁT TAY.]")
            continue

        for j, image in enumerate(images):
            page_num = start + j
            text = _ocr_and_log(image, page_num, total_pages)
            full_text += f"\n\n===== TRANG {page_num} =====\n\n" + text

        del images   # giải phóng trước khi load batch tiếp theo

    _log_suspicious_summary(full_text)          
    return full_text


def _ocr_and_log(image, page_num: int, total: int) -> str:
    """OCR 1 trang + log kết quả. Tách riêng để cả nhánh fallback và batch dùng chung."""
    t0 = time.time()
    text = ocr_page(image)
    t = time.time() - t0
    if len(text) > MAX_CHARS_PER_PAGE_WARNING:
        print(f"  - Trang {page_num}/{total} — {t:.2f}s — {len(text)} ký tự "
              f"— ⚠️ BẤT THƯỜNG DÀI, nghi lỗi runaway generation, cần soát tay!")
    else:
        print(f"  - Trang {page_num}/{total} — {t:.2f}s — {len(text)} ký tự")
    return text


def _ocr_model_label() -> str:
    """Nhãn log đúng theo backend thật (trước đây in cứng 'Qwen3.5:4b' cả khi chạy qwen35_vllm)."""
    if OCR_BACKEND == "qwen35_vllm":
        return f"{VLLM_OCR_MODEL} self-host qua vLLM ({VLLM_OCR_BASE_URL})"
    return f"{OLLAMA_VISION_MODEL} self-host qua Ollama vision ({OLLAMA_VISION_SERVER})"


def ocr_single_file(pdf_input_path: str):
    txt_filename = Path(pdf_input_path).stem + ".txt"
    text_output_path = os.path.join(output_txt_folder, txt_filename)

    print(f"▶ [ocr] Đang xử lý: {pdf_input_path}")
    print(f"  Backend: {OCR_BACKEND}" + (
        " — ⚠️ Tesseract KHÔNG dùng LLM: kiểm tra kỹ số hiệu/ngày viết tay và bảng dữ liệu "
        "sau khi OCR xong, trước khi duyệt sang bước 'prepare'." if OCR_BACKEND == "tesseract"
        else f" — {_ocr_model_label()}, miễn phí, không gửi dữ liệu ra ngoài."))
    t_start = time.time()
    full_text = ocr_one_pdf(pdf_input_path)

    with open(text_output_path, "w", encoding="utf-8") as f:
        f.write(full_text)

    so_trang = full_text.count("===== TRANG")
    print(f"✅ Hoàn tất OCR! Đã lưu: {text_output_path} ({time.time()-t_start:.1f}s, {so_trang} trang)")


def ocr_batch_folder():
    pdf_files = [f for f in os.listdir(input_pdf_folder) if f.lower().endswith(".pdf")]
    print(f"Tìm thấy {len(pdf_files)} file PDF cần xử lý.")
    print(f"Backend: {OCR_BACKEND}" + (
        " — ⚠️ Tesseract KHÔNG dùng LLM: kiểm tra kỹ số hiệu/ngày viết tay và bảng dữ liệu cho "
        "TỪNG văn bản sau khi OCR xong, trước khi duyệt sang bước 'prepare'." if OCR_BACKEND == "tesseract"
        else f" — {_ocr_model_label()}."))
    print("=" * 40)

    t_batch_start = time.time()
    ket_qua = []

    for filename in pdf_files:
        pdf_input_path = os.path.join(input_pdf_folder, filename)
        txt_filename = filename.rsplit(".", 1)[0] + ".txt"
        text_output_path = os.path.join(output_txt_folder, txt_filename)

        print(f"▶ Đang xử lý file: {filename}")
        t_file_start = time.time()
        try:
            full_text = ocr_one_pdf(pdf_input_path)
            with open(text_output_path, "w", encoding="utf-8") as f:
                f.write(full_text)
            t_file = time.time() - t_file_start
            so_trang = full_text.count("===== TRANG")
            print(f"✅ Hoàn tất! Đã lưu: {txt_filename} ({t_file:.1f}s, {so_trang} trang)\n")
            ket_qua.append({"filename": filename, "so_trang": so_trang,
                             "thoi_gian_s": round(t_file, 1), "loi": None, "ocr_backend": OCR_BACKEND})
        except Exception as e:
            t_file = time.time() - t_file_start
            print(f"❌ Có lỗi xảy ra khi xử lý file {filename}: {str(e)}\n")
            ket_qua.append({"filename": filename, "so_trang": 0,
                             "thoi_gian_s": round(t_file, 1), "loi": str(e), "ocr_backend": OCR_BACKEND})

    t_batch_total = time.time() - t_batch_start

    with open(log_path, "w", encoding="utf-8") as f:
        json.dump(ket_qua, f, ensure_ascii=False, indent=2)

    print("=" * 40)
    print(f"ĐÃ XỬ LÝ XONG {len(pdf_files)} FILE PDF — tổng thời gian {t_batch_total/60:.1f} phút")
    print("=" * 40)

    thanh_cong = [r for r in ket_qua if r["loi"] is None]
    that_bai = [r for r in ket_qua if r["loi"] is not None]
    print(f"\nThành công: {len(thanh_cong)}/{len(pdf_files)}")
    for r in thanh_cong:
        print(f"  ✅ {r['filename']}: {r['so_trang']} trang, {r['thoi_gian_s']}s")
    if that_bai:
        print(f"\n⚠️  Lỗi: {len(that_bai)}/{len(pdf_files)}")
        for r in that_bai:
            print(f"  ❌ {r['filename']}: {r['loi']}")
    print(f"\nLog chi tiết đã lưu: {log_path}")


# ============================================================
# BƯỚC 2 — Metadata (LLM gợi ý) + chuẩn hóa
# ============================================================

def normalize_metadata(metadata: dict) -> dict:
    """Chuẩn hóa metadata - dùng chung cho cả kết quả LLM gợi ý VÀ dữ liệu admin
    gõ/sửa tay trên form trước khi lưu, đảm bảo format nhất quán để bước phát
    hiện trùng lặp (sau này) so khớp so_hieu chính xác."""
    if metadata.get("tieu_de"):
        metadata["tieu_de"] = re.sub(r"^V/v\s*", "", metadata["tieu_de"].strip())
    else:
        metadata["tieu_de_tu_dong"] = True

    if metadata.get("so_hieu"):
        so_hieu = re.sub(r"^Số\s*:?\s*", "", metadata["so_hieu"].strip(), flags=re.IGNORECASE)
        so_hieu = re.sub(r"\s*/\s*", "/", so_hieu)
        # Dọn khoảng trắng thừa quanh dấu '-' (phát hiện thêm 2 biến thể:
        # 'QĐ- ĐHKTQD' thừa sau dấu, 'QĐ - ĐHKTQD' thừa cả 2 bên dấu).
        so_hieu = re.sub(r"\s*-\s*", "-", so_hieu)
        # Dọn khoảng trắng thừa CHEN GIỮA cụm viết tắt liền nhau (vd 'ĐHK TQD' ->
        # 'ĐHKTQD', không đi kèm dấu '-'/'/' nào ở giữa) - chỉ áp dụng cho phần
        # sau dấu '-' cuối cùng để không đụng vào phần số phía trước.
        if "-" in so_hieu:
            prefix, _, suffix = so_hieu.rpartition("-")
            suffix_clean = re.sub(r"(?<=[A-ZĐ])\s+(?=[A-ZĐ])", "", suffix)
            so_hieu = f"{prefix}-{suffix_clean}"
        metadata["so_hieu"] = so_hieu

    if metadata.get("ngay_ban_hanh"):
        raw_date = metadata["ngay_ban_hanh"].strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}$", raw_date):
            pass
        else:
            m = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", raw_date)
            if m:
                day, month, year = m.groups()
                metadata["ngay_ban_hanh"] = f"{year}-{int(month):02d}-{int(day):02d}"
            else:
                metadata["dinh_dang_ngay_can_xac_nhan"] = True
    else:
        metadata["thieu_ngay_ban_hanh"] = True

    return metadata


def extract_document_metadata(first_pages_text: str) -> dict:
    """
     Gợi ý metadata từ 2000 ký tự đầu — dùng Ollama self-host
    (qwen2.5:14b-instruct-ctx16k, xem METADATA_MODEL) thay vì gọi API ngoài,
    để không gửi nội dung văn bản nội bộ ra ngoài và không tốn phí.
    Ép format="json" để model chỉ trả JSON hợp lệ - bớt được bước dọn
    ```json fence như với OpenAI.
    """
    messages = [
        SystemMessage(content=METADATA_SCHEMA_PROMPT),
        HumanMessage(content=first_pages_text),
    ]
    try:
        response = metadata_llm.invoke(messages)
        raw = response.content.strip()
    except Exception as e:
        print(f"    [!] Lỗi gọi Ollama metadata: {e}")
        raw = ""

    try:
        metadata = json.loads(raw)
    except json.JSONDecodeError:
        # Model local đôi khi vẫn bọc JSON trong ```json ... ``` dù đã ép
        # format="json" (tùy version) — thử lột fence 1 lần trước khi bỏ cuộc.
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
        try:
            metadata = json.loads(cleaned)
        except json.JSONDecodeError:
            metadata = {
                "loai_van_ban": None, "tieu_de": None, "so_hieu": None,
                "ngay_ban_hanh": None, "co_quan_ban_hanh": None, "do_tin_cay": "thap",
            }
            print(f"    [!] Không parse được JSON metadata, dùng giá trị rỗng. Raw: {raw[:200]}")

    if not metadata.get("do_tin_cay"):
        metadata["do_tin_cay"] = "thap"

    return normalize_metadata(metadata)


# ============================================================
# BƯỚC 3 — Header markdown: dùng thẳng nếu OCR đã đánh, regex chỉ là fallback
# ============================================================

def markup_legal_structure(text: str) -> str:
    """Quyết định/Quy chế/Quy định/Nội quy: Chương/Điều/Mục/PHỤ LỤC.
    Điều/Chương chấp nhận cả '.' và ':' sau số."""
    text = re.sub(r"(?m)^(Chương\s+[IVXLCDM]+[\.:]?\s*.*)$", r"# \1", text)
    text = re.sub(r"(?m)^([Pp]hụ\s+[Ll]ục\s+(?:\d+|[IVXLCDM]+)\b.*)$", r"# \1", text)
    text = re.sub(r"(?m)^(Điều\s+\d+[a-zđ]?\s*[\.:]\s*.*)$", r"## \1", text)
    text = re.sub(r"(?m)^(Mục\s+\d+\b.*)$", r"## \1", text)
    return text


def markup_roman_numbered_structure(text: str) -> str:
    """Hướng dẫn/Quy trình/Tài liệu giới thiệu: La Mã cấp 1, số/Bước cấp 2, thập phân cấp 3.

    QUAN TRỌNG: các dòng 'số. Chữ hoa...' CHỈ được coi là header nếu KHÔNG kết
    thúc bằng dấu câu (. , ; : …) - vì tiêu đề thật (vd '1. Mục tiêu đào tạo')
    là 1 cụm từ ngắn, không phải câu hoàn chỉnh. Nếu thiếu điều kiện này, các
    KHOẢN đánh số bên trong 1 Điều (vd '2. Đối tượng áp dụng ... liên quan.' -
    1 câu hoàn chỉnh, kết thúc bằng dấu chấm) sẽ bị nhầm thành header cùng cấp
    với chính Điều chứa nó, làm sai lệch toàn bộ phân cấp văn bản."""
    text = re.sub(r"(?m)^([IVXLCDM]+[\-\.]\s*[A-ZĐÂÊÔƯ][^\n]{0,79}[^\s\.,;:…])[ \t]*$", r"# \1", text)
    text = re.sub(r"(?m)^(\d+\.\d+\.?\s+[A-ZĐÂÊÔƯ][^\n]{0,99}[^\s\.,;:…])[ \t]*$", r"### \1", text)
    text = re.sub(r"(?m)^(\d+\.\s+[A-ZĐÂÊÔƯ][^\n]{0,99}[^\s\.,;:…])[ \t]*$", r"## \1", text)
    text = re.sub(r"(?m)^(\*?\s*Bước\s+\d+\s*:\s*.*)$", r"## \1", text)
    return text


def markup_thong_bao_structure(text: str) -> str:
    """Thông báo/Công văn: số đơn giản, tiêu đề có thể dài.
    Cùng lý do như markup_roman_numbered_structure: loại trừ dòng kết thúc
    bằng dấu câu để không vơ nhầm khoản/câu văn thường vào làm header."""
    text = re.sub(r"(?m)^(\d+\.\s+[A-ZĐÂÊÔƯ][^\n]{0,199}[^\s\.,;:…])[ \t]*$", r"# \1", text)
    return text


def markup_no_header(text: str) -> str:
    return text


def markup_roman_and_buoc_only(text: str) -> str:
    """Phiên bản an toàn của markup_roman_numbered_structure, dùng cho phần
    đính kèm của văn bản pháp lý - CHỈ đánh header cho La Mã và 'Bước N:',
    KHÔNG đánh cho mẫu số Ả Rập 'N. Tiêu đề'.

    Lý do: theo thể thức văn bản hành chính, khoản CÓ TIÊU ĐỀ được trình bày
    trên 1 dòng riêng, chữ đậm, KHÔNG có dấu câu cuối - hình thức này giống
    hệt header thật, không có cách nào phân biệt bằng regex. Số La Mã và chữ
    'Bước' thì an toàn vì khoản/điểm trong Điều không bao giờ dùng 2 quy ước
    này."""
    text = re.sub(r"(?m)^([IVXLCDM]+[\-\.]\s*[A-ZĐÂÊÔƯ][^\n]{0,79}[^\s\.,;:…])[ \t]*$", r"# \1", text)
    text = re.sub(r"(?m)^(\*?\s*Bước\s+\d+\s*:\s*.*)$", r"## \1", text)
    return text


def markup_combined_structure(text: str) -> str:
    """Quyết định ban hành X: áp dụng pháp lý (Điều/Chương/Mục) + La Mã/Bước
    cho phần đính kèm - KHÔNG áp dụng mẫu số Ả Rập 'N. Tiêu đề' (xem lý do
    trong markup_roman_and_buoc_only)."""
    text = markup_legal_structure(text)
    text = markup_roman_and_buoc_only(text)
    return text


HEADER_STRATEGY_BY_TYPE = {
    "Quyết định": markup_combined_structure,
    "Quy chế": markup_combined_structure,
    "Quy định": markup_combined_structure,
    "Nội quy": markup_combined_structure,
    "Nghị quyết": markup_combined_structure,
    "Quy trình": markup_roman_numbered_structure,
    "Hướng dẫn sử dụng": markup_roman_numbered_structure,
    "Tài liệu giới thiệu / tuyển sinh": markup_roman_numbered_structure,
    "Kế hoạch": markup_roman_numbered_structure,
    "Giới thiệu": markup_no_header,  # thường không có quy ước cố định, header (nếu có) đã do docx/OCR tự đánh
    "Hỏi đáp": markup_no_header,
    "Thông báo": markup_thong_bao_structure,
    "Công văn": markup_thong_bao_structure,
    "Khác": markup_no_header,
}


def normalize_header_levels(text: str) -> str:
    """
    Sửa lỗi model tự đánh header KHÔNG NHẤT QUÁN cấp độ giữa các trang (vì OCR
    chạy độc lập từng trang, không 'nhớ' đã đánh cấp mấy cho 'Chương' ở trang
    trước - phát hiện thực tế: 'Chương I' ra '##' nhưng 'Chương II' lại ra '#'
    trong CÙNG 1 văn bản).

    Với các mẫu ĐÃ BIẾT CHẮC ý nghĩa phân cấp (Chương/PHỤ LỤC luôn cấp 1,
    Điều/Mục luôn cấp 2), ép về đúng cấp bất kể model tự đánh '#' mấy lần.
    Header KHÔNG khớp mẫu nào (brochure, nội dung tự do) giữ nguyên theo model
    tự đánh - không có căn cứ nào tốt hơn để sửa cho trường hợp đó.
    """
    def force_level(pattern, level_prefix):
        nonlocal text
        text = re.sub(
            r"(?m)^#{1,3}\s+(" + pattern + r")",
            level_prefix + r" \1",
            text,
        )

    force_level(r"Chương\s+[IVXLCDM]+.*", "#")
    force_level(r"[Pp]hụ\s+[Ll]ục\s+(?:\d+|[IVXLCDM]+)\b.*", "#")
    force_level(r"Điều\s+\d+[a-zđ]?\s*[\.:].*", "##")
    force_level(r"Mục\s+\d+\b.*", "##")
    return text


def strip_bold_from_structural_keywords(text: str) -> str:
    """Model OCR đôi khi dùng **in đậm** thay vì header markdown thật cho các
    dòng cấu trúc (vd '**Điều 5:** ...' thay vì '## Điều 5:...') - phát hiện
    thực tế: trong CÙNG 1 văn bản có Điều được đánh '##', có Điều chỉ in đậm,
    có Điều KHÔNG đánh dấu gì cả. Lột bỏ '**' bao quanh các từ khóa cấu trúc
    đã biết chắc (Điều/Chương/Mục/PHỤ LỤC) và các dòng số thứ tự in đậm toàn
    dòng, để bước regex phía sau (vốn neo vào đầu dòng) nhận diện được."""
    text = re.sub(r"(?m)^\*\*(Điều\s+\d+[a-zđ]?\s*[.:].*?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\*\*(Chương\s+[IVXLCDM]+.*?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\*\*([Pp]hụ\s+[Ll]ục\s+(?:\d+|[IVXLCDM]+).*?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\*\*(Mục\s+\d+.*?)\*\*", r"\1", text)
    text = re.sub(r"(?m)^\*\*(\d+\.\s+.*?)\*\*\s*$", r"\1", text)
    return text


def markup_headers(text: str, loai_van_ban: str) -> str:
    """
    LUÔN chạy CẢ 2 bước, không còn chọn 1 trong 2 như trước:
    1. Chuẩn hóa cấp cho header model ĐÃ tự đánh (nếu có).
    2. BỔ SUNG header cho các dòng khớp mẫu đã biết (Điều/Chương/số thứ tự...)
       mà model CHƯA đánh dấu gì hoặc chỉ in đậm - các hàm markup_* dùng regex
       neo đầu dòng (^...) nên tự động AN TOÀN, không đụng vào dòng đã có '#'
       từ trước (dòng '## Điều 5' không khớp pattern '^Điều\\s+\\d+' vì đã có
       '##' ở đầu).

    Lý do đổi từ "chọn 1 trong 2" sang "luôn làm cả 2": phát hiện thực tế OCR
    tự đánh header KHÔNG ĐẦY ĐỦ và KHÔNG NHẤT QUÁN cách đánh dấu trong CÙNG 1
    văn bản (có Điều dùng '##', có Điều chỉ in đậm '**...**', có Điều không
    đánh dấu gì) - cách cũ (chỉ tin OCR nếu thấy dù chỉ 1 dòng '#') bỏ sót rất
    nhiều Điều/mục thật.
    """
    text = strip_bold_from_structural_keywords(text)
    text = normalize_header_levels(text)
    strategy = HEADER_STRATEGY_BY_TYPE.get(loai_van_ban, markup_legal_structure)
    text = strategy(text)
    return text


# ============================================================
# BƯỚC 4 — Chunk theo header, không cắt ngang bảng
# ============================================================

TABLE_BLOCK_PATTERN = re.compile(
    r"(?:^\|.*\|[ \t]*\n)(?:^\|[\-: \t|]+\|[ \t]*\n)(?:^\|.*\|[ \t]*\n?)*",
    re.MULTILINE,
)
PAGE_MARKER_PATTERN = re.compile(r"\n*=+\s*TRANG\s+(?P<pagenum>\d+)\s*=+\n*")

# Gộp 2 pattern thành 1 để quét 1 lượt duy nhất, giữ đúng thứ tự xen kẽ
# bảng/marker trang trong văn bản (không xử lý riêng rẽ 2 lượt sẽ làm lệch
# thứ tự khi 1 bảng bị marker trang chen ngang giữa chừng).
SPECIAL_BLOCK_PATTERN = re.compile(
    r"(?P<table>" + TABLE_BLOCK_PATTERN.pattern + r")"
    r"|(?P<page>" + PAGE_MARKER_PATTERN.pattern + r")",
    re.MULTILINE,
)


def split_preserving_tables(text: str, chunk_size: int, chunk_overlap: int, current_page: int = 1):
    """
    Cắt text theo chunk_size như bình thường, KHÔNG cắt ngang bảng markdown,
    ĐỒNG THỜI xóa marker '===== TRANG N =====' khỏi nội dung (để không lọt ra
    câu trả lời chatbot) và gắn số trang vào metadata mỗi chunk (để dùng trích
    dẫn nguồn sau này, vd 'theo trang 5 của văn bản...').

    Trả về (pieces, trang_cuoi_cung) - trang_cuoi_cung để header-chunk kế tiếp
    kế thừa đúng số trang đang ở, vì marker trang có thể nằm giữa 2 header-chunk
    khác nhau (mỗi header-chunk được xử lý qua hàm này 1 lần riêng biệt).
    """
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    sub_splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=chunk_overlap)

    pieces = []
    last_end = 0
    page = current_page

    for m in SPECIAL_BLOCK_PATTERN.finditer(text):
        before = text[last_end:m.start()]
        if before.strip():
            pieces.extend([{"content": p, "is_table": False, "trang": page}
                            for p in sub_splitter.split_text(before)])

        if m.group("table"):
            table_text = m.group("table")
            rows = table_text.strip("\n").split("\n")
            if len(rows) <= TABLE_MAX_ROWS_PER_CHUNK + 2:
                pieces.append({"content": table_text, "is_table": True, "trang": page})
            else:
                header_row, separator_row = rows[0], rows[1]
                data_rows = rows[2:]
                for i in range(0, len(data_rows), TABLE_MAX_ROWS_PER_CHUNK):
                    group = data_rows[i:i + TABLE_MAX_ROWS_PER_CHUNK]
                    sub_table = "\n".join([header_row, separator_row] + group)
                    pieces.append({"content": sub_table, "is_table": True, "trang": page})
        else:
            # marker trang - cập nhật trang hiện tại, KHÔNG tạo piece (bị xóa khỏi nội dung)
            page = int(m.group("pagenum"))

        last_end = m.end()

    tail = text[last_end:]
    if tail.strip():
        pieces.extend([{"content": p, "is_table": False, "trang": page}
                        for p in sub_splitter.split_text(tail)])

    return pieces, page


EMAIL_PATTERN = re.compile(r"[\w.\-]+@[\w.\-]+\.\w+")


# [cautruc/R3] Tiêu đề markdown H1–H6 -> metadata. Trước chỉ tách H1–H3 nên tiêu đề cấp 4–6 (ngành, mục con của chương
# trình/khoa…) không vào metadata, nhiều đoạn không bắt đầu ở tiêu đề và có đoạn vắt qua 2 ngành. Tách tới H6 rồi gộp lại
# các khối cấp ≥ 4 NHỎ liền nhau (cùng phạm vi H1–H3) cho tới CHUNK_SIZE để không sinh mảnh vụn. Khối cấp ≤ 3 không bao giờ
# bị gộp (văn bản pháp quy: Chương/Điều/Khoản giữ nguyên). CHUNK_HEADER_DEPTH=3 trả về hành vi cũ.
_HEADER_KEYS = ("chuong_hoac_muc", "dieu", "muc_con", "muc_4", "muc_5", "muc_6")
_HEADER_LINE = re.compile(r"^(#{1,6})\s+\S")


def _header_depth() -> int:
    try:
        return max(3, min(6, int(os.getenv("CHUNK_HEADER_DEPTH", "6"))))
    except ValueError:
        return 6


def _block_level(doc) -> int:
    """Cấp tiêu đề của dòng đầu khối (0 nếu khối không mở đầu bằng tiêu đề)."""
    for line in (doc.page_content or "").splitlines():
        if line.strip():
            m = _HEADER_LINE.match(line.strip())
            return len(m.group(1)) if m else 0
    return 0


def _merge_small_deep_blocks(blocks: list) -> list:
    """Gộp khối con (tiêu đề cấp ≥ 4) vào khối đứng trước CHỈ KHI nó nằm trong mục của khối đó (cấp sâu hơn gốc nhóm, cùng
    đường dẫn tổ tiên) và tổng ≤ CHUNK_SIZE: "Cơ hội nghề nghiệp" gộp vào mục ngành của nó, KHÔNG gộp hai ngành anh em."""
    out, roots = [], []                    # roots[i] = cấp tiêu đề gốc của nhóm out[i] (0 = không có tiêu đề)
    for b in blocks:
        lvl = _block_level(b)
        if out and lvl >= 4 and roots[-1] >= 1 and lvl > roots[-1]:
            a, r = out[-1], roots[-1]
            in_scope = all((a.metadata.get(k) or None) == (b.metadata.get(k) or None) for k in _HEADER_KEYS[:r])
            if in_scope and len(a.page_content) + 2 + len(b.page_content) <= CHUNK_SIZE:
                out[-1] = type(a)(page_content=a.page_content.rstrip() + "\n\n" + b.page_content.lstrip(),
                                  metadata=dict(a.metadata))
                continue
        out.append(b)
        roots.append(lvl)
    return out


def chunk_markdown(markdown_text: str, doc_metadata: dict) -> list:
    from langchain_text_splitters import MarkdownHeaderTextSplitter

    header_splitter = MarkdownHeaderTextSplitter(
        headers_to_split_on=[(("#" * (i + 1)), k) for i, k in enumerate(_HEADER_KEYS[:_header_depth()])],
        strip_headers=False,
    )
    header_chunks = _merge_small_deep_blocks(header_splitter.split_text(markdown_text))

    # CHỈ tìm email theo header khi:
    #   (a) loai_van_ban == "Khác"  (các file gộp nhiều thực thể, vd lecturer.txt), HOẶC
    #   (b) admin tự bật cờ "tim_email_theo_header": true trong metadata_xac_nhan.
    # Lý do: với các văn bản hành chính chuẩn (Quyết định/Quy chế/...), email trong
    # văn bản thường là email liên hệ chung của đơn vị - KHÔNG phải primary_key để
    # nối RAG <-> bảng, gán bừa sẽ gây nhiễu metadata cho mọi chunk của văn bản.
    bat_tim_email = (
        doc_metadata.get("loai_van_ban") == "Khác"
        or doc_metadata.get("tim_email_theo_header") is True
    )

    email_by_group: dict = {}
    if bat_tim_email:
        for chunk in header_chunks:
            group_key = chunk.metadata.get("chuong_hoac_muc")
            if not group_key or group_key in email_by_group:
                continue
            match = EMAIL_PATTERN.search(chunk.page_content)
            if match:
                email_by_group[group_key] = match.group(0).lower()

    final_chunks = []
    current_page = 1
    for chunk in header_chunks:
        pieces, current_page = split_preserving_tables(
            chunk.page_content, CHUNK_SIZE, CHUNK_OVERLAP, current_page
        )
        group_key = chunk.metadata.get("chuong_hoac_muc")
        entity_email = email_by_group.get(group_key) if group_key else None
        for piece in pieces:
            chunk_meta = {
                **doc_metadata,
                **chunk.metadata,
                "content_type": "table" if piece["is_table"] else "text",
                "trang": piece["trang"],
            }
            _path = " › ".join(str(chunk.metadata[k]) for k in _HEADER_KEYS if chunk.metadata.get(k))
            if _path and any(chunk.metadata.get(k) for k in _HEADER_KEYS[3:]):
                chunk_meta["duong_dan_muc"] = _path      # [cautruc/R3] đường dẫn mục đầy đủ khi tài liệu có tiêu đề cấp 4–6
            if entity_email:
                chunk_meta["entity_email"] = entity_email
            final_chunks.append({
                "content": piece["content"],
                "metadata": chunk_meta,
            })
    return final_chunks


# ============================================================
# BƯỚC 5 — prepare (metadata gợi ý + markdown) / finalize (chunk cuối)
# ============================================================

MARKDOWN_HEADER_LINE_PATTERN = re.compile(r"(?m)^#{1,6}\s+\S")


def _doan_markdown_da_chinh_xac(text: str) -> bool:
    """Đoán mặc định cho cờ 'markdown_da_chinh_xac' khi nguồn gọi không tự
    truyền vào: True nếu văn bản ĐÃ có ít nhất 1 dòng header markdown thật
    ('#'/'##'... + khoảng trắng + chữ) - thường gặp ở file .md export sẵn có
    cấu trúc, hoặc .txt đã qua pipeline_docx_txt.py (đọc trực tiếp bằng
    python-docx nên header đã chính xác tuyệt đối). Ngược lại (file .txt
    thuần không có header nào) mặc định False - vẫn cần chạy quy tắc đánh
    header theo loai_van_ban như trước (OCR-based)."""
    return bool(MARKDOWN_HEADER_LINE_PATTERN.search(text))


def prepare_for_review(txt_input_path: str, review_output_path: str,
                        markdown_da_chinh_xac: Optional[bool] = None) -> dict:
    ocr_text = open(txt_input_path, encoding="utf-8").read()

    suggested_metadata = extract_document_metadata(ocr_text[:2000])
    suggested_type = suggested_metadata.get("loai_van_ban")
    if suggested_type not in LOAI_VAN_BAN_OPTIONS:
        suggested_type = "Khác"

    # Mặc định: bật tìm email theo header nếu loại là "Khác"; còn lại tắt.
    # Admin có thể sửa trực tiếp trong _review.json nếu muốn bật/tắt thủ công.
    tim_email_mac_dinh = (suggested_type == "Khác")

    # 'markdown_da_chinh_xac': True => bước 'generate' sẽ DÙNG THẲNG văn bản
    # này làm markdown cuối, KHÔNG chạy lại quy tắc đánh header theo
    # loai_van_ban (đúng nhánh "Không" trong sơ đồ TXT/MD: "Dùng thẳng
    # markdown gốc - KHÔNG chạy lại quy tắc đánh header"). Nguồn PDF/OCR
    # không truyền tham số này nên luôn None -> tự đoán False (giữ đúng hành
    # vi cũ, không đổi gì cho luồng PDF).
    if markdown_da_chinh_xac is None:
        markdown_da_chinh_xac = _doan_markdown_da_chinh_xac(ocr_text)

    review_package = {
        "ocr_text": ocr_text,
        "metadata_goi_y": suggested_metadata,
        "metadata_xac_nhan": {
            **suggested_metadata,
            "loai_van_ban": suggested_type,
            "tim_email_theo_header": tim_email_mac_dinh,
            "markdown_da_chinh_xac": markdown_da_chinh_xac,
        },
        "loai_van_ban_options": LOAI_VAN_BAN_OPTIONS,
    }
    with open(review_output_path, "w", encoding="utf-8") as f:
        json.dump(review_package, f, ensure_ascii=False, indent=2)

    print(f"    Gợi ý: loai_van_ban={suggested_type!r}, so_hieu={suggested_metadata.get('so_hieu')!r}")
    print(f"    tim_email_theo_header mặc định = {tim_email_mac_dinh}")
    print(f"    markdown_da_chinh_xac mặc định = {markdown_da_chinh_xac} "
          f"({'sẽ dùng thẳng markdown gốc khi generate' if markdown_da_chinh_xac else 'sẽ chạy quy tắc đánh header khi generate'})")
    print(f"    -> Lưu review package: {review_output_path}")
    print(f"    -> Mở file này, sửa 'metadata_xac_nhan' (đặc biệt 'loai_van_ban' và "
          f"'markdown_da_chinh_xac' nếu cần đổi ý), rồi chạy 'generate' để sinh markdown hoàn chỉnh.")
    return review_package


def generate_markdown_for_review(review_output_path: str) -> str:
    """
    BƯỚC 2: SAU KHI đã xác nhận loai_van_ban, sinh markdown hoàn chỉnh dựa
    trên loại ĐÃ XÁC NHẬN (không phải loại gợi ý ban đầu).

    QUAN TRỌNG - đã đổi cách lưu: markdown được ghi ra 1 FILE .md RIÊNG (cùng
    tên với file review nhưng bỏ hậu tố '_review', đuôi '.md') thay vì nhét
    vào trong JSON. Lý do: JSON lưu xuống dòng dưới dạng ký tự thoát '\\n',
    mở bằng text editor thường sẽ thấy cả đoạn markdown dồn thành 1 dòng dài
    đầy '\\n', GẦN NHƯ KHÔNG ĐỌC ĐƯỢC để rà soát. File .md riêng có xuống dòng
    thật, mở bằng bất kỳ text editor/markdown previewer nào cũng đọc bình
    thường - đây chính là file bạn cần SỬA TRỰC TIẾP khi rà soát.

    Chạy lại được nhiều lần (vd sau khi đổi ý loai_van_ban) - mỗi lần chạy sẽ
    SINH LẠI và GHI ĐÈ file .md. Vì vậy: chỉ chạy lệnh này TRƯỚC KHI bắt đầu
    sửa tay file .md - nếu đã sửa tay rồi mà chạy lại 'generate', sẽ MẤT các
    sửa tay đó.
    """
    review_package = json.load(open(review_output_path, encoding="utf-8"))

    ocr_text = review_package["ocr_text"]
    confirmed_metadata = review_package["metadata_xac_nhan"]
    confirmed_type = confirmed_metadata.get("loai_van_ban")

    if confirmed_type not in LOAI_VAN_BAN_OPTIONS:
        raise ValueError(f"loai_van_ban '{confirmed_type}' không nằm trong danh sách cố định "
                          f"{LOAI_VAN_BAN_OPTIONS} - cần xác nhận lại từ dropdown trước khi generate.")

    if confirmed_metadata.get("markdown_da_chinh_xac"):
        # docx đọc trực tiếp bằng python-docx (chính xác tuyệt đối, không cần
        # đoán) hoặc txt/md đã có header thật sẵn - KHÔNG chạy markup_headers
        # (chạy vào sẽ có nguy cơ đội nhầm/đánh trùng header đã đúng).
        final_markdown = ocr_text
        print(f"    markdown_da_chinh_xac=True -> dùng thẳng markdown gốc, KHÔNG chạy quy tắc đánh header.")
    else:
        final_markdown = markup_headers(ocr_text, confirmed_type)

    base_name = Path(review_output_path).stem.replace("_review", "")
    md_path = os.path.join(output_md_folder, base_name + ".md")
    _atomic_write_text(md_path, final_markdown)          

    print(f"    Đã sinh markdown hoàn chỉnh theo loai_van_ban='{confirmed_type}'.")
    print(f"    -> Đã ghi file markdown DỄ ĐỌC: {md_path}")
    print(f"    -> MỞ ĐÚNG FILE .md NÀY (không phải file _review.json) để rà soát/SỬA TRỰC TIẾP, "
          f"rồi chạy 'finalize'.")
    return final_markdown


def finalize_after_review(review_output_path: str, md_output_path: str, chunk_output_path: str):
    """
    BƯỚC 3: đọc markdown từ FILE .md (đã qua 'generate', admin có thể đã sửa
    trực tiếp trong file .md đó) - KHÔNG đọc từ JSON nữa (JSON không phù hợp
    để rà soát/sửa nội dung dài do escape '\\n'). File .md chính là
    'md_output_path' (cùng đường dẫn 'generate' đã ghi ra) - finalize đọc lại
    đúng file đó (giữ nguyên mọi sửa tay), rồi mới chunk.
    """
    review_package = json.load(open(review_output_path, encoding="utf-8"))

    if not os.path.exists(md_output_path):
        raise ValueError(
            f"Chưa có file markdown '{md_output_path}' - cần chạy 'generate' trước "
            f"(sau khi đã xác nhận 'loai_van_ban' đúng) rồi mới 'finalize'."
        )

    final_markdown = open(md_output_path, encoding="utf-8").read()
    confirmed_metadata = normalize_metadata(review_package["metadata_xac_nhan"])
    confirmed_type = confirmed_metadata.get("loai_van_ban")

    if confirmed_type not in LOAI_VAN_BAN_OPTIONS:
        raise ValueError(f"loai_van_ban '{confirmed_type}' không nằm trong danh sách cố định "
                          f"{LOAI_VAN_BAN_OPTIONS} - cần chọn lại từ dropdown.")

    chunks = chunk_markdown(final_markdown, confirmed_metadata)

    # Giữ trạng thái/ID của các đoạn KHÔNG đổi nội dung (kể cả quyết định
    # bi_bo_qua/vo_hieu_hoa cũ của admin); đoạn mới/đã sửa -> 'cho_duyet',
    # chỉ active sau khi admin xác nhận. Đọc-sửa-ghi dưới flock + atomic.
    from chunk_status import merge_with_previous, update_chunk_file
    base_name = Path(chunk_output_path).stem
    stats = {}

    def _merge(old_chunks):
        merged, stats["kept"], stats["pending"], stats["removed"] = \
            merge_with_previous(base_name, chunks, old_chunks if isinstance(old_chunks, list) else [])
        return merged

    update_chunk_file(chunk_output_path, _merge, must_exist=False)

    print(f"    Đã chốt: loai_van_ban={confirmed_type!r}, so_hieu={confirmed_metadata.get('so_hieu')!r}")
    print(f"    -> Đã tạo {len(chunks)} chunks (đọc từ file markdown: {md_output_path})")
    print(f"    -> Giữ nguyên trạng thái {stats['kept']} · chờ duyệt (cho_duyet) {stats['pending']} "
          f"· đoạn cũ bị loại {stats['removed']}")
    print(f"    -> Lưu chunks: {chunk_output_path}")
    return chunks


def prepare_batch_folder():
    txt_files = [f for f in os.listdir(output_txt_folder) if f.lower().endswith(".txt")]
    print(f"Tìm thấy {len(txt_files)} file .txt cần prepare.\n" + "=" * 40)

    da_xu_ly, da_bo_qua = 0, 0
    for filename in txt_files:
        txt_path = os.path.join(output_txt_folder, filename)
        base_name = Path(filename).stem
        review_path = os.path.join(output_md_folder, base_name + "_review.json")

        if os.path.exists(review_path):
            print(f"⏭  Bỏ qua {filename} (đã có _review.json - xóa file đó nếu muốn tạo lại)")
            da_bo_qua += 1
            continue

        print(f"▶ Đang prepare: {filename}")
        try:
            prepare_for_review(txt_path, review_path)
            da_xu_ly += 1
        except Exception as e:
            print(f"❌ Lỗi khi prepare {filename}: {e}")
        print()

    print("=" * 40)
    print(f"ĐÃ PREPARE XONG: {da_xu_ly} file mới, bỏ qua {da_bo_qua} file đã có sẵn.")
    print("⚠️  QUAN TRỌNG: mở TỪNG file '..._review.json' trong thư mục markdown, "
          "kiểm tra/sửa 'metadata_xac_nhan' (đặc biệt 'loai_van_ban') TRƯỚC KHI chạy finalize batch.")


def generate_batch_folder():
    review_files = [f for f in os.listdir(output_md_folder) if f.endswith("_review.json")]
    print(f"Tìm thấy {len(review_files)} file _review.json.")
    print("⚠️  Giả định bạn ĐÃ SOÁT 'loai_van_ban' trong 'metadata_xac_nhan' của từng file trước khi chạy lệnh này.\n" + "=" * 40)

    da_xu_ly, da_bo_qua = 0, 0
    for filename in review_files:
        review_path = os.path.join(output_md_folder, filename)
        base_name = filename[:-len("_review.json")]
        md_path = os.path.join(output_md_folder, base_name + ".md")

        if os.path.exists(md_path):
            print(f"⏭  Bỏ qua {filename} (đã có file .md - xóa file đó nếu muốn sinh lại)")
            da_bo_qua += 1
            continue

        print(f"▶ Đang generate: {filename}")
        try:
            generate_markdown_for_review(review_path)
            da_xu_ly += 1
        except Exception as e:
            print(f"❌ Lỗi khi generate {filename}: {e}")
        print()

    print("=" * 40)
    print(f"ĐÃ GENERATE XONG: {da_xu_ly} file mới, bỏ qua {da_bo_qua} file đã có sẵn.")
    print("⚠️  Nhớ MỞ TỪNG FILE .md (không phải _review.json), sửa trực tiếp nếu cần, "
          "TRƯỚC KHI chạy finalize batch.")


def finalize_batch_folder():
    review_files = [f for f in os.listdir(output_md_folder) if f.endswith("_review.json")]
    print(f"Tìm thấy {len(review_files)} file _review.json cần finalize.")
    print("⚠️  Giả định bạn ĐÃ MỞ VÀ SOÁT hết các file này trước khi chạy lệnh này.\n" + "=" * 40)

    da_xu_ly, da_bo_qua = 0, 0
    for filename in review_files:
        review_path = os.path.join(output_md_folder, filename)
        base_name = filename[:-len("_review.json")]
        md_path = os.path.join(output_md_folder, base_name + ".md")
        chunk_path = os.path.join(output_chunk_folder, base_name + ".json")

        if os.path.exists(chunk_path):
            print(f"⏭  Bỏ qua {filename} (đã có chunk .json - xóa file đó nếu muốn tạo lại)")
            da_bo_qua += 1
            continue

        print(f"▶ Đang finalize: {filename}")
        try:
            finalize_after_review(review_path, md_path, chunk_path)
            da_xu_ly += 1
        except Exception as e:
            print(f"❌ Lỗi khi finalize {filename}: {e}")
        print()

    print("=" * 40)
    print(f"ĐÃ FINALIZE XONG: {da_xu_ly} file mới, bỏ qua {da_bo_qua} file đã có sẵn.")


# ============================================================
# MAIN — điều phối 3 lệnh con
# ============================================================

def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("ocr", "prepare", "generate", "finalize"):
        print(__doc__)
        sys.exit(1)

    command = sys.argv[1]
    path = sys.argv[2] if len(sys.argv) > 2 else None

    if command == "ocr":
        if path:
            ocr_single_file(path)
        else:
            ocr_batch_folder()

    elif command == "prepare":
        if path:
            base_name = Path(path).stem
            review_output_path = os.path.join(output_md_folder, base_name + "_review.json")
            print(f"▶ [prepare] Đang xử lý: {path}")
            prepare_for_review(path, review_output_path)
        else:
            prepare_batch_folder()

    elif command == "generate":
        if path:
            print(f"▶ [generate] Đang xử lý: {path}")
            generate_markdown_for_review(path)
        else:
            generate_batch_folder()

    elif command == "finalize":
        if path:
            base_name = Path(path).stem.replace("_review", "")
            md_output_path = os.path.join(output_md_folder, base_name + ".md")
            chunk_output_path = os.path.join(output_chunk_folder, base_name + ".json")
            print(f"▶ [finalize] Đang xử lý: {path}")
            finalize_after_review(path, md_output_path, chunk_output_path)
        else:
            finalize_batch_folder()


if __name__ == "__main__":
    main()