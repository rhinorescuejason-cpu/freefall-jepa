#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 /path/to/freefall"
  echo "Applies Freefall-JEPA reliability & token-saving upgrades to an upstream walidboulanouar/freefall clone."
  exit 1
fi

TARGET="$(cd "$1" && pwd)"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
PATCH="$REPO_ROOT/patches/freefall-jepa.patch"
TEST_SRC="$REPO_ROOT/patches/test_local_upgrades.py"
MEM_SRC="$REPO_ROOT/patches/memory.py"

if [[ ! -f "$TARGET/src/freefall/brain/loop.py" ]]; then
  echo "Error: $TARGET does not look like a walidboulanouar/freefall repository."
  exit 1
fi

echo "==> Checking patch compatibility on $TARGET ..."
git -C "$TARGET" apply --check "$PATCH"

echo "==> Applying Freefall-JEPA patch ..."
git -C "$TARGET" apply "$PATCH"
cp "$MEM_SRC" "$TARGET/src/freefall/brain/memory.py"
cp "$TEST_SRC" "$TARGET/tests/test_local_upgrades.py"

echo "==> Done! Next steps inside $TARGET:"
echo "    1. Rebuild macOS app:   make app   (or make app-stable to keep macOS TCC permissions)"
echo "    2. Run regression tests: PYTHONPATH=tests ./.venv/bin/python -m pytest tests/test_local_upgrades.py"
echo "    3. Put your key in ~/.config/freefall/gemini.env (or kimi.env) and launch Freefall.app!"
