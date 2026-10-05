"""Verify vector qwen3-embedding:8b-ctx16k qua Ollama có L2-normalized không.

Kết quả quyết định công thức quy đổi L2 → cosine ở GĐ1-K5-b:
- Normalized:   cosine = 1 - d²/2
- Not normalized: cosine = 1 - d²/(2·||q||·||d||)  (hoặc phải tự chuẩn hóa)
"""
import os
import sys
import numpy as np
from dotenv import load_dotenv
from langchain_ollama import OllamaEmbeddings

load_dotenv()

OLLAMA_SERVER = os.getenv("OLLAMA_SERVER", "http://10.2.13.58:8037/ollama")
OLLAMA_SECKEY = os.getenv("OLLAMA_SECKEY", "research")
EMBED_MODEL = os.getenv("EMBED_MODEL", "qwen3-embedding:8b-ctx16k")

print(f"EMBED_MODEL = {EMBED_MODEL}")
print(f"OLLAMA_SERVER = {OLLAMA_SERVER}")

emb = OllamaEmbeddings(
    base_url=OLLAMA_SERVER,
    model=EMBED_MODEL,
    client_kwargs={"headers": {"x-ollama-seckey": OLLAMA_SECKEY}},
)

texts = [
    "test",
    "quy chế đào tạo tín chỉ",
    "Bùi Đức Thọ giảng viên NEU",
    "Hiệu trưởng là ai",
]
norms = []
for t in texts:
    v = np.array(emb.embed_query(t))
    n = float(np.linalg.norm(v))
    norms.append(n)
    print(f"  text={t!r:40s}  dim={len(v):5d}  L2_norm={n:.6f}")

mean_n = float(np.mean(norms))
is_normalized = abs(mean_n - 1.0) < 1e-3

print()
if is_normalized:
    print(f"✅ Vector ĐÃ CHUẨN HÓA (mean L2 norm = {mean_n:.6f}).")
    print("   → Công thức quy đổi: cosine = 1 - d²/2  (d = FAISS L2 distance)")
else:
    print(f"⚠️  Vector KHÔNG chuẩn hóa (mean L2 norm = {mean_n:.6f}).")
    print("   → Cần tự chuẩn hóa vector trước khi dùng cosine.")
    print("   → Hoặc công thức: cosine = (A·B) / (|A|·|B|)")
    print("   → FAISS L2 distance có thể KHÔNG quy đổi được trực tiếp.")

# Ghi kết quả vào file để tham khảo
from datetime import datetime, timezone
from pathlib import Path
out = Path("data/processed/conflict/embed_norm_check.json")
out.parent.mkdir(parents=True, exist_ok=True)
import json
out.write_text(json.dumps({
    "captured_at": datetime.now(timezone.utc).isoformat(),
    "embed_model": EMBED_MODEL,
    "ollama_server": OLLAMA_SERVER,
    "dim": len(v),
    "sample_norms": norms,
    "mean_norm": mean_n,
    "is_normalized": is_normalized,
    "formula_for_cosine": "1 - d*d/2" if is_normalized else "unknown (must self-normalize)",
}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"\n→ Đã ghi kết quả: {out}")