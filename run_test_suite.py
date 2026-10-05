"""
Chạy toàn bộ bộ câu hỏi test trong test_questions.csv, gọi tới API /ask của
api8018_test.py đang chạy thật (port 8923), ghi kết quả ra file Excel để
xem/đối chiếu trước khi merge vào api8018.py chính thức.

Cách dùng (chạy TRÊN SERVER, cùng lúc với api8018_test.py đang chạy ở tab khác):
    python run_test_suite.py

Tuỳ chọn:
    python run_test_suite.py --url http://localhost:8923/ask --delay 1.0
    python run_test_suite.py --csv test_questions_v2.csv --out ket_qua_v2.xlsx

Cài đặt (nếu chưa có): pip install requests openpyxl
"""

import argparse
import csv
import os
import time
import uuid
from pathlib import Path

import requests
import pandas as pd

BASE = Path(__file__).resolve().parent


# ============================================================
# NẠP CÂU HỎI
# ============================================================
def load_questions(csv_path: str) -> list[dict]:
    """Đọc CSV câu hỏi. Cột bắt buộc: Cau_hoi. Các cột khác (STT, Nhom,
    Do_kho) là tuỳ chọn - tự sinh giá trị mặc định nếu thiếu để không
    vỡ khi CSV được soạn đơn giản."""
    with open(csv_path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for i, r in enumerate(rows, 1):
        r.setdefault("STT", str(i))
        r.setdefault("Nhom", "Khac")
        r.setdefault("Do_kho", "Khac")
        if not r.get("Cau_hoi"):
            raise ValueError(f"Dòng {i} trong {csv_path} thiếu cột 'Cau_hoi'")
    return rows


# ============================================================
# GỌI API 1 CÂU
# ============================================================
def ask_one(url: str, api_key: str, question: str, session_id: str,
            timeout: int = 90, retry_on_timeout: int = 1) -> dict:
    """Gọi 1 câu hỏi tới /ask. KHÔNG raise exception - mọi lỗi (timeout,
    mất kết nối, lỗi server) đều được ghi lại thành field 'error' riêng
    để không làm gãy cả batch giữa chừng.

    retry_on_timeout: chỉ retry khi TIMEOUT (server đang swap model, thử
    lại sau vài giây thường qua). KHÔNG retry khi HTTP 4xx/5xx vì retry
    cũng ra kết quả y hệt."""
    headers = {"Content-Type": "application/json"}
    if api_key:
        # api8018_test.py đã tắt @require_auth -> header này không bắt buộc,
        # nhưng gửi kèm nếu có để tương thích ngược khi merge vào api8018.py.
        headers["X-API-Key"] = api_key

    attempt = 0
    last_error = ""
    while attempt <= retry_on_timeout:
        t0 = time.time()
        try:
            resp = requests.post(
                url, headers=headers,
                json={"prompt": question, "session_id": session_id},
                timeout=timeout,
            )
            elapsed_ms = (time.time() - t0) * 1000
            if resp.status_code == 200:
                data = resp.json()
                return {
                    "answer": data.get("content_markdown", ""),
                    "citations": data.get("citations", []) or [],
                    "response_time_ms": round(
                        data.get("meta", {}).get("response_time_ms", elapsed_ms), 1
                    ),
                    "http_status": resp.status_code,
                    "error": "",
                }
            # HTTP != 200: KHÔNG retry, ghi rõ lỗi
            return {
                "answer": "",
                "citations": [],
                "response_time_ms": round(elapsed_ms, 1),
                "http_status": resp.status_code,
                "error": f"HTTP {resp.status_code}: {resp.text[:300]}",
            }
        except requests.exceptions.Timeout:
            last_error = f"TIMEOUT sau {timeout}s"
        except requests.exceptions.ConnectionError as e:
            # Server chưa chạy hoặc port sai -> KHÔNG retry vô ích
            return {
                "answer": "", "citations": [],
                "response_time_ms": round((time.time() - t0) * 1000, 1),
                "http_status": None,
                "error": f"ConnectionError: {e} "
                         f"(kiểm tra api8018_test.py đang chạy đúng port chưa?)",
            }
        except Exception as e:
            last_error = f"{type(e).__name__}: {e}"
        attempt += 1
        if attempt <= retry_on_timeout:
            print(f"    ↻ Lỗi tạm thời ({last_error}), thử lại lần {attempt}...")
            time.sleep(2.0)

    return {
        "answer": "", "citations": [],
        "response_time_ms": timeout * 1000,
        "http_status": None,
        "error": last_error,
    }


# ============================================================
# FORMAT CITATION ĐỂ GHI VÀO EXCEL
# ============================================================
def _format_citations(citations: list) -> str:
    """Gộp citations thành chuỗi 'source_file#chunk_id (điều X)' - để nhìn
    nhanh trong Excel biết câu trả lời lấy từ chunk nào, phục vụ debug
    trước khi merge."""
    if not citations:
        return ""
    parts = []
    for c in citations:
        sf = c.get("source_file") or "?"
        cid = c.get("chunk_id") or "?"
        dieu = c.get("dieu")
        parts.append(f"{sf}#{cid}" + (f" (điều {dieu})" if dieu else ""))
    return " | ".join(parts)


# ============================================================
# MAIN
# ============================================================
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=str(BASE / "test_questions.csv"))
    # Port mặc định khớp api8018_test.py (app.run(..., port=8923))
    ap.add_argument("--url", default="http://localhost:8018/ask")
    ap.add_argument("--api-key", default=None,
                    help="Tùy chọn - đọc từ .env (API_AUTH_TOKEN) nếu không truyền. "
                         "api8018_test.py đã tắt auth nên có thể bỏ qua.")
    ap.add_argument("--delay", type=float, default=0.5,
                    help="Giây nghỉ giữa các câu, tránh dồn tải GPU dùng chung")
    ap.add_argument("--out", default=str(BASE / "ket_qua_test.xlsx"))
    ap.add_argument("--timeout", type=int, default=90,
                    help="Timeout mỗi request (giây)")
    ap.add_argument("--new-session-per-question", action="store_true", default=True,
                    help="Mỗi câu 1 session riêng (mặc định) - tránh câu trước "
                         "ảnh hưởng câu sau qua follow-up")
    args = ap.parse_args()

    # API key là TÙY CHỌN - api8018_test.py đã tắt auth. Chỉ đọc để tương
    # thích nếu sau này bật lại.
    api_key = args.api_key
    if not api_key:
        try:
            from dotenv import load_dotenv
            load_dotenv()
            api_key = os.getenv("API_AUTH_TOKEN") or ""
        except ImportError:
            api_key = ""
    if not api_key:
        print("ℹ️  Không có API_AUTH_TOKEN - tiếp tục không kèm header auth "
              "(api8018_test.py đã tắt @require_auth, không sao).")

    if not Path(args.csv).exists():
        print(f"❌ Không tìm thấy file câu hỏi: {args.csv}")
        return

    questions = load_questions(args.csv)
    print(f"Đã nạp {len(questions)} câu hỏi từ {args.csv}")
    print(f"URL       : {args.url}")
    print(f"Output    : {args.out}")
    print(f"Delay     : {args.delay}s giữa các câu")
    print("-" * 70)

    results = []
    n_ok = n_err = 0
    t_batch_start = time.time()

    for i, row in enumerate(questions, 1):
        stt = row["STT"]
        nhom = row["Nhom"]
        do_kho = row["Do_kho"]
        cau_hoi = row["Cau_hoi"]

        print(f"[{i}/{len(questions)}] ({nhom}/{do_kho}) {cau_hoi[:70]}")

        session_id = str(uuid.uuid4()) if args.new_session_per_question else "batch_session"
        result = ask_one(args.url, api_key, cau_hoi, session_id,
                         timeout=args.timeout)

        if result["error"]:
            n_err += 1
            print(f"    ✗ {result['error'][:120]}")
        else:
            n_ok += 1
            preview = result["answer"].replace("\n", " ")[:100]
            print(f"    ✓ {result['response_time_ms']:.0f}ms, "
                  f"{len(result['citations'])} citations | {preview}...")

        results.append({
            "STT": stt,
            "Nhom": nhom,
            "Do_kho": do_kho,
            "Cau_hoi": cau_hoi,
            "Cau_tra_loi": result["answer"],
            "Citations": _format_citations(result["citations"]),
            "So_citation": len(result["citations"]),
            "Thoi_gian_s": round(result["response_time_ms"] / 1000, 3),
            "HTTP_status": result["http_status"],
            "Error": result["error"],
        })

        time.sleep(args.delay)

    # ----- Xuất Excel -----
    df = pd.DataFrame(results)

    # Sheet 1: từng câu
    sheet1 = df.copy()

    # Sheet 2: tóm tắt theo nhóm + độ khó
    summary_rows = []
    for (nhom, do_kho), grp in df.groupby(["Nhom", "Do_kho"]):
        summary_rows.append({
            "Nhom": nhom,
            "Do_kho": do_kho,
            "So_cau": len(grp),
            "So_loi": int((grp["Error"] != "").sum()),
            "TB_thoi_gian_s": round(grp["Thoi_gian_s"].mean(), 2),
            "Max_thoi_gian_s": round(grp["Thoi_gian_s"].max(), 2),
            "TB_citation": round(grp["So_citation"].mean(), 2),
        })
    sheet2 = pd.DataFrame(summary_rows).sort_values(["Nhom", "Do_kho"])

    try:
        with pd.ExcelWriter(args.out, engine="openpyxl") as writer:
            sheet1.to_excel(writer, index=False, sheet_name="Ket qua test")
            sheet2.to_excel(writer, index=False, sheet_name="Tom tat")
        print(f"\n✅ Đã lưu {len(results)} kết quả vào: {args.out}")
    except Exception as e:
        # Nếu ghi Excel lỗi (thiếu openpyxl), fallback CSV để không mất dữ liệu
        csv_fallback = str(Path(args.out).with_suffix(".csv"))
        sheet1.to_csv(csv_fallback, index=False, encoding="utf-8-sig")
        print(f"⚠️  Ghi Excel lỗi ({e}) - đã lưu CSV tạm tại {csv_fallback}")

    # ----- Tóm tắt console -----
    total_s = time.time() - t_batch_start
    print("\n" + "=" * 70)
    print("TÓM TẮT")
    print("=" * 70)
    print(f"Tổng số câu       : {len(results)}")
    print(f"Thành công        : {n_ok}")
    print(f"Lỗi               : {n_err}")
    print(f"Thời gian trung bình/câu: {df['Thoi_gian_s'].mean():.2f}s "
          f"(max {df['Thoi_gian_s'].max():.2f}s)")
    print(f"Tổng thời gian batch   : {total_s:.0f}s")
    if n_ok:
        df_ok = df[df["Error"] == ""]
        print(f"Citation TB (câu OK)   : {df_ok['So_citation'].mean():.1f}")
    print()
    if not sheet2.empty:
        print("Theo nhóm/độ khó:")
        print(sheet2.to_string(index=False))


if __name__ == "__main__":
    main()