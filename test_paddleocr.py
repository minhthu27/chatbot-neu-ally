#!/usr/bin/env python3
"""
Script test PaddleOCR (PP-StructureV3) cho pipeline OCR.
Input: /home/thaop06/chatbot/test_ocr/QD-713.pdf
Output:
  - /home/thaop06/chatbot/test_ocr/output_paddleocr/QD-713_paddleocr.md
  - /home/thaop06/chatbot/test_ocr/output_paddleocr/QD-713_paddleocr_summary.json
"""

# Fix encoding terminal hiển thị tiếng Việt
import sys, io
if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'buffer'):
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

import os
import json
import time
import re
from pathlib import Path

# ============================================================
# CẤU HÌNH
# ============================================================
INPUT_PDF = "/home/thaop06/chatbot/test_ocr/QD-713.pdf"
OUTPUT_DIR = "/home/thaop06/chatbot/test_ocr/output_paddleocr"
OUTPUT_MD = os.path.join(OUTPUT_DIR, "QD-713_paddleocr.md")
OUTPUT_JSON = os.path.join(OUTPUT_DIR, "QD-713_paddleocr_summary.json")

KEY_FIELDS = {
    "so_hieu": "713/QĐ-ĐHKTQD",
    "ngay_ban_hanh": "03/6/2025",
    "ten_nguoi_ky": "Phạm Hồng Chương",
    "ngay_sinh_nv_a": "15/11/1966",
    "cccd": "0920660018",
    "nganh": "Nuôi trồng thủy sản",
    "ma_bh": "HC158293061873267"
}

PATTERNS = {
    "so_hieu": [r"713\s*/\s*Q[ĐD][-\s]?[ĐD]HKTQD", r"713/Q[ĐD]-[ĐD]HKTQD"],
    "ngay_ban_hanh": [r"ngày\s+03\s+tháng\s+6\s+năm\s+2025", r"03/6/2025", r"03-06-2025"],
    "ten_nguoi_ky": [r"Phạm\s+Hồng\s+Chương", r"GS\.TS\s+Phạm\s+Hồng\s+Chương"],
    "ngay_sinh_nv_a": [r"15/11/1966", r"15-11-1966"],
    "cccd": [r"0920660018"],
    "nganh": [r"Nuôi\s+trồng\s+thủy\s+sản"],
    "ma_bh": [r"HC158293061873267", r"HC\s*158293061873267"]
}

# ============================================================
def ensure_dir(path):
    os.makedirs(path, exist_ok=True)

def save_markdown(text, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(f"✅ Đã lưu markdown: {path}")

def save_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"✅ Đã lưu JSON summary: {path}")

def check_key_fields(full_text):
    results = {}
    for field, patterns in PATTERNS.items():
        found = False
        for pat in patterns:
            if re.search(pat, full_text, re.IGNORECASE):
                found = True
                break
        results[field] = found
    return results

def print_comparison_table(results):
    print("\n" + "="*60)
    print("📊 KẾT QUẢ SO SÁNH VỚI 7 TRƯỜNG MẤU CHỐT")
    print("="*60)
    print(f"{'Trường':<25} {'Kết quả':<10} {'Giá trị mong đợi'}")
    print("-"*60)
    for field, expected in KEY_FIELDS.items():
        status = "✅" if results.get(field, False) else "❌"
        print(f"{field:<25} {status:<10} {expected}")
    print("="*60)
    total_ok = sum(results.values())
    print(f"Tổng: {total_ok}/7 trường đúng")
    return total_ok


def extract_page_markdown(page_result):
    """
    Trích markdown từ 1 OCRResult của PP-StructureV3.
    API PaddleOCR 3.x trả về:
      - result.markdown = dict {'markdown_texts': str, 'markdown_images': {...}}
      - result.json     = dict {'res': {'parsing_res_list': [...], ...}}
    Hàm này thử nhiều cách để lấy text, fallback dần.
    """
    # Cách 1: .markdown là str
    md_attr = getattr(page_result, 'markdown', None)
    if isinstance(md_attr, str) and md_attr.strip():
        return md_attr

    # Cách 2: .markdown là dict, lấy key 'markdown_texts'
    if isinstance(md_attr, dict):
        for key in ('markdown_texts', 'markdown', 'text', 'md', 'content'):
            v = md_attr.get(key)
            if isinstance(v, str) and v.strip():
                return v

    # Cách 3: .json -> res -> parsing_res_list (đây là reading order chuẩn)
    js_attr = getattr(page_result, 'json', None)
    if isinstance(js_attr, dict):
        res = js_attr.get('res', js_attr)
        if isinstance(res, dict):
            parsing = res.get('parsing_res_list', [])
            if parsing:
                parts = []
                for block in parsing:
                    if isinstance(block, dict):
                        content = block.get('block_content', '') or block.get('content', '')
                        if content and isinstance(content, str):
                            parts.append(content.strip())
                    elif isinstance(block, str):
                        parts.append(block.strip())
                if parts:
                    return "\n\n".join(parts)

    # Cách 4: .json chứa thẳng 'markdown_texts'
    if isinstance(js_attr, dict):
        for key in ('markdown_texts', 'text'):
            v = js_attr.get(key)
            if isinstance(v, str) and v.strip():
                return v

    # Cách 5: page_result là dict trực tiếp
    if isinstance(page_result, dict):
        for key in ('markdown_texts', 'markdown', 'text', 'content'):
            v = page_result.get(key)
            if isinstance(v, str) and v.strip():
                return v

    # Fallback cuối cùng
    return f"[KHÔNG TRÍCH ĐƯỢC MARKDOWN — kiểu object: {type(page_result).__name__}]"


