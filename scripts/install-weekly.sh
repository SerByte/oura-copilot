#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST="$HOME/Library/LaunchAgents/com.oura-copilot.weekly.plist"
LOG="$HOME/Library/Logs/oura-copilot-weekly.log"
UID_VALUE="$(id -u)"
PYTHON_BIN="$(command -v python3)"
CONFIG_DIR="${OURA_COPILOT_CONFIG_DIR:-$HOME/.config/oura-copilot}"
SEND_ARG=""
if [[ -s "$CONFIG_DIR/telegram_token" && -s "$CONFIG_DIR/telegram_chat_id" ]]; then
    SEND_ARG="<string>--send</string>"
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.oura-copilot.weekly</string>
    <key>ProgramArguments</key>
    <array>
        <string>$PYTHON_BIN</string>
        <string>$PROJECT_DIR/oura-copilot</string>
        <string>weekly</string>
        <string>--days</string>
        <string>7</string>
        <string>--llm</string>
        $SEND_ARG
    </array>
    <key>WorkingDirectory</key>
    <string>$PROJECT_DIR</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Weekday</key>
        <integer>0</integer>
        <key>Hour</key>
        <integer>18</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key>
        <string>1</string>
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
echo "Weekly review every Sunday at 18:00. Log: $LOG"
echo "Check: launchctl print gui/$UID_VALUE/com.oura-copilot.weekly"
