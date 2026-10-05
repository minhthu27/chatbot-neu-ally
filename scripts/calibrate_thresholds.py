"""Hiệu chỉnh ngưỡng similarity — sinh báo cáo .md + .json. KHÔNG tự cố định.

Calibrate 2 ngưỡng:
  - K2 (duyet_similarity, default 0.88): cặp (câu hỏi cũ, biến thể)
  - K5-b (lien_quan_similarity, default 0.55): cặp (câu hỏi, chunk)

K2 — nguồn cặp:
  - Curated: data/processed/conflict/calibration_pairs.json
  - Auto-gen: 2 câu hỏi FAQ có Jaccard từ 0.5-0.85 (dương) / = 0 (âm)

K5-b — nguồn cặp (auto-gen):
  - Dương: 20 câu hỏi FAQ + chunk top-1 của chính câu đó (similarity_search k=10)
  - Âm:   cùng câu + chunk ngoài top-10 VÀ khác source_file với top-1.
          Deterministic (sha1(q) mod len).

Output:
  data/processed/conflict/calibration_report_<ts>.md
  data/processed/conflict/calibration_report_<ts>.json
"""
import hashlib
import json
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from dotenv import load_dotenv
from langchain_ollama import OllamaEmbeddings

load_dotenv()

BASE = Path(__file__).resolve().parent.parent
CONFLICT = BASE / "data" / "processed" / "conflict"
FAQ_PATH = CONFLICT / "faq_log.json"
PAIRS_PATH = CONFLICT / "calibration_pairs.json"
NORM_CHECK = CONFLICT / "embed_norm_check.json"
VECTOR_DB_PATH = str(BASE / "data" / "processed" / "vectorstore")

OLLAMA_SERVER = os.getenv("OLLAMA_SERVER", "http://10.2.13.58:8037/ollama")
OLLAMA_SECKEY = os.getenv("OLLAMA_SECKEY", "research")
EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:8b-ctx16k")

emb = OllamaEmbeddings(
    base_url=OLLAMA_SERVER, model=EMBED_MODEL,
    client_kwargs={"headers": {"x-ollama-seckey": OLLAMA_SECKEY}},
)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


def _histogram(values, bins=10, lo=0.0, hi=1.0):
    counts = [0] * bins
    w = (hi - lo) / bins
    for v in values:
        idx = min(int((v - lo) / w), bins - 1)
        idx = max(0, idx)
        counts[idx] += 1
    return counts, w


def _render_hist(counts, w, lo):
    lines = []
    maxc = max(counts) or 1
    for i, c in enumerate(counts):
        mark = "█" * int(40 * c / maxc)
        lines.append(f"  [{lo + i*w:.2f}-{lo + (i+1)*w:.2f}] {c:4d} {mark}")
    return "\n".join(lines)


def _suggest_threshold(duong_vals, am_vals):
    """Ngưỡng giữa: max(âm) < min(dương) → tách hoàn toàn → ngưỡng giữa.
    Ngược lại → chồng lấn thật → None."""
    if not duong_vals or not am_vals:
        return None, "Thiếu dữ liệu"
    d_min, d_max = min(duong_vals), max(duong_vals)
    a_min, a_max = min(am_vals), max(am_vals)

    if a_max < d_min:
        # Tách hoàn toàn — ngưỡng giữa 2 mép gần nhau nhất
        suggested = (a_max + d_min) / 2
        return round(suggested, 3), (
            f"Tách hoàn toàn — khe hở {d_min - a_max:.3f} "
            f"giữa âm-max={a_max:.3f} và dương-min={d_min:.3f}"
        )
    else:
        # Chồng lấn thật — khe hở âm (nếu có)
        overlap = d_min - a_max
        return None, (
            f"Chồng lấn thật — âm-max={a_max:.3f} >= dương-min={d_min:.3f} "
            f"(overlap={-overlap:.3f}). Khuyến nghị dùng khớp chuẩn hóa."
        )


def load_pairs():
    if not PAIRS_PATH.exists():
        print(f"⚠️  Chưa có {PAIRS_PATH.name} — chỉ dùng auto-generated.")
        return {"duong": [], "am": []}
    return json.loads(PAIRS_PATH.read_text(encoding="utf-8"))


