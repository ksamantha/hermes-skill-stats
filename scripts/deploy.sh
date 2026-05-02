#!/usr/bin/env bash
# Hermes Skill Stats — 一键部署入口
# 用法: ./scripts/deploy.sh [选项...]
#   或:  bash scripts/deploy.sh [--port 8080]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"

cd "$PROJECT_DIR"

echo "  ┌────────────────────────────────────────────┐"
echo "  │  Hermes Skill Stats — One-Click Deploy     │"
echo "  └────────────────────────────────────────────┘"
echo ""
echo "  🐍 启动部署脚本 ..."
echo ""

exec python3 scripts/deploy.py "$@"
