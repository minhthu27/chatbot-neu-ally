#!/usr/bin/env bash
# Chạy toàn bộ unit tests (không cần Ollama).
set -e
cd "$(dirname "$0")/.."
echo "=== Unit tests (không cần Ollama) ==="
python -m unittest discover -s tests -t . -p "test_*.py" -v
echo ""
echo "✅ Tất cả unit tests PASS"
echo ""
echo "→ Chạy E2E test riêng (cần Ollama): bash tests/test_e2e_g12.sh"