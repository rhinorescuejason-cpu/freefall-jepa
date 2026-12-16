#!/usr/bin/env bash
set -euo pipefail

# Load Kimi API key safely (never printed)
if [[ -f "$HOME/.config/freefall/kimi.env" ]]; then
  set -a
  source "$HOME/.config/freefall/kimi.env"
  set +a
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
echo "Starting JEPA Skydive Vision Proxy on http://127.0.0.1:8799/v1 ..."
exec python3 "$SCRIPT_DIR/jepa_proxy.py" --upstream "https://api.moonshot.cn/v1" --port 8799
