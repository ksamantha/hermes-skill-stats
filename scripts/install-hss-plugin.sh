#!/usr/bin/env bash
# HSS Skill Tracker Plugin — OpenClaw Installer
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
PLUGIN_DIR="$HERE/plugins/hss-skill-tracker"
PLUGIN_NAME="hss-skill-tracker"

cmd_install() {
  echo "📦 Installing hss-skill-tracker plugin..."
  if ! command -v openclaw &>/dev/null; then
    echo "❌ openclaw command not found. Is OpenClaw installed?"
    exit 1
  fi
  openclaw plugins install "$PLUGIN_DIR"
  echo "✅ Plugin installed."
  echo "   Run 'openclaw hooks list | grep $PLUGIN_NAME' to verify."
}

cmd_link() {
  echo "🔗 Linking hss-skill-tracker plugin (dev mode)..."
  if ! command -v openclaw &>/dev/null; then
    echo "❌ openclaw command not found."
    exit 1
  fi
  openclaw plugins install -l "$PLUGIN_DIR"
  echo "✅ Plugin linked."
  echo "   Run 'openclaw hooks list | grep $PLUGIN_NAME' to verify."
}

cmd_uninstall() {
  echo "🗑️  Uninstalling hss-skill-tracker plugin..."
  openclaw plugins uninstall "$PLUGIN_NAME" 2>/dev/null || true
  echo "✅ Plugin uninstalled."
}

cmd_status() {
  if openclaw hooks list --json 2>/dev/null | grep -q "$PLUGIN_NAME"; then
    echo "✅ hss-skill-tracker is installed and registered."
    openclaw hooks info "$PLUGIN_NAME" 2>/dev/null || echo "   (info unavailable)"
  else
    echo "❌ hss-skill-tracker is NOT installed."
    echo "   Install: bash $(basename "$0") install"
  fi
}

# ── Main ──────────────────────────────────────────────

case "${1:-status}" in
  install)
    cmd_install
    ;;
  link)
    cmd_link
    ;;
  uninstall)
    cmd_uninstall
    ;;
  status|check)
    cmd_status
    ;;
  *)
    echo "Usage: $0 {install|link|uninstall|status}"
    echo ""
    echo "  install    Install the plugin to OpenClaw"
    echo "  link       Link the plugin directory (dev mode)"
    echo "  uninstall  Remove the plugin"
    echo "  status     Check if plugin is installed"
    exit 1
    ;;
esac
