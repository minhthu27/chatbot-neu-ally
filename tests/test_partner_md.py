"""[partner_md] API đối tác file -> markdown cuối: khóa, bật/tắt, kiểm tra file, job, dọn file tạm, cách ly giữa client.
Không cần Ollama (mock extract_document_metadata). Dùng Flask app tối thiểu, không import api8018."""
import glob
import io
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

from flask import Flask  # noqa: E402
import partner_md as PM  # noqa: E402

KEY, KEY2 = "a" * 48, "b" * 48
CFG = {"integration": {"clients": [
    {"name": "neuai", "key_env": "PK1", "enabled": True},
    {"name": "khac", "key_env": "PK2", "enabled": True}]},
    "partner_markdown": {"enabled": True, "max_mb": 1, "max_docx_unzipped_mb": 1}}


def _docx_bytes():
    import docx
    d = docx.Document()
    d.add_heading("QUY ĐỊNH TEST", 1)
    d.add_paragraph("Điều 1. Phạm vi")
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


class T(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"PK1": KEY, "PK2": KEY2})
        self.env.start()
        self.cfg = {**CFG, "partner_markdown": dict(CFG["partner_markdown"])}
        PM.init(lambda: self.cfg)
        PM._jobs.clear()
        app = Flask(__name__)
        app.register_blueprint(PM.bp)
        self.c = app.test_client()
        import pipeline_pdf as P
        self.mp = mock.patch.object(P, "extract_document_metadata",
                                    lambda t: {"loai_van_ban": "Quy định", "so_hieu": "1/QĐ"})
        self.mp.start()

    def tearDown(self):
        self.mp.stop()
        self.env.stop()

    def post(self, name, data, key=KEY, q=""):
        h = {"X-Client-Key": key} if key else {}
        return self.c.post("/API/RagFile" + q, headers=h,
                           data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")

    def test_auth(self):
        self.assertEqual(self.post("a.txt", b"x", key=None).status_code, 401)
        self.assertEqual(self.post("a.txt", b"x", key="z" * 48).status_code, 401)

    def test_disabled(self):
        self.cfg["partner_markdown"]["enabled"] = False
        self.assertEqual(self.post("a.txt", b"x").status_code, 404)

    def test_rejects(self):
        for name, data, code in [("a.exe", b"x", 415), ("a.doc", b"x", 415), ("a.pdf", b"nope", 415),
                                 ("a.docx", b"nope", 415), ("a.txt", b"", 400), ("a.txt", b"\xff\xfe\x00", 415),
                                 ("a.txt", b"x" * (1024 * 1024 + 5), 413)]:
            self.assertEqual(self.post(name, data).status_code, code, name)
        self.assertEqual(self.c.post("/API/RagFile", headers={"X-Client-Key": KEY}).status_code, 400)

    def test_zip_bomb(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("big", b"0" * (3 * 1024 * 1024))
        r = self.post("a.docx", b.getvalue())
        self.assertEqual(r.get_json()["error"]["code"], "too_large")

    def test_txt_with_header_used_as_is(self):
        txt = "# Quy định\n\n## Điều 1. Phạm vi\nNội dung".encode()
        r = self.post("../../evil.md", txt)
        j = r.get_json()
        self.assertEqual((r.status_code, j["status"]), (200, "done"), j)
        self.assertEqual(j["result"]["markdown"], txt.decode())
        self.assertTrue(j["result"]["markdown_da_chinh_xac"])
        self.assertIn("Phạm vi", r.get_data(as_text=True))                # tiếng Việt không bị escape \\u
        self.assertEqual(j["content_markdown"], txt.decode())          # khung giống /ask
        self.assertEqual(j["meta"]["loai_van_ban"], "Quy định")
        self.assertIn("chưa kiểm tra xung đột", j["result"]["notice"])

    def test_txt_without_header_gets_markup(self):
        r = self.post("a.txt", "Điều 1. Phạm vi\nNội dung".encode())
        md = r.get_json()["result"]["markdown"]
        self.assertIn("# Điều 1", md)

    def test_docx(self):
        r = self.post("a.docx", _docx_bytes())
        j = r.get_json()
        self.assertEqual(j["status"], "done", j)
        self.assertIn("QUY ĐỊNH TEST", j["result"]["markdown"])
        self.assertEqual(j["result"]["metadata"]["loai_van_ban"], "Quy định")

    def test_async_poll_and_isolation(self):
        r = self.post("a.txt", b"# t\nx", q="?wait=0")
        self.assertEqual(r.status_code, 202)
        jid = r.get_json()["job_id"]
        for _ in range(50):
            g = self.c.get(f"/API/RagFile/{jid}", headers={"X-Client-Key": KEY})
            if g.get_json()["status"] == "done":
                break
            time.sleep(0.1)
        self.assertEqual(g.get_json()["status"], "done")
        self.assertEqual(self.c.get(f"/API/RagFile/{jid}", headers={"X-Client-Key": KEY2}).status_code, 404)
        self.assertEqual(self.c.get("/API/RagFile/nope", headers={"X-Client-Key": KEY}).status_code, 404)
        self.assertEqual(self.c.get(f"/API/RagFile/{jid}").status_code, 401)

    def test_tmp_cleaned_and_no_data_written(self):
        before = set(glob.glob(os.path.join(tempfile.gettempdir(), "partner_md_*")))
        self.post("a.txt", b"# t\nx")
        self.assertEqual(set(glob.glob(os.path.join(tempfile.gettempdir(), "partner_md_*"))), before)

    def test_default_is_sync_even_if_slow(self):
        """Mặc định giữ kết nối tới khi xử lý xong (như PDF OCR lâu) rồi trả 200 + markdown, không cần hỏi lại."""
        def slow(path, ext, cfg):
            time.sleep(1.5)
            return {"markdown": "# Da OCR xong", "metadata": {}, "markdown_da_chinh_xac": False}
        with mock.patch.object(PM, "file_to_final_markdown", slow):
            r = self.post("a.txt", b"x")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["result"]["markdown"], "# Da OCR xong")

    def test_wait_timeout_falls_back_to_202(self):
        with mock.patch.object(PM, "file_to_final_markdown", lambda *a: (time.sleep(1.5), {"markdown": "x"})[1]):
            r = self.post("a.txt", b"x", q="?wait=0.2")
            self.assertEqual(r.status_code, 202)
            time.sleep(1.8)

    def test_too_many_pages_413(self):
        with mock.patch.object(PM, "file_to_final_markdown", side_effect=PM.FileRejected("too_many_pages", "x", 413)):
            self.assertEqual(self.post("a.txt", b"x").status_code, 413)

    def test_pdf_ocr_down_fails_fast_503(self):
        import pipeline_pdf as P
        with mock.patch.object(P, "OCR_BACKEND", "qwen3_5"), mock.patch.object(P, "OLLAMA_VISION_SERVER", "http://127.0.0.1:1", create=True):
            t0 = time.time()
            r = self.post("a.pdf", b"%PDF-1.4 x")
        self.assertEqual(r.status_code, 503)
        self.assertEqual(r.get_json()["error"]["code"], "ocr_unavailable")
        self.assertLess(time.time() - t0, 15)

    def test_error_hidden(self):
        with mock.patch.object(PM, "file_to_final_markdown", side_effect=RuntimeError("secret /path")):
            j = self.post("a.txt", b"x").get_json()
        self.assertEqual(j["error"]["code"], "processing_failed")
        self.assertNotIn("secret", str(j))


class TUrl(T):
    """Chế độ URL (MinIO của nền tảng): body JSON giống /ask. Dùng HTTP server cục bộ làm MinIO giả."""

    @classmethod
    def setUpClass(cls):
        import http.server
        import threading

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if self.path == "/ok.md":
                    body = "# Quy định\n\n## Điều 1. Phạm vi\nNội dung".encode()
                elif self.path == "/big.txt":
                    body = b"x" * (1024 * 1024 + 10)
                elif self.path == "/redir.md":
                    self.send_response(302)
                    self.send_header("Location", "http://127.0.0.1:1/x.md")
                    self.end_headers()
                    return
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        cls.host = f"127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        super().setUp()
        self.cfg["partner_markdown"]["allowed_url_hosts"] = [self.host]

    def post_urls(self, docs, key=KEY):
        body = {"context": {"language": "vi", "extra_data": {"document": docs}}, "model_id": "FILE", "prompt": "", "user_id": "u"}
        return self.c.post("/API/RagFile", headers={"X-Client-Key": key}, json=body)

    def u(self, path):
        return f"http://{self.host}{path}"

    def test_url_ok(self):
        r = self.post_urls([{"url": self.u("/ok.md"), "name": "quyche.md"}])
        j = r.get_json()
        self.assertEqual((r.status_code, j["status"]), (200, "done"), j)
        self.assertIn("Điều 1", j["content_markdown"])
        self.assertEqual(j["meta"]["processed_files_count"], 1)
        self.assertEqual(j["meta"]["file_errors"], [])

    def test_url_name_without_ext_uses_url_ext(self):
        j = self.post_urls([{"url": self.u("/ok.md"), "name": "quyche"}]).get_json()
        self.assertEqual(j["status"], "done", j)

    def test_url_host_not_allowed(self):
        r = self.post_urls([{"url": "http://10.9.9.9:9000/a.md", "name": "a.md"}])
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (400, "url_not_allowed"))
        r = self.post_urls([{"url": "file:///etc/passwd", "name": "a.md"}])
        self.assertEqual(r.get_json()["error"]["code"], "url_not_allowed")

    def test_url_404_and_redirect_not_followed(self):
        r = self.post_urls([{"url": self.u("/none.md"), "name": "a.md"}])
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (502, "download_failed"))
        r = self.post_urls([{"url": self.u("/redir.md"), "name": "a.md"}])
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (502, "download_failed"))

    def test_url_too_large(self):
        r = self.post_urls([{"url": self.u("/big.txt"), "name": "big.txt"}])
        self.assertEqual((r.status_code, r.get_json()["error"]["code"]), (413, "too_large"))

    def test_url_multi_partial_success(self):
        r = self.post_urls([{"url": self.u("/ok.md"), "name": "a.md"}, {"url": self.u("/none.md"), "name": "b.md"}])
        j = r.get_json()
        self.assertEqual((r.status_code, j["status"]), (200, "done"))
        self.assertEqual((j["meta"]["processed_files_count"], j["meta"]["failed_files_count"]), (1, 1))
        self.assertEqual(j["meta"]["file_errors"][0]["name"], "b.md")
        r = self.post_urls([{"url": self.u("/none.md"), "name": "a.md"}, {"url": self.u("/none.md"), "name": "b.md"}])
        self.assertEqual(r.get_json()["error"]["code"], "all_files_failed")

    def test_url_bad_body_and_auth(self):
        self.assertEqual(self.post_urls([]).status_code, 400)
        self.assertEqual(self.post_urls([{"name": "x.md"}]).status_code, 400)
        self.cfg["partner_markdown"]["max_urls"] = 1
        self.assertEqual(self.post_urls([{"url": self.u("/ok.md")}] * 2).status_code, 400)
        self.assertEqual(self.post_urls([{"url": self.u("/ok.md"), "name": "a.md"}], key="z" * 48).status_code, 401)


if __name__ == "__main__":
    unittest.main()
