#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
CONFIG_DIR="${OURA_COPILOT_CONFIG_DIR:-$HOME/.config/oura-copilot}"
PLIST="$HOME/Library/LaunchAgents/com.oura-copilot.telegram.plist"
LOG="$HOME/Library/Logs/oura-copilot-telegram.log"
UID_VALUE="$(id -u)"
PYTHON_BIN="$(command -v python3)"

if [[ ! -s "$CONFIG_DIR/telegram_token" || ! -s "$CONFIG_DIR/telegram_chat_id" ]]; then
    echo "Save the token and chat ID first:"
    echo "  ./oura-copilot telegram setup <token> <chat_id>"
    exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.oura-copilot.telegram</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$PROJECT_DIR/oura-copilot</string>
        <string>telegram</string>
        <string>run</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>10</integer>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
    </dict>
    <key>StandardOutPath</key>
    <string>$LOG</string>
    <key>StandardErrorPath</key>
    <string>$LOG</string>
</dict>
</plist>
EOF

launchctl bootout "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID_VALUE" "$PLIST" || launchctl load "$PLIST"

echo "Installed: $PLIST"
echo "Log: $LOG"
echo "Check: launchctl print gui/$UID_VALUE/com.oura-copilot.telegram"
