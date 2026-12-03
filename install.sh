#!/usr/bin/env bash
# Mistry 1.0 Installer
# Usage (remote): curl -fsSL https://raw.githubusercontent.com/Mistryai/Mistry/main/install.sh | bash
# Usage (local):  bash install.sh
set -euo pipefail

MISTRY_HOME="${MISTRY_HOME:-$HOME/.local/share/mistry}"
MISTRY_BIN_DIR="${MISTRY_BIN_DIR:-$HOME/.local/bin}"
MISTRY_REPO_URL="${MISTRY_REPO_URL:-https://github.com/Mistryai/Mistry.git}"
MISTRY_BRANCH="${MISTRY_BRANCH:-main}"

echo "=========================================="
echo "  Mistry 1.0 — Engineering Agent Harness  "
echo "=========================================="

if ! command -v python3 >/dev/null 2>&1; then
  echo "Error: python3 (>= 3.10) is required." >&2
  exit 1
fi

if ! command -v node >/dev/null 2>&1; then
  echo "Error: Node.js (>= 20) is required." >&2
  exit 1
fi

SCRIPT_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
  SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
fi

if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/pyproject.toml" ]; then
  SRC_DIR="$SCRIPT_DIR"
  echo "Installing from local source: $SRC_DIR"
else
  SRC_DIR="$MISTRY_HOME/src"
  mkdir -p "$MISTRY_HOME"
  if [ -d "$SRC_DIR/.git" ]; then
    echo "Updating Mistry source in $SRC_DIR..."
    git -C "$SRC_DIR" fetch --depth 1 origin "$MISTRY_BRANCH"
    git -C "$SRC_DIR" checkout -q "$MISTRY_BRANCH"
    git -C "$SRC_DIR" reset --hard "origin/$MISTRY_BRANCH"
  else
    echo "Cloning Mistry from $MISTRY_REPO_URL ($MISTRY_BRANCH)..."
    git clone --depth 1 --branch "$MISTRY_BRANCH" "$MISTRY_REPO_URL" "$SRC_DIR"
  fi
fi

VENV_DIR="$MISTRY_HOME/venv"
mkdir -p "$MISTRY_BIN_DIR"

if command -v uv >/dev/null 2>&1; then
  echo "Creating environment with uv..."
  uv venv --clear --python 3.12 "$VENV_DIR" 2>/dev/null || uv venv --clear "$VENV_DIR"
  uv pip install --python "$VENV_DIR/bin/python" --upgrade "$SRC_DIR"
else
  echo "Creating environment with python3 venv..."
  python3 -m venv "$VENV_DIR"
  "$VENV_DIR/bin/pip" install --upgrade pip
  "$VENV_DIR/bin/pip" install --upgrade "$SRC_DIR"
fi

ln -sf "$VENV_DIR/bin/mistry" "$MISTRY_BIN_DIR/mistry"

echo ""
echo "Mistry installed successfully -> $MISTRY_BIN_DIR/mistry"
if ! echo ":$PATH:" | grep -q ":$MISTRY_BIN_DIR:"; then
  echo "Note: Add $MISTRY_BIN_DIR to your PATH:"
  echo "  export PATH=\"$MISTRY_BIN_DIR:\$PATH\""
fi
echo ""
echo "Quickstart:"
echo "  mistry doctor              # Check runtime & Claude subscription auth"
echo "  mistry                     # Launch interactive Mistry Terminal UI"
echo "  mistry run \"<task>\"        # Run headless Solver + Hard-Gate Judge loop"