def auto_pairs_from_faq(faq, max_pairs=20):
    """Auto-gen cặp K2: Jaccard từ >= 0.5-0.85 (dương) / = 0 (âm)."""
    questions = [v.get("question_display", "") for v in faq.values()]
    questions = [q for q in questions if q]
    words = [set(q.lower().split()) for q in questions]

    duong, am = [], []
    for i in range(len(questions)):
        for j in range(i + 1, len(questions)):
            wi, wj = words[i], words[j]
            if not wi or not wj:
                continue
            inter = len(wi & wj)
            union = len(wi | wj)
            jacc = inter / union if union else 0.0
            if 0.5 <= jacc <= 0.85 and questions[i] != questions[j]:
                duong.append({"a": questions[i], "b": questions[j]})
            elif jacc == 0 and len(am) < max_pairs * 2:
                am.append({"a": questions[i], "b": questions[j]})
            if len(duong) >= max_pairs and len(am) >= max_pairs:
                break
        if len(duong) >= max_pairs and len(am) >= max_pairs:
            break
    return duong[:max_pairs], am[:max_pairs]


def auto_pairs_k5b(faq, n_pairs=20):
    """Auto-gen cặp K5-b: (câu hỏi, chunk).

    Dương: chunk top-1 khi similarity_search(q, k=10).
    Âm:   chunk ngoài top-10 VÀ khác source_file với top-1 (tránh trùng
          chủ đề cùng file). Chọn deterministic bằng sha1(q).
    """
    try:
        from langchain_community.vectorstores import FAISS
    except Exception as e:
        print(f"⚠️  Không import được FAISS: {e}")
        return [], []

    if not Path(VECTOR_DB_PATH).is_dir():
        print(f"⚠️  Không có FAISS tại {VECTOR_DB_PATH} — bỏ qua K5-b.")
        return [], []

    print(f"→ Load FAISS để auto-gen cặp K5-b...")
    vs = FAISS.load_local(VECTOR_DB_PATH, embeddings=emb, allow_dangerous_deserialization=True)
    docstore = vs.docstore._dict
    all_ids = list(docstore.keys())
    if not all_ids:
        return [], []

    questions = [v.get("question_display", "") for v in faq.values()]
    questions = [q for q in questions if q][:n_pairs]

    duong, am = [], []
    for q in questions:
        try:
            hits = vs.similarity_search(q, k=10)
        except Exception as e:
            print(f"   ⚠️  similarity_search({q!r}) lỗi: {e}")
            continue
        if not hits:
            continue

        top1 = hits[0]
        top1_cid = top1.metadata.get("chunk_id")
        top1_source = top1.metadata.get("source_file")
        duong.append({"a": q, "b": top1.page_content[:500]})

        # Cặp âm: khác top-10 ID, khác source_file với top-1
        top_ids = {d.metadata.get("chunk_id") for d in hits}
        candidates = [
            cid for cid in all_ids
            if docstore[cid].metadata.get("chunk_id") not in top_ids
            and docstore[cid].metadata.get("source_file") != top1_source
        ]
        if not candidates:
            continue
        # Deterministic: sha1(q) → int → mod len
        h = int(hashlib.sha1(q.encode("utf-8")).hexdigest(), 16)
        pick = candidates[h % len(candidates)]
        am.append({"a": q, "b": docstore[pick].page_content[:500]})

    return duong, am


def compute_pairs(pairs, label, is_query_doc=False):
    """is_query_doc=True: b là chunk (dài) → embed_query cho a, embed_documents cho b.
    is_query_doc=False: cả 2 đều là câu hỏi → embed_query cho cả 2."""
    scores = []
    cache_q = {}
    cache_d = {}
    for p in pairs:
        a, b = p.get("a", ""), p.get("b", "")
        if not a or not b:
            continue
        if a not in cache_q:
            cache_q[a] = np.array(emb.embed_query(a))
        if is_query_doc:
            if b not in cache_d:
                # chunk thường dài → dùng embed_documents cho tốc độ + đúng ngữ nghĩa
                cache_d[b] = np.array(emb.embed_documents([b])[0])
            va, vb = cache_q[a], cache_d[b]
        else:
            if b not in cache_q:
                cache_q[b] = np.array(emb.embed_query(b))
            va, vb = cache_q[a], cache_q[b]
        s = _cosine(va, vb)
        scores.append({"a": a[:80], "b": b[:80], "score": round(s, 4)})
    print(f"  {label}: {len(scores)} cặp")
    return scores


