"""So sánh FAQ log trước/sau GĐ1 theo KEY (không so len).

Usage:
  python scripts/diff_faq_snapshot.py [--before PATH] [--after PATH]

Default:
  --before = ../chatbot/data/processed/conflict/faq_log.json  (MAIN, baseline 218)
  --after  = ./data/processed/conflict/faq_log.json           (current)

Quy tắc:
  🔴 Key mất ở current
  🔴 last_answer current chứa SĐT/email thật KHÔNG có trong baseline
  🟡 Key có nhưng citations rỗng (baseline có)
  ℹ️  Status đổi
  ℹ️  Key mới ở current

Exit 1 nếu có ≥ 1 🔴.
"""
import argparse
import json
import re
import sys
from pathlib import Path

PHONE_RE = re.compile(r"(?<!\d)0\d{8,10}(?!\d)")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]*[\w-]")


def load(path):
    p = Path(path)
    if not p.exists():
        sys.exit(f"❌ Không tìm thấy {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def extract_pii(text):
    if not text:
        return set(), set()
    phones = set(PHONE_RE.findall(text))
    emails = set(EMAIL_RE.findall(text))
    return phones, emails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--before", default="../chatbot/data/processed/conflict/faq_log.json")
    ap.add_argument("--after", default="data/processed/conflict/faq_log.json")
    args = ap.parse_args()

    before = load(args.before)
    after = load(args.after)
    print(f"BEFORE: {args.before} ({len(before)} entries)")
    print(f"AFTER : {args.after} ({len(after)} entries)")

    rows = []          # (key, trước, sau, change, mark)
    n_red = n_yellow = n_info = 0

    # Baseline PII pool (để biết SĐT/email nào là "thật", đã biết)
    baseline_phones, baseline_emails = set(), set()
    for v in before.values():
        p, e = extract_pii(v.get("last_answer") or "")
        baseline_phones |= p
        baseline_emails |= e

    keys = sorted(set(before) | set(after))
    for k in keys:
        b = before.get(k)
        a = after.get(k)

        if b is None:  # key mới ở current
            rows.append((k, "—", "có", "Key mới ở current", "ℹ️"))
            n_info += 1
            continue

        if a is None:  # key mất
            rows.append((k, "có", "—", "Key MẤT ở current", "🔴"))
            n_red += 1
            continue

        # Citations
        b_cite = bool(b.get("citations"))
        a_cite = bool(a.get("citations"))
        if b_cite and not a_cite:
            rows.append((k, f"cite={len(b.get('citations') or [])}", "cite=0",
                         "Mất citations", "🟡"))
            n_yellow += 1

        # PII leak
        a_phones, a_emails = extract_pii(a.get("last_answer") or "")
        leak_p = a_phones - baseline_phones
        leak_e = a_emails - baseline_emails
        if leak_p or leak_e:
            detail = []
            if leak_p: detail.append(f"SĐT mới: {sorted(leak_p)}")
            if leak_e: detail.append(f"Email mới: {sorted(leak_e)}")
            rows.append((k, "—", "—", "PII mới: " + "; ".join(detail), "🔴"))
            n_red += 1

        # Status
        b_st = b.get("status", "chua_sua")
        a_st = a.get("status", "chua_sua")
        if b_st != a_st:
            rows.append((k, b_st, a_st, f"Status đổi", "ℹ️"))
            n_info += 1

    # In bảng
    print()
    print(f"{'Key':<55} | {'Trước':<12} | {'Sau':<12} | Thay đổi")
    print("-" * 130)
    for k, b, a, change, mark in rows:
        kk = (k[:52] + "...") if len(k) > 55 else k
        print(f"{mark} {kk:<53} | {b:<12} | {a:<12} | {change}")

    print()
    print(f"Tổng kết: 🔴={n_red}  🟡={n_yellow}  ℹ️={n_info}")
    if n_red > 0:
        print("❌ FAIL (có 🔴)")
        sys.exit(1)
    print("✅ PASS (không có 🔴)")


if __name__ == "__main__":
    main()