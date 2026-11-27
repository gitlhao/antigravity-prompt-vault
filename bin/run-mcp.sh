#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

for py in \
  "/Library/Frameworks/Python.framework/Versions/Current/bin/python3" \
  "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3" \
  "/opt/homebrew/bin/python3" \
  "/usr/local/bin/python3" \
  "$(command -v python3 2>/dev/null || true)" \
  "/usr/bin/python3"; do
  if [ -n "$py" ] && [ -x "$py" ]; then
    exec "$py" "$SCRIPT_DIR/prompt_vault_mcp.py" "$@"
  fi
done

echo "prompt-vault: python3 not found" >&2
exit 1