def main():
    if not FAQ_PATH.exists():
        sys.exit(f"❌ Không tìm thấy {FAQ_PATH}")
    faq = json.loads(FAQ_PATH.read_text(encoding="utf-8"))
    print(f"FAQ: {len(faq)} entry")

    # ══════════ K2 ══════════
    curated = load_pairs()
    auto_d, auto_a = auto_pairs_from_faq(faq, max_pairs=20)
    print(f"K2 curated: {len(curated['duong'])} dương + {len(curated['am'])} âm")
    print(f"K2 auto-gen: {len(auto_d)} dương + {len(auto_a)} âm")

    all_duong = curated["duong"] + auto_d
    all_am = curated["am"] + auto_a

    print("\n→ [K2] Tính embedding cho cặp dương...")
    d_scores = compute_pairs(all_duong, "dương")
    print("→ [K2] Tính embedding cho cặp âm...")
    a_scores = compute_pairs(all_am, "âm")

    d_vals = [x["score"] for x in d_scores]
    a_vals = [x["score"] for x in a_scores]
    d_hist, w = _histogram(d_vals, bins=10)
    a_hist, _ = _histogram(a_vals, bins=10)
    k2_suggested, k2_reason = _suggest_threshold(d_vals, a_vals)

    # ══════════ K5-b ══════════
    print("\n→ [K5-b] Auto-gen cặp (câu hỏi, chunk)...")
    k5b_d, k5b_a = auto_pairs_k5b(faq, n_pairs=20)
    print(f"K5-b: {len(k5b_d)} dương + {len(k5b_a)} âm")

    if k5b_d and k5b_a:
        print("→ [K5-b] Tính embedding cho cặp dương...")
        k5b_d_scores = compute_pairs(k5b_d, "dương", is_query_doc=True)
        print("→ [K5-b] Tính embedding cho cặp âm...")
        k5b_a_scores = compute_pairs(k5b_a, "âm", is_query_doc=True)
        k5b_d_vals = [x["score"] for x in k5b_d_scores]
        k5b_a_vals = [x["score"] for x in k5b_a_scores]
        k5b_d_hist, _ = _histogram(k5b_d_vals, bins=10)
        k5b_a_hist, _ = _histogram(k5b_a_vals, bins=10)
        k5b_suggested, k5b_reason = _suggest_threshold(k5b_d_vals, k5b_a_vals)
    else:
        k5b_d_scores, k5b_a_scores = [], []
        k5b_d_vals, k5b_a_vals = [], []
        k5b_d_hist = k5b_a_hist = [0] * 10
        k5b_suggested, k5b_reason = None, "Chưa có cặp — FAISS chưa load hoặc không đủ dữ liệu"

    # ══════════ Norm check ══════════
    norm_check = {}
    if NORM_CHECK.exists():
        norm_check = json.loads(NORM_CHECK.read_text(encoding="utf-8"))

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    report = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "embed_model": EMBED_MODEL,
        "embed_norm": {
            "is_normalized": norm_check.get("is_normalized"),
            "formula_cosine": norm_check.get("formula_for_cosine"),
        },
        "k2_duyet_similarity": {
            "current_default": 0.88,
            "n_duong": len(d_vals),
            "n_am": len(a_vals),
            "duong_stats": {
                "min": round(min(d_vals), 4) if d_vals else None,
                "max": round(max(d_vals), 4) if d_vals else None,
                "mean": round(statistics.mean(d_vals), 4) if d_vals else None,
            },
            "am_stats": {
                "min": round(min(a_vals), 4) if a_vals else None,
                "max": round(max(a_vals), 4) if a_vals else None,
                "mean": round(statistics.mean(a_vals), 4) if a_vals else None,
            },
            "suggested_threshold": k2_suggested,
            "reason": k2_reason,
            "duong_scores": d_scores,
            "am_scores": a_scores,
        },
        "k5b_lien_quan_similarity": {
            "current_default": 0.55,
            "n_duong": len(k5b_d_vals),
            "n_am": len(k5b_a_vals),
            "duong_stats": {
                "min": round(min(k5b_d_vals), 4) if k5b_d_vals else None,
                "max": round(max(k5b_d_vals), 4) if k5b_d_vals else None,
                "mean": round(statistics.mean(k5b_d_vals), 4) if k5b_d_vals else None,
            },
            "am_stats": {
                "min": round(min(k5b_a_vals), 4) if k5b_a_vals else None,
                "max": round(max(k5b_a_vals), 4) if k5b_a_vals else None,
                "mean": round(statistics.mean(k5b_a_vals), 4) if k5b_a_vals else None,
            },
            "suggested_threshold": k5b_suggested,
            "reason": k5b_reason,
            "duong_scores": k5b_d_scores,
            "am_scores": k5b_a_scores,
            "note": "Cặp âm lọc khác source_file với top-1 (tránh cùng file → cùng chủ đề).",
        },
    }

    json_out = CONFLICT / f"calibration_report_{ts}.json"
    json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    md_lines = [
        f"# Báo cáo hiệu chỉnh ngưỡng — {ts}",
        "",
        f"- EMBED_MODEL: `{EMBED_MODEL}`",
        f"- Vector normalized: **{report['embed_norm']['is_normalized']}**",
        f"- Công thức cosine: `{report['embed_norm']['formula_cosine']}`",
        "",
        "---",
        "",
        "## K2 — `duyet_similarity` (default 0.88)",
        "",
        f"- Cặp dương: **{len(d_vals)}** · Cặp âm: **{len(a_vals)}**",
        f"- Dương: min={report['k2_duyet_similarity']['duong_stats']['min']} "
        f"· max={report['k2_duyet_similarity']['duong_stats']['max']} "
        f"· mean={report['k2_duyet_similarity']['duong_stats']['mean']}",
        f"- Âm:   min={report['k2_duyet_similarity']['am_stats']['min']} "
        f"· max={report['k2_duyet_similarity']['am_stats']['max']} "
        f"· mean={report['k2_duyet_similarity']['am_stats']['mean']}",
        "",
        "### Histogram",
        "",
        "Cặp dương:",
        "",
        "```",
        _render_hist(d_hist, w, 0.0),
        "```",
        "",
        "Cặp âm:",
        "",
        "```",
        _render_hist(a_hist, w, 0.0),
        "```",
        "",
        f"### Đề xuất: `{k2_suggested}`",
        f"> {k2_reason}",
        "",
        "**LƯU Ý**: đây là đề xuất. Ngưỡng đang dùng = 0.88 (đã chốt GĐ1).",
        "",
        "---",
        "",
        "## K5-b — `lien_quan_similarity` (default 0.55)",
        "",
        f"- Cặp dương: **{len(k5b_d_vals)}** · Cặp âm: **{len(k5b_a_vals)}**",
        f"- Dương: min={report['k5b_lien_quan_similarity']['duong_stats']['min']} "
        f"· max={report['k5b_lien_quan_similarity']['duong_stats']['max']} "
        f"· mean={report['k5b_lien_quan_similarity']['duong_stats']['mean']}",
        f"- Âm:   min={report['k5b_lien_quan_similarity']['am_stats']['min']} "
        f"· max={report['k5b_lien_quan_similarity']['am_stats']['max']} "
        f"· mean={report['k5b_lien_quan_similarity']['am_stats']['mean']}",
        "",
        "### Histogram",
        "",
        "Cặp dương:",
        "",
        "```",
        _render_hist(k5b_d_hist, w, 0.0),
        "```",
        "",
        "Cặp âm:",
        "",
        "```",
        _render_hist(k5b_a_hist, w, 0.0),
        "```",
        "",
        f"### Đề xuất: `{k5b_suggested}`",
        f"> {k5b_reason}",
        "",
        "**LƯU Ý**: 0.55 là KHỞI ĐIỂM. Chưa bật hành vi tự thay answer.",
        "",
    ]
    md_out = CONFLICT / f"calibration_report_{ts}.md"
    md_out.write_text("\n".join(md_lines), encoding="utf-8")

    print(f"\n✅ Báo cáo: {md_out.relative_to(BASE)}")
    print(f"✅ Số liệu: {json_out.relative_to(BASE)}")
    print(f"\n[K2] dương mean={report['k2_duyet_similarity']['duong_stats']['mean']} "
          f"vs âm mean={report['k2_duyet_similarity']['am_stats']['mean']}")
    print(f"     Đề xuất: {k2_suggested} — {k2_reason}")
    print(f"[K5-b] dương mean={report['k5b_lien_quan_similarity']['duong_stats']['mean']} "
          f"vs âm mean={report['k5b_lien_quan_similarity']['am_stats']['mean']}")
    print(f"     Đề xuất: {k5b_suggested} — {k5b_reason}")


if __name__ == "__main__":
    main()