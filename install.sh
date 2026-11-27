#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET_PLUGIN_DIR="${HOME}/.gemini/config/plugins/prompt-vault"
DATA_DIR="${HOME}/.gemini/antigravity/plugin_data/prompt-vault"

if [ "$SCRIPT_DIR" != "$TARGET_PLUGIN_DIR" ]; then
  mkdir -p "$TARGET_PLUGIN_DIR"
  cp -R "$SCRIPT_DIR/." "$TARGET_PLUGIN_DIR/"
fi

chmod +x "$TARGET_PLUGIN_DIR/bin/run-mcp.sh" "$TARGET_PLUGIN_DIR/bin/prompt_vault_mcp.py" "$TARGET_PLUGIN_DIR/install.sh"

RESTORED=0
SKIPPED=0
if [ -d "$TARGET_PLUGIN_DIR/prompts" ]; then
  mkdir -p "$DATA_DIR"
  while IFS= read -r -d '' src; do
    rel="${src#$TARGET_PLUGIN_DIR/prompts/}"
    dst="$DATA_DIR/$rel"
    mkdir -p "$(dirname "$dst")"
    if [ ! -e "$dst" ]; then
      cp "$src" "$dst"
      RESTORED=$((RESTORED + 1))
    else
      SKIPPED=$((SKIPPED + 1))
    fi
  done < <(find "$TARGET_PLUGIN_DIR/prompts" -type f -name '*.md' ! -name '.*' -print0)
fi

echo "Prompt Vault 插件已就绪：$TARGET_PLUGIN_DIR"
echo "已恢复 ${RESTORED} 条 Prompt 到 $DATA_DIR（跳过已存在 ${SKIPPED} 条）"
