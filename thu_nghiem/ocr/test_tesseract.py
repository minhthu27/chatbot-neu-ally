#!/usr/bin/env python3
"""
Test Tesseract vie portable cho pipeline OCR.
Input:  /home/thaop06/chatbot/test_ocr/QD-713.pdf
Output: /home/thaop06/chatbot/test_ocr/output_tesseract/
        - QD-713_tesseract.md
        - QD-713_tesseract_summary.json
"""
import sys, io
if hasattr(sys.stdout, 'buffer'):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import os, json, time, re

INPUT_PDF = "/home/thaop06/chatbot/test_ocr/QD-713.pdf"
OUTPUT_DIR = "/home/thaop06/chatbot/test_ocr/output_tesseract"
OUTPUT_MD = os.path.join(OUTPUT_DIR, "QD-713_tesseract.md")
OUTPUT_JSON = os.path.join(OUTPUT_DIR, "QD-713_tesseract_summary.json")
TESSERACT_CMD = "/home/thaop06/chatbot/tools/tesseract/AppRun"

DPI = 300

KEY_FIELDS = {
    "so_hieu": "713/QĐ-ĐHKTQD",
    "ngay_ban_hanh": "03/6/2025",
    "ten_nguoi_ky": "Phạm Hồng Chương",
    "ngay_sinh_nv_a": "15/11/1966",
    "cccd": "0920660018",
    "nganh": "Nuôi trồng thủy sản",
    "ma_bh": "HC158293061873267",
}

PATTERNS = {
    "so_hieu": [r"713\s*/\s*Q[ĐD][-\s]?[ĐD]HKTQD"],
    "ngay_ban_hanh": [r"ngày\s*0?3\s*tháng\s*6\s*năm\s*2025", r"03/6/2025"],
    "ten_nguoi_ky": [r"Phạm\s+Hồng\s+Chương"],
    "ngay_sinh_nv_a": [r"15/11/1966"],
    "cccd": [r"0920660018"],
    "nganh": [r"Nuôi\s+trồng\s+thủy\s+sản"],
    "ma_bh": [r"HC\s*158293061873267"],
}


def ensure_dir(p): os.makedirs(p, exist_ok=True)

def save_text(text, path):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

def save_json(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def check_fields(text):
    r = {}
    for k, pats in PATTERNS.items():
        r[k] = any(re.search(p, text, re.IGNORECASE) for p in pats)
    return r

def print_table(res):
    print("\n" + "="*60)
    print("📊 KẾT QUẢ SO SÁNH VỚI 7 TRƯỜNG MẤU CHỐT")
    print("="*60)
    print(f"{'Trường':<25} {'Kết quả':<10} {'Mong đợi'}")
    print("-"*60)
    for f, exp in KEY_FIELDS.items():
        status = "✅" if res.get(f) else "❌"
        print(f"{f:<25} {status:<10} {exp}")
    print("="*60)
    ok = sum(res.values())
    print(f"Tổng: {ok}/7")
    return ok


def main():
    print("="*60)
    print("🚀 TEST TESSERACT vie (portable AppRun)")
    print("="*60)

    if not os.path.exists(INPUT_PDF):
        print(f"❌ Không thấy: {INPUT_PDF}")
        sys.exit(1)
    ensure_dir(OUTPUT_DIR)

    import pytesseract
    from pdf2image import convert_from_path

    pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
    print(f"Version: {pytesseract.get_tesseract_version()}")
    print(f"Langs:   {pytesseract.get_languages()}")

    # Convert PDF -> ảnh
    print(f"\n⏳ Convert PDF sang ảnh (DPI={DPI})...")
    t0 = time.time()
    imgs = convert_from_path(INPUT_PDF, dpi=DPI)
    t_conv = time.time() - t0
    print(f"✅ {len(imgs)} trang trong {t_conv:.1f}s")

    # OCR từng trang
    print(f"\n⏳ OCR {len(imgs)} trang với lang=vie...")
    parts = []
    total_chars = 0
    t_ocr_start = time.time()
    per_page = []
    for i, img in enumerate(imgs):
        t0 = time.time()
        txt = pytesseract.image_to_string(img, lang="vie")
        dt = time.time() - t0
        parts.append(f"\n\n===== TRANG {i+1} =====\n\n{txt}")
        total_chars += len(txt)
        per_page.append(round(dt, 2))
        print(f"  - Trang {i+1}: {len(txt):5d} ký tự — {dt:.2f}s")
    t_ocr = time.time() - t_ocr_start
    full_md = "".join(parts)

    save_text(full_md, OUTPUT_MD)
    print(f"\n✅ Đã lưu: {OUTPUT_MD}")

    # So sánh
    res = check_fields(full_md)
    ok = print_table(res)

    summary = {
        "backend": "Tesseract_5.5.0_vie_best",
        "input_file": INPUT_PDF,
        "pages": len(imgs),
        "total_chars": total_chars,
        "convert_time_s": round(t_conv, 2),
        "ocr_time_s": round(t_ocr, 2),
        "total_time_s": round(t_conv + t_ocr, 2),
        "avg_time_per_page_s": round(t_ocr / len(imgs), 2),
        "per_page_seconds": per_page,
        "key_fields_check": res,
        "key_fields_ok": ok,
        "key_fields_total": len(KEY_FIELDS),
        "output_md": OUTPUT_MD,
    }
    save_json(summary, OUTPUT_JSON)
    print(f"✅ Đã lưu: {OUTPUT_JSON}")

    print("\n" + "="*60)
    print("🎉 HOÀN TẤT")


if __name__ == "__main__":
    main()