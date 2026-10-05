#!/usr/bin/env python3
"""Chụp ảnh FAQ log để làm mốc so sánh trước/sau GĐ1.

Output (mặc định ở data/processed/conflict/snapshots_faq/):
  faq_<ts>.json  — dữ liệu thô (dict nguyên bản)
  faq_<ts>.md    — bản dễ đọc (mỗi mục 1 heading + citations + warnings)

Không đụng tới faq_log.json gốc. Chạy được trên bản copy.
"""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FAQ_LOG = BASE / "data" / "processed" / "conflict" / "faq_log.json"
OUT_DIR = BASE / "data" / "processed" / "conflict" / "snapshots_faq"


def main() -> int:
    if not FAQ_LOG.exists():
        print(f"❌ Không tìm thấy {FAQ_LOG}", file=sys.stderr)
        return 1

    try:
        data = json.loads(FAQ_LOG.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"❌ Không parse được FAQ log: {e}", file=sys.stderr)
        return 1

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_json = OUT_DIR / f"faq_{ts}.json"
    out_md = OUT_DIR / f"faq_{ts}.md"

    payload = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "source_file": str(FAQ_LOG.relative_to(BASE)),
        "n_items": len(data),
        "items": data,
    }
    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        f"# Snapshot FAQ — {ts}",
        f"",
        f"- Captured at: {payload['captured_at']}",
        f"- Source: `{payload['source_file']}`",
        f"- Số mục: **{payload['n_items']}**",
        f"",
        "---",
        "",
    ]
    for i, (key, item) in enumerate(sorted(data.items()), 1):
        lines.append(f"## {i}. {item.get('question_display') or key}")
        lines.append("")
        lines.append(f"- Key: `{key}`")
        lines.append(f"- Count: {item.get('count', 0)}")
        lines.append(f"- Status: `{item.get('status', 'chua_sua')}`")
        lines.append(f"- Last asked: {item.get('last_asked_at', '—')}")
        lines.append(f"- Last asker: {item.get('last_asker_name', '—')}")
        if item.get("answer_warnings"):
            lines.append(f"- ⚠️ answer_warnings: {len(item['answer_warnings'])}")
            for w in item["answer_warnings"]:
                lines.append(f"    - `{w.get('type')}`: {w.get('message','')}")
        cites = item.get("citations") or []
        if cites:
            lines.append(f"- Citations: {len(cites)}")
            for c in cites:
                lines.append(
                    f"    - `{c.get('chunk_id') or '?'}` | {c.get('source_file') or '?'} "
                    f"| {c.get('dieu') or '?'} | tr.{c.get('trang') or '?'}"
                )
        else:
            lines.append("- Citations: (không có)")
        ans = item.get("last_answer") or ""
        if ans:
            lines.append("")
            lines.append("**Câu trả lời gần nhất:**")
            lines.append("")
            lines.append("> " + ans.replace("\n", "\n> "))
        lines.append("")
        lines.append("---")
        lines.append("")

    out_md.write_text("\n".join(lines), encoding="utf-8")

    print(f"✅ Đã chụp: {out_json.relative_to(BASE)}")
    print(f"✅ Đã chụp: {out_md.relative_to(BASE)}")
    print(f"   n_items = {payload['n_items']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())