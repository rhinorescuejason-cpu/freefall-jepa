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
BRAIN_MODULES=(blackboard.py experience.py file_finder.py harness.py memory.py)

if [[ ! -f "$TARGET/src/freefall/brain/loop.py" ]]; then
  echo "Error: $TARGET does not look like a walidboulanouar/freefall repository."
  exit 1
fi

echo "==> Checking patch compatibility on $TARGET ..."
git -C "$TARGET" apply --check "$PATCH"

echo "==> Applying Freefall-JEPA v0.9.1 Goal-JEPA Harness patch ..."
git -C "$TARGET" apply "$PATCH"
for mod in "${BRAIN_MODULES[@]}"; do
  cp "$REPO_ROOT/patches/$mod" "$TARGET/src/freefall/brain/$mod"
done
cp "$TEST_SRC" "$TARGET/tests/test_local_upgrades.py"

echo "==> Done! Next steps inside $TARGET:"
echo "    1. Rebuild macOS app:   FREEFALL_LOCAL_SIGN=1 app/scripts/bundle.sh   (keeps macOS TCC permissions across rebuilds)"
echo "    2. Run regression tests: PYTHONPATH=src ./.venv/bin/python -c 'import tests.test_local_upgrades as t; [getattr(t,k)() for k in dir(t) if k.startswith(\"test_\")]; print(\"ALL PASSED\")'"
echo "    3. Enable Goal-JEPA Harness in ~/.config/freefall/config.toml (harness = true, harness_intent_gate = true, harness_replan = true)"
echo "    4. Put your key in ~/.config/freefall/gemini.env (or kimi.env) and launch Freefall.app (Option+F for silent centered command bar)!"

# Polite, opt-in GitHub star prompt (interactive TTY only; never runs in CI or without explicit user confirmation).
if [[ -t 0 && -z "${CI:-}" ]]; then
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    printf '\nEnjoying Freefall-JEPA? Star rhinorescuejason-cpu/freefall-jepa on GitHub? [y/N] '
    read -r _star_reply || _star_reply=""
    if [[ "$_star_reply" =~ ^[Yy]$ ]]; then
      gh api -X PUT /user/starred/rhinorescuejason-cpu/freefall-jepa >/dev/null 2>&1 && echo "Thanks for starring!" || true
    fi
  else
    printf '\nIf Freefall-JEPA helps you, consider starring it on GitHub: https://github.com/rhinorescuejason-cpu/freefall-jepa\n'
  fi
fi
