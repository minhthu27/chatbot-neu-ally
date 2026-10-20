"""Khung kiểm thử đợt xdcheo: dựng SANDBOX tạm cho conflict_detection.

- Mọi đường dẫn dữ liệu (chunk, markdown, manifest, decision_log, embedding cache,
  pending_cross, vectorstore, kho lời nhắc) trỏ vào thư mục tạm -> không ghi dữ liệu
  thật, không phụ thuộc dịch vụ production.
- Embedding giả xác định (bag-of-words băm), LLM giả cấu hình được, rebuild FAISS /
  reload api8018 được ghi lại số lần gọi (hoặc chạy thật với embedding giả).
- Không gọi mạng, không gọi LLM thật.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tempfile
from pathlib import Path
from unittest import mock

import numpy as np

import conflict_detection as cd

DIM = 128


def fake_vec(text: str) -> np.ndarray:
    """Vector xác định: băm từng từ vào DIM chiều, chuẩn hóa L2."""
    v = np.zeros(DIM, dtype=np.float32)
    for w in re.findall(r"\w+", (text or "").lower()):
        v[int(hashlib.md5(w.encode()).hexdigest(), 16) % DIM] += 1.0
    n = np.linalg.norm(v)
    return v / n if n else v


class FakeEmbeddings:
    def embed_documents(self, texts):
        return [fake_vec(t).tolist() for t in texts]

    def embed_query(self, text):
        return fake_vec(text).tolist()

    def __call__(self, text):
        return self.embed_query(text)


def fake_embed_chunks(chunks: list) -> dict:
    return {c["metadata"]["chunk_id"]: fake_vec(c["content"]) for c in chunks}


class Sandbox:
    """Dùng: with Sandbox() as sb: sb.add_doc(...)."""

    def __init__(self, rebuild_that: bool = False):
        self.rebuild_that = rebuild_that   # True: chạy rebuild FAISS thật (embedding giả)
        self.rebuild_calls = 0
        self.reload_calls = 0
        self._patches = []
        self.llm_result = {}               # (new_chunk_id)->dict kết quả llm_analyze_pair

    # ---------- vòng đời ----------
    def __enter__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="xdcheo_sb_"))
        self.chunks_dir = self.tmp / "chunks"
        self.md_dir = self.tmp / "markdown"
        self.conf_dir = self.tmp / "conflict"
        self.vec_dir = self.tmp / "vectorstore"
        for d in (self.chunks_dir, self.md_dir, self.conf_dir):
            d.mkdir(parents=True)
        rep = {
            "output_chunk_folder": self.chunks_dir,
            "output_md_folder": self.md_dir,
            "conflict_folder": self.conf_dir,
            "MANIFEST_PATH": self.conf_dir / "manifest.json",
            "DECISION_LOG_PATH": self.conf_dir / "decision_log.jsonl",
            "EMBEDDING_CACHE_PATH": self.conf_dir / "embedding_cache.pkl",
            "_PENDING_CROSS_FOLDER": self.conf_dir / "pending_cross",
            "REBUILD_LOCK_PATH": self.conf_dir / "rebuild_index.lock",
            "SNAPSHOTS_FOLDER": self.conf_dir / "snapshots",
            "VECTOR_DB_PATH": str(self.vec_dir),
        }
        for name, val in rep.items():
            self._patch_attr(cd, name, val)
        for name in ("_CROSS_REMINDER_PATH",):
            if hasattr(cd, name):
                self._patch_attr(cd, name, self.conf_dir / "cross_reminders.json")
        self._patch_attr(cd, "embed_chunks", fake_embed_chunks)
        self._patch_attr(cd, "get_embeddings_client", lambda: FakeEmbeddings())
        self._patch_attr(cd, "_notify_api8018_reload", self._fake_reload)
        self._patch_attr(cd, "llm_analyze_pair", self._fake_llm)
        if not self.rebuild_that:
            self._patch_attr(cd, "rebuild_production_vectorstore", self._fake_rebuild)
        return self

    def __exit__(self, *exc):
        for obj, name, old in reversed(self._patches):
            setattr(obj, name, old)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _patch_attr(self, obj, name, val):
        self._patches.append((obj, name, getattr(obj, name)))
        setattr(obj, name, val)

    # ---------- giả lập ----------
    def _fake_reload(self):
        self.reload_calls += 1

    def _fake_rebuild(self, force: bool = False):
        self.rebuild_calls += 1

    def _fake_llm(self, new_chunk, old_chunk):
        nid = new_chunk["metadata"]["chunk_id"]
        return self.llm_result.get(nid) or {
            "quan_he": cd.QUAN_HE_KHAC_GIA_TRI,
            "cung_thuc_the": True, "tom_tat": "giả lập", "ly_do": "giả lập",
        }

    # ---------- dữ liệu ----------
    def add_doc(self, base_name: str, contents: list, status: str = "cho_duyet",
                in_manifest: bool = False, md_text: str | None = None,
                manifest_extra: dict | None = None) -> list:
        """Tạo file chunk (+markdown). contents: list[str] hoặc list[(str,status)]."""
        chunks, used = [], set()
        for i, item in enumerate(contents):
            text, st = (item, status) if isinstance(item, str) else item
            md = {"source_file": base_name, "trang_thai": st}
            md["chunk_id"] = cd.stable_chunk_id(base_name, text, used)
            used.add(md["chunk_id"])
            chunks.append({"content": text, "metadata": md})
        (self.chunks_dir / f"{base_name}.json").write_text(
            json.dumps(chunks, ensure_ascii=False, indent=2), encoding="utf-8")
        text_md = md_text if md_text is not None else "\n\n".join(c["content"] for c in chunks)
        (self.md_dir / f"{base_name}.md").write_text(text_md, encoding="utf-8")
        if in_manifest:
            m = cd.load_manifest()
            m[base_name] = {"checksum": cd.compute_checksum(text_md),
                            "trang_thai_van_ban": "active", "cap_nhat_luc": cd._now(),
                            **(manifest_extra or {})}
            cd.save_manifest(m)
        return chunks

    def chunks(self, base_name: str) -> list:
        return json.loads((self.chunks_dir / f"{base_name}.json").read_text(encoding="utf-8"))

    def status_of(self, base_name: str) -> dict:
        return {c["metadata"]["chunk_id"]: c["metadata"].get("trang_thai") for c in self.chunks(base_name)}

    def statuses(self, base_name: str) -> list:
        return [c["metadata"].get("trang_thai") for c in self.chunks(base_name)]

    def manifest(self) -> dict:
        return cd.load_manifest()

    def decision_log(self) -> list:
        p = self.conf_dir / "decision_log.jsonl"
        if not p.exists():
            return []
        return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]

    def snapshot_state(self) -> dict:
        """Ảnh chụp toàn bộ trạng thái dữ liệu để so sánh trước/sau (băm nội dung file)."""
        out = {}
        for p in sorted(self.tmp.rglob("*")):
            if p.is_file() and p.name != "rebuild_index.lock" and not p.name.endswith(".lock"):
                out[str(p.relative_to(self.tmp))] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    def pending_cross(self, base_name: str):
        p = self.conf_dir / "pending_cross" / f"{base_name}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