def debug_dump_first_result(page_result):
    """In ra cấu trúc của result trang đầu để hiểu API (chỉ in 1 lần)."""
    print("\n[DEBUG] Cấu trúc result trang 1:")
    print(f"  - Kiểu: {type(page_result).__name__}")
    attrs = [a for a in dir(page_result) if not a.startswith('_')]
    print(f"  - Thuộc tính: {attrs[:20]}")
    md = getattr(page_result, 'markdown', None)
    if md is not None:
        print(f"  - Kiểu .markdown: {type(md).__name__}")
        if isinstance(md, dict):
            print(f"  - Keys trong .markdown: {list(md.keys())}")
    js = getattr(page_result, 'json', None)
    if js is not None:
        print(f"  - Kiểu .json: {type(js).__name__}")
        if isinstance(js, dict):
            print(f"  - Keys trong .json: {list(js.keys())[:10]}")
            res = js.get('res', {})
            if isinstance(res, dict):
                print(f"  - Keys trong .json.res: {list(res.keys())[:15]}")
    print()


def main():
    print("="*60)
    print("🚀 BẮT ĐẦU TEST PADDLEOCR (PP-StructureV3)")
    print("="*60)

    if not os.path.exists(INPUT_PDF):
        print(f"❌ Không tìm thấy file input: {INPUT_PDF}")
        sys.exit(1)

    ensure_dir(OUTPUT_DIR)

    try:
        from paddleocr import PPStructureV3
        print("✅ Import PPStructureV3 thành công")
    except ImportError as e:
        print(f"❌ Lỗi import: {e}")
        sys.exit(1)

    # ---- INIT ----
    print("\n⏳ Khởi tạo pipeline PP-StructureV3...")
    t_init_start = time.time()
    try:
        pipeline = PPStructureV3(
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=True,
            use_table_recognition=True,
            use_formula_recognition=False,
            use_seal_recognition=False,
            text_recognition_model_name="PP-OCRv5_server_rec",
            lang="vi"
        )
    except Exception as e:
        print(f"❌ Lỗi khởi tạo pipeline: {e}")
        sys.exit(1)
    t_init = time.time() - t_init_start
    print(f"✅ Khởi tạo pipeline xong trong {t_init:.1f}s")

    # ---- PREDICT ----
    print(f"\n⏳ Đang xử lý PDF: {INPUT_PDF}")
    t_pred_start = time.time()
    try:
        results = pipeline.predict(INPUT_PDF)
    except Exception as e:
        print(f"❌ Lỗi khi xử lý PDF: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
    t_pred = time.time() - t_pred_start
    t_total = time.time() - t_init_start

    print(f"\n✅ Inference xong trong {t_pred:.1f}s (init {t_init:.1f}s + predict {t_pred:.1f}s)")

    # ---- TRÍCH MARKDOWN ----
    full_markdown_parts = []
    total_chars = 0
    page_count = 0

    if isinstance(results, list):
        page_count = len(results)
        if page_count > 0:
            debug_dump_first_result(results[0])

        for i, page_result in enumerate(results):
            page_md = extract_page_markdown(page_result)
            full_markdown_parts.append(f"\n\n===== TRANG {i+1} =====\n\n{page_md}")
            total_chars += len(page_md)
            print(f"  - Trang {i+1}: {len(page_md)} ký tự")
    else:
        full_markdown_parts.append(str(results))
        total_chars = len(full_markdown_parts[0])
        page_count = 1

    full_markdown = "".join(full_markdown_parts)

    # ---- LƯU ----
    save_markdown(full_markdown, OUTPUT_MD)

    check_results = check_key_fields(full_markdown)
    total_ok = print_comparison_table(check_results)

    summary = {
        "backend": "PaddleOCR_PP-StructureV3",
        "input_file": INPUT_PDF,
        "pages": page_count,
        "total_chars": total_chars,
        "init_time_s": round(t_init, 2),
        "predict_time_s": round(t_pred, 2),
        "total_time_s": round(t_total, 2),
        "avg_time_per_page_s": round(t_pred / page_count, 2) if page_count > 0 else 0,
        "key_fields_check": check_results,
        "key_fields_ok": total_ok,
        "key_fields_total": len(KEY_FIELDS),
        "output_md": OUTPUT_MD
    }
    save_json(summary, OUTPUT_JSON)

    print("\n" + "="*60)
    print("🎉 HOÀN TẤT TEST PADDLEOCR")
    print("="*60)
    print(f"Markdown: {OUTPUT_MD}")
    print(f"Summary:  {OUTPUT_JSON}")
    print("="*60)


if __name__ == "__main__":
    main()