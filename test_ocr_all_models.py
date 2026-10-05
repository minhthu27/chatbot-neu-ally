"""
Test OCR với nhiều model vision trên Ollama self-host.

Chạy:
    python test_ocr_all_models.py

Kết quả:
    test_ocr/<model>.md          — nội dung OCR của từng model
    test_ocr/_summary.json       — bảng tổng kết (thời gian, số trang OK)
    test_ocr/<model>.md.partial  — file tạm, nếu crash giữa chừng vẫn còn data

Yêu cầu:
    pip install requests pdf2image pillow
    # + poppler-utils (đã có sẵn nếu pipeline_pdf.py chạy được)
"""
import base64
import json
import sys
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path

import requests
from pdf2image import convert_from_path

# ============================================================
# CẤU HÌNH — chỉnh ở đây
# ============================================================
BASE = Path(__file__).resolve().parent
TEST_DIR = BASE / "test_ocr"
PDF_PATH = TEST_DIR / "QD-713.pdf"

OLLAMA_BASE = "http://10.2.13.58:11434"
OLLAMA_GEN  = f"{OLLAMA_BASE}/api/generate"
OLLAMA_TAGS = f"{OLLAMA_BASE}/api/tags"

# Thứ tự test: nhẹ trước, nặng sau. gemma4:26b để CUỐI vì có thể treo server.
MODELS = [
    "qwen3-vl:2b",
    "qwen3-vl:4b",
    "qwen3.5:2b",
    "qwen3.5:4b",
    "gemma3:4b",
    "gemma4:e4b",
    "gemma4:26b",   # ⚠️ 26B — nếu server yếu có thể treo, comment lại nếu cần
]

# Ảnh: 200 DPI + JPEG q=80 + resize max cạnh 1600px
# → giảm ~10x dung lượng so với 300 DPI PNG, tránh quá tải vision context
DPI = 200
JPEG_QUALITY = 80
MAX_DIM = 1600

# Timeout mỗi trang — model 4B thường 20-60s, 26B có thể 3-5 phút
TIMEOUT_PER_PAGE = 420
NUM_PREDICT = 4000   # giới hạn output, tránh runaway generation

PROMPT = """Trích xuất toàn bộ văn bản trong ảnh scan này thành markdown có cấu trúc.

QUY TẮC BẮT BUỘC:
1. Giữ NGUYÊN VĂN mọi số hiệu, ngày tháng, tên người, số Điều/khoản. KHÔNG được sửa, làm tròn, hay đoán nếu không đọc rõ.
2. Bảng biểu: giữ dạng markdown | cột | cột |. Nếu bảng bị cắt qua trang, lặp lại dòng tiêu đề cột.
3. KHÔNG bịa thêm nội dung không có trong ảnh.
4. KHÔNG lặp lại cùng một đoạn văn nhiều lần.
5. Nếu phần nào không đọc được, ghi [không đọc rõ] — KHÔNG đoán.

Chỉ trả về nội dung markdown, không thêm lời giải thích, không bọc trong ```."""


# ============================================================
# HELPER
# ============================================================
def _ts():
    return datetime.now().strftime("%H:%M:%S")


def get_available_models() -> set:
    try:
        r = requests.get(OLLAMA_TAGS, timeout=10)
        r.raise_for_status()
        return {m["name"] for m in r.json().get("models", [])}
    except Exception as e:
        print(f"⚠️  Không lấy được danh sách model từ {OLLAMA_TAGS}: {e}")
        return set()


def pdf_to_images(pdf_path: Path):
    """Convert PDF → list PIL.Image, đã resize cho nhẹ."""
    imgs = convert_from_path(str(pdf_path), dpi=DPI)
    out = []
    for im in imgs:
        im = im.convert("RGB")
        w, h = im.size
        if max(w, h) > MAX_DIM:
            scale = MAX_DIM / max(w, h)
            im = im.resize((int(w * scale), int(h * scale)))
        out.append(im)
    return out


def img_to_b64(im) -> tuple[str, int]:
    buf = BytesIO()
    im.save(buf, "JPEG", quality=JPEG_QUALITY, optimize=True)
    data = buf.getvalue()
    return base64.b64encode(data).decode(), len(data)


def ocr_page(model: str, b64_img: str) -> tuple[str, float, str | None]:
    """Trả về (text, thời_gian_giây, lỗi). text rỗng => (None, t, None)."""
    payload = {
        "model": model,
        "prompt": PROMPT,
        "images": [b64_img],
        "stream": False,
        "think": False,   # tắt thinking mode cho qwen3.5 / qwen3-vl
        "options": {
            "temperature": 0,
            "num_predict": NUM_PREDICT,
        },
    }

    def _post(p):
        t0 = time.time()
        r = requests.post(OLLAMA_GEN, json=p, timeout=TIMEOUT_PER_PAGE)
        return r, time.time() - t0

    r, el = _post(payload)

    # Nếu server không hỗ trợ field "think" → 400, retry không có "think"
    if r.status_code == 400 and "think" in r.text.lower():
        payload.pop("think", None)
        r, el = _post(payload)

    if r.status_code != 200:
        return "", el, f"HTTP {r.status_code}: {r.text[:200]}"

    try:
        data = r.json()
    except Exception as e:
        return "", el, f"Parse JSON lỗi: {e}"

    text = (data.get("response") or "").strip()
    return text, el, None


def test_model(model: str, pages, model_idx: int, total_models: int) -> list[dict]:
    safe = model.replace(":", "_").replace("/", "_")
    final_path = TEST_DIR / f"{safe}.md"
    partial_path = TEST_DIR / f"{safe}.md.partial"

    header_lines = [
        f"# OCR Test — model: {model}",
        f"# File PDF: {PDF_PATH.name} | Tổng trang: {len(pages)}",
        f"# Cấu hình: DPI={DPI} | JPEG q={JPEG_QUALITY} | max_dim={MAX_DIM}px",
        f"# Bắt đầu: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]
    partial_path.write_text("\n".join(header_lines), encoding="utf-8")

    print(f"\n{'=' * 72}")
    print(f"▶ [{model_idx}/{total_models}] Model: {model}  ({_ts()})")
    print(f"{'=' * 72}")

    stats = []
    t_model_start = time.time()

    for i, im in enumerate(pages):
        page_num = i + 1
        b64, size = img_to_b64(im)
        eta_model = ""
        if i > 0:
            avg = (time.time() - t_model_start) / i
            eta_model = f" | ETA model ~{avg * (len(pages) - i) / 60:.1f}ph"
        print(f"  [{_ts()}] Trang {page_num}/{len(pages)} — {size/1024:.0f}KB "
              f"— gửi...{eta_model}", end=" ", flush=True)

        try:
            text, el, err = ocr_page(model, b64)
        except requests.exceptions.Timeout:
            text, el, err = "", TIMEOUT_PER_PAGE, f"Timeout > {TIMEOUT_PER_PAGE}s"
        except Exception as e:
            text, el, err = "", 0.0, f"{type(e).__name__}: {e}"

        if err:
            print(f"❌ {el:.1f}s — {err[:60]}")
            content = f"[LỖI: {err}]"
        elif not text:
            print(f"⚠️  RỖNG — {el:.1f}s")
            content = "[RỖNG: model không trả về nội dung]"
        else:
            flag = " ⚠️ DÀI BẤT THƯỜNG" if len(text) > 15000 else ""
            print(f"✅ {el:.1f}s — {len(text)} ký tự{flag}")
            content = text

        with open(partial_path, "a", encoding="utf-8") as f:
            f.write(f"\n===== TRANG {page_num} ({el:.1f}s) =====\n\n{content}\n")

        stats.append({
            "page": page_num, "time_s": round(el, 1),
            "chars": len(text) if text else 0,
            "img_kb": size // 1024, "err": err,
        })

    total_t = time.time() - t_model_start
    ok_pages = sum(1 for s in stats if s["err"] is None and s["chars"] > 0)
    empty_pages = sum(1 for s in stats if s["err"] is None and s["chars"] == 0)
    err_pages = sum(1 for s in stats if s["err"] is not None)

    with open(partial_path, "a", encoding="utf-8") as f:
        f.write(f"\n\n---\n# TỔNG KẾT: {ok_pages}/{len(pages)} trang OK | "
                f"{empty_pages} rỗng | {err_pages} lỗi\n"
                f"# Tổng thời gian: {total_t:.1f}s "
                f"(TB {total_t/len(pages):.1f}s/trang)\n"
                f"# Tổng ký tự: {sum(s['chars'] for s in stats)}\n")

    if final_path.exists():
        final_path.unlink()
    partial_path.rename(final_path)

    # ✅ TỔNG KẾT TỪNG MODEL — in NGAY, không đợi cuối
    print(f"  ┌─ {model}: {ok_pages}/{len(pages)} OK | "
          f"{empty_pages} rỗng | {err_pages} lỗi")
    print(f"  ├─ Tổng: {total_t:.1f}s | TB {total_t/len(pages):.1f}s/trang "
          f"| {sum(s['chars'] for s in stats):,} ký tự")
    print(f"  └─ Lưu: {final_path.relative_to(BASE)}  ({_ts()})")

    return stats


# ============================================================
# MAIN
# ============================================================
def main():
    TEST_DIR.mkdir(exist_ok=True)

    if not PDF_PATH.exists():
        print(f"❌ Không tìm thấy PDF: {PDF_PATH}")
        print(f"   Hãy đặt file QD-713.pdf vào thư mục: {TEST_DIR}")
        sys.exit(1)

    print(f"📄 PDF      : {PDF_PATH}")
    print(f"📁 Output   : {TEST_DIR}")
    print(f"🌐 Ollama   : {OLLAMA_BASE}  ({_ts()})")
    print(f"🤖 Sẽ test  : {len(MODELS)} model")

    available = get_available_models()
    if available:
        missing = [m for m in MODELS if m not in available]
        if missing:
            print(f"⚠️  Model KHÔNG có trên server (bỏ qua): {missing}")
        models_to_test = [m for m in MODELS if m in available]
    else:
        print("⚠️  Không kiểm tra được danh sách — thử test tất cả.")
        models_to_test = MODELS

    if not models_to_test:
        print("❌ Không có model nào để test.")
        sys.exit(1)

    print(f"\n→ Đang chuyển PDF sang ảnh (DPI={DPI}, max_dim={MAX_DIM})...")
    t0 = time.time()
    pages = pdf_to_images(PDF_PATH)
    print(f"  Xong {len(pages)} trang trong {time.time()-t0:.1f}s  ({_ts()})")

    summary = []
    t_all_start = time.time()
    for idx, model in enumerate(models_to_test, 1):
        try:
            stats = test_model(model, pages, idx, len(models_to_test))
            ok = sum(1 for s in stats if s["err"] is None and s["chars"] > 0)
            empty = sum(1 for s in stats if s["err"] is None and s["chars"] == 0)
            err = sum(1 for s in stats if s["err"] is not None)
            total_t = sum(s["time_s"] for s in stats)
            summary.append({
                "model": model, "pages": len(pages),
                "ok_pages": ok, "empty_pages": empty, "err_pages": err,
                "total_time_s": round(total_t, 1),
                "avg_time_per_page_s": round(total_t / len(pages), 1),
                "total_chars": sum(s["chars"] for s in stats),
            })
        except Exception as e:
            print(f"\n❌ LỖI NGHIÊM TRỌNG khi test {model}: {type(e).__name__}: {e}")
            summary.append({"model": model, "error": str(e)[:300]})

    total_all = time.time() - t_all_start

    summary_path = TEST_DIR / "_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"\n{'=' * 88}")
    print(f"TỔNG KẾT CUỐI ({total_all/60:.1f} phút cho {len(models_to_test)} model)  ({_ts()})")
    print(f"{'=' * 88}")
    print(f"{'Model':<20} {'OK/Trang':<10} {'Rỗng':<6} {'Lỗi':<6} "
          f"{'Tổng(s)':<10} {'TB/trang':<10} {'Ký tự':<10}")
    print("-" * 88)
    for s in summary:
        if "error" in s:
            print(f"❌ {s['model']:<18} LỖI: {s['error'][:50]}")
        else:
            print(f"✅ {s['model']:<18} "
                  f"{s['ok_pages']}/{s['pages']:<8} "
                  f"{s['empty_pages']:<6} "
                  f"{s['err_pages']:<6} "
                  f"{s['total_time_s']:<10} "
                  f"{s['avg_time_per_page_s']:<10} "
                  f"{s['total_chars']:<10,}")
    print(f"\n📄 Summary JSON: {summary_path}")
    print(f"📁 OCR output  : {TEST_DIR}/<model>.md")
    print(f"\n→ So sánh chất lượng với bản gốc QD-713.pdf.")


if __name__ == "__main__":
    main()