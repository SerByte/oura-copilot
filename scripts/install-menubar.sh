#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
APP_DIR="$HOME/Applications/OuraBar.app"
CONTENTS="$APP_DIR/Contents"
PLIST="$HOME/Library/LaunchAgents/com.oura-copilot.menubar.plist"
LOG="$HOME/Library/Logs/oura-copilot-menubar.log"
UID_VALUE="$(id -u)"
VERSION="$(cd "$PROJECT_DIR" && python3 -c 'import oura_copilot; print(oura_copilot.__version__)')"

mkdir -p "$CONTENTS/MacOS" "$CONTENTS/Resources" "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

echo "Installing OuraBar $VERSION…"
if command -v swiftc >/dev/null 2>&1; then
    swiftc -O -o "$CONTENTS/MacOS/OuraBar" "$PROJECT_DIR/menubar/OuraBar.swift"
elif [[ -x "$PROJECT_DIR/menubar/OuraBar" ]]; then
    cp "$PROJECT_DIR/menubar/OuraBar" "$CONTENTS/MacOS/OuraBar"
else
    echo "No swiftc and no prebuilt OuraBar binary." >&2
    echo "Install Xcode Command Line Tools: xcode-select --install" >&2
    exit 1
fi

cat > "$CONTENTS/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>OuraBar</string>
    <key>CFBundleDisplayName</key>
    <string>OuraBar</string>
    <key>CFBundleIdentifier</key>
    <string>com.oura-copilot.menubar</string>
    <key>CFBundleExecutable</key>
    <string>OuraBar</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>$VERSION</string>
    <key>CFBundleVersion</key>
    <string>$VERSION</string>
    <key>LSUIElement</key>
    <true/>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
EOF

codesign --force --sign - "$APP_DIR" >/dev/null 2>&1 || true

cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>com.oura-copilot.menubar</string>
    <key>ProgramArguments</key>
    <array>
        <string>$CONTENTS/MacOS/OuraBar</string>
    </array>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    </dict>
    <key>LimitLoadToSessionType</key>
    <string>Aqua</string>
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <dict>
        <key>SuccessfulExit</key>
        <false/>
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

echo "Installed: $APP_DIR"
echo "Launchd: $PLIST"
echo "In the menu bar: colored dot + R… S…, click for metrics, sync, and dashboard."
echo "Check: launchctl print gui/$UID_VALUE/com.oura-copilot.menubar"
echo "Log: $LOG"
