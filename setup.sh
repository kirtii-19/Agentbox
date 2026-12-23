#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

echo "=== AgentBox Setup ==="

# Find Python 3.12 (or any Python >= 3.10)
if command -v python3.12 >/dev/null 2>&1; then
    PYTHON=python3.12
elif command -v python3 >/dev/null 2>&1 &&
     python3 -c 'import sys; exit(0 if sys.version_info >= (3, 10) else 1)'; then
    PYTHON=python3
else
    echo "Error: Python 3.12 (or >= 3.10) is required." >&2
    exit 1
fi

# Ensure venv + ensurepip are available (fresh Ubuntu 24.04 lacks python3-venv)
if ! "$PYTHON" -c 'import venv, ensurepip' >/dev/null 2>&1; then
    echo "Installing python3-venv..."
    PY_VER="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
    PKG="python${PY_VER}-venv"
    if [[ "$(id -u)" -eq 0 ]]; then
        DEBIAN_FRONTEND=noninteractive apt-get update -qq
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$PKG" || \
            DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv
    elif command -v sudo >/dev/null 2>&1; then
        sudo env DEBIAN_FRONTEND=noninteractive apt-get update -qq
        sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "$PKG" || \
            sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv
    else
        echo "Error: $PKG (or python3-venv) is required and sudo is unavailable." >&2
        exit 1
    fi
fi

# Check Docker
if ! command -v docker >/dev/null 2>&1; then
    echo "Error: Docker is required." >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo "Error: Docker daemon is not running or current user lacks Docker permission." >&2
    exit 1
fi

# Create virtual environment
if [[ ! -x ".venv/bin/python" ]]; then
    "$PYTHON" -m venv .venv
fi

# Install dependencies non-interactively
.venv/bin/python -m pip install --no-input -q -r requirements.txt

# Build sandbox image
docker build -t agentbox-sandbox:latest .

chmod +x agentbox setup.sh

echo "=== AgentBox setup completed ==="
