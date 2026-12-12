#!/usr/bin/env bash
# Build the ZIP for Claude Desktop (Customize → Plugins → Upload): the Claude plugin parts only,
# with .claude-plugin/plugin.json at the archive's top level. Output: dist/second-brain-claude.zip
set -euo pipefail
cd "$(dirname "$0")/.."
out="dist/second-brain-claude.zip"
mkdir -p dist
rm -f "$out"
zip -qr "$out" .claude-plugin/plugin.json skills hooks scripts/claude_hook.py wiki.py README.md LICENSE \
  -x '*/__pycache__/*' '*.pyc' '*.DS_Store'
unzip -l "$out"
