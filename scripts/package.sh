#!/bin/zsh
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$PROJECT_DIR/oura_copilot/__init__.py" | head -1)"
VERSION="${VERSION:-dev}"
DIST="$PROJECT_DIR/dist"
NAME="OuraCopilot-$VERSION"
STAGE="$DIST/$NAME"
ZIP="$DIST/$NAME.zip"

rm -rf "$STAGE"
mkdir -p "$STAGE"

rsync -a \
    --exclude '.git' --exclude '.github' --exclude '.ruff_cache' \
    --exclude '.pytest_cache' --exclude '__pycache__' --exclude '.venv' \
    --exclude 'build' --exclude 'dist' --exclude 'tests' --exclude 'reports' \
    --exclude '*.log' --exclude '.DS_Store' "$PROJECT_DIR"/ "$STAGE"/

mv "$STAGE/install.command" "$STAGE/Install Oura Copilot.command"
chmod +x "$STAGE/Install Oura Copilot.command"
find "$STAGE/scripts" -maxdepth 1 -name '*.sh' -exec chmod +x {} +
chmod +x "$STAGE/oura-copilot"

# Universal OuraBar, if a Swift toolchain is available.
if command -v swiftc >/dev/null 2>&1; then
    mkdir -p "$STAGE/build"
    if swiftc -O -target arm64-apple-macos13 -o "$STAGE/build/OuraBar-arm64" \
        "$STAGE/menubar/OuraBar.swift" >/dev/null 2>&1 \
        && swiftc -O -target x86_64-apple-macos13 -o "$STAGE/build/OuraBar-x86_64" \
        "$STAGE/menubar/OuraBar.swift" >/dev/null 2>&1; then
        lipo -create "$STAGE/build/OuraBar-arm64" "$STAGE/build/OuraBar-x86_64" \
            -output "$STAGE/menubar/OuraBar"
        chmod +x "$STAGE/menubar/OuraBar"
        rm -rf "$STAGE/build"
    else
        rm -rf "$STAGE/build"
    fi
fi

cat > "$STAGE/START-HERE.txt" <<EOF
Oura Copilot $VERSION
=====================

1. Double-click "Install Oura Copilot.command".
2. If macOS refuses to open it: right-click → "Open".
3. The wizard walks you through OAuth, history import, and launchd services.

What you'll need:
  · an active Oura subscription;
  · an Oura OAuth app (the wizard gives you a link);
  · Python 3.10+ (if missing, the wizard offers Homebrew).

Data is stored locally:
  ~/Library/Application Support/oura-copilot/oura.db

Details: README.md
EOF

rm -f "$ZIP"
# No __MACOSX/AppleDouble: the archive must unpack the same way
# on macOS, Windows, and Linux.
ditto -c -k --norsrc --noextattr --keepParent "$STAGE" "$ZIP"

echo "Done: $ZIP"
echo "Size: $(du -h "$ZIP" | awk '{print $1}')"
echo "SHA256: $(shasum -a 256 "$ZIP" | awk '{print $1}')"
