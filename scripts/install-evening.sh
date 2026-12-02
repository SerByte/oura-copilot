#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.oura-copilot.evening.plist"
LOG="$HOME/Library/Logs/oura-copilot-evening.log"
UID_VALUE="$(id -u)"
PYTHON_BIN="$(command -v python3)"
CONFIG_DIR="${OURA_COPILOT_CONFIG_DIR:-$HOME/.config/oura-copilot}"
TELEGRAM_ARG=""
if [[ -s "$CONFIG_DIR/telegram_token" && -s "$CONFIG_DIR/telegram_chat_id" ]]; then
    TELEGRAM_ARG="<string>--telegram</string>"
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.oura-copilot.evening</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$PROJECT_DIR/oura-copilot</string>
        <string>evening</string>
        $TELEGRAM_ARG
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>21</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>$LOG</string>
    <key>StandardErrorPath</key>
    <string>$LOG</string>
    <key>RunAtLoad</key>
    <false/>
</dict>
</plist>
EOF

launchctl bootout "gui/$UID_VALUE" "$PLIST" >/dev/null 2>&1 || true
launchctl bootstrap "gui/$UID_VALUE" "$PLIST" || launchctl load "$PLIST"

echo "Installed: $PLIST"
echo "Evening digest every day at 21:00. Log: $LOG"
echo "Check: launchctl print gui/$UID_VALUE/com.oura-copilot.evening"
