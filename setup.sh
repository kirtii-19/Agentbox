#!/usr/bin/env bash
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_ROOT"

echo "=== AgentBox Setup ==="

# Find Python 3.12
if command -v python3.12 >/dev/null 2>&1; then
    PYTHON=python3.12
elif command -v python3 >/dev/null 2>&1 &&
     python3 -c 'import sys; exit(0 if sys.version_info[:2] == (3, 12) else 1)'; then
    PYTHON=python3
else
    echo "Error: Python 3.12 is required."
    exit 1
fi

# Check Docker
if ! command -v docker >/dev/null 2>&1; then
    echo "Error: Docker is required."
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo "Error: Docker daemon is not running."
    exit 1
fi

# Create environment
if [[ ! -d ".venv" ]]; then
    "$PYTHON" -m venv .venv
fi

source .venv/bin/activate

# Install dependencies
python -m pip install -r requirements.txt

# Build sandbox
docker build -t agentbox-sandbox:latest .

chmod +x agentbox

echo "=== AgentBox setup completed ==="
