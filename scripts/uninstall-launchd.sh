#!/bin/zsh
set -euo pipefail

UID_VALUE="$(id -u)"
AGENTS_DIR="$HOME/Library/LaunchAgents"

for LABEL in com.oura-copilot.sync com.oura-copilot.morning com.oura-copilot.evening com.oura-copilot.daemon com.oura-copilot.server com.oura-copilot.telegram com.oura-copilot.weekly com.oura-copilot.menubar com.oura-copilot.backup; do
    PLIST="$AGENTS_DIR/$LABEL.plist"
    launchctl bootout "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || launchctl unload "$PLIST" >/dev/null 2>&1 || true
    rm -f "$PLIST"
done

echo "All Oura Copilot launchd jobs removed."
