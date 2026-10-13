"""
Chẩn đoán markitdown-ocr: bọc (wrap) client OpenAI để GHI LẠI mọi yêu cầu
thực sự được gửi đi - trả lời dứt khoát câu hỏi "plugin có gọi model không,
hay điều kiện kích hoạt OCR bên trong nó chưa bao giờ đúng".

Cài đặt: giống test_markitdown_ocr.py (markitdown[pdf], markitdown-ocr, openai, pymupdf)

Cách dùng: giống hệt test_markitdown_ocr.py, chỉ thêm log chi tiết.
"""

import argparse
import tempfile
import time
from pathlib import Path


def parse_page_ranges(spec, total_pages):
    if not spec:
        return list(range(total_pages))
    result = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-")
            result.update(range(int(a) - 1, int(b)))
        else:
            result.add(int(part) - 1)
    return sorted(p for p in result if 0 <= p < total_pages)


def extract_pages_to_temp_pdf(pdf_path, pages_0indexed):
    import pymupdf
    doc = pymupdf.open(pdf_path)
    new_doc = pymupdf.open()
    for i in pages_0indexed:
        new_doc.insert_pdf(doc, from_page=i, to_page=i)
    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    new_doc.save(tmp.name)
    new_doc.close()
    doc.close()
    return tmp.name


class LoggingChatCompletions:
    """Bọc quanh client.chat.completions.create() - in ra MỌI lời gọi thật
    sự được gửi tới Ollama, để biết chắc plugin có gọi hay không."""
    def __init__(self, real_completions):
        self._real = real_completions
        self.call_count = 0

    def create(self, *args, **kwargs):
        self.call_count += 1
        model = kwargs.get("model", "?")
        messages = kwargs.get("messages", [])
        has_image = any(
            isinstance(m.get("content"), list) and
            any(part.get("type") == "image_url" for part in m["content"] if isinstance(part, dict))
            for m in messages
        )
        print(f"    >>> [GỌI THẬT #{self.call_count}] model={model}, "
              f"số message={len(messages)}, có ảnh={has_image}")
        t0 = time.time()
        try:
            result = self._real.create(*args, **kwargs)
            content_preview = ""
            try:
                content_preview = result.choices[0].message.content[:150]
            except Exception:
                pass
            print(f"    <<< [PHẢN HỒI #{self.call_count}] {time.time()-t0:.1f}s, "
                  f"preview: {content_preview!r}")
            return result
        except Exception as e:
            print(f"    <<< [LỖI #{self.call_count}] {time.time()-t0:.1f}s: {e}")
            raise


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_path")
    ap.add_argument("--host", default="http://10.2.13.58:11434")
    ap.add_argument("--model", default="gemma4:26b")
    ap.add_argument("--pages", default="1")
    ap.add_argument("--output", default="output/markitdown_ocr_debug.md")
    args = ap.parse_args()

    from openai import OpenAI
    from markitdown import MarkItDown
    import pymupdf

    llm_client = OpenAI(base_url=f"{args.host}/v1", api_key="ollama-fake-key")

    # GẮN LOGGER vào đúng chỗ markitdown-ocr sẽ gọi
    logger = LoggingChatCompletions(llm_client.chat.completions)
    llm_client.chat.completions = logger

    doc_tmp = pymupdf.open(args.pdf_path)
    total_pages = len(doc_tmp)
    doc_tmp.close()

    pages_0indexed = parse_page_ranges(args.pages, total_pages)
    pdf_to_convert = extract_pages_to_temp_pdf(args.pdf_path, pages_0indexed)
    print(f"Test với {len(pages_0indexed)} trang: {[p+1 for p in pages_0indexed]}")

    md = MarkItDown(enable_plugins=True, llm_client=llm_client, llm_model=args.model)

    print(f"\nĐang convert (model={args.model})...")
    t0 = time.time()
    result = md.convert(pdf_to_convert)
    print(f"\n✅ Xong ({time.time()-t0:.1f}s)")
    print(f"TỔNG SỐ LẦN GỌI MODEL THẬT: {logger.call_count}")

    if logger.call_count == 0:
        print("\n=> KẾT LUẬN: plugin KHÔNG hề gọi model - lỗi nằm ở điều kiện "
              "kích hoạt OCR bên trong markitdown-ocr (bug/điều kiện phía plugin), "
              "không phải do Ollama hay cách cấu hình client.")
    else:
        print("\n=> KẾT LUẬN: plugin CÓ gọi model - nếu kết quả vẫn rỗng, vấn đề "
              "nằm ở cách plugin xử lý/parse phản hồi từ Ollama (có thể do khác "
              "biệt format response giữa Ollama và OpenAI thật).")

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(result.markdown, encoding="utf-8")
    print(f"Đã lưu: {out_path}")

    Path(pdf_to_convert).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
