#!/bin/zsh
# Oura Copilot installer wizard.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
SOURCE_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$SOURCE_DIR/oura_copilot/__init__.py" | head -1)"
VERSION="${VERSION:-dev}"
LOG="$HOME/Library/Logs/oura-copilot-install.log"
mkdir -p "$(dirname "$LOG")"
: >> "$LOG"

TARGET="${OURA_INSTALL_DIR:-$HOME/Applications/Oura Copilot}"
DRY_RUN=0
ASSUME_YES=0
SKIP_AUTH=0
SKIP_SYNC=0
SKIP_SERVICES=0
SKIP_MENUBAR=0
WITH_TELEGRAM=0
SYNC_DAYS=90
RAW_HR=0

usage() {
    cat <<EOF
Oura Copilot installer

  ./scripts/install.sh [options]

Options:
  --prefix DIR       where to install (default ~/Applications/Oura Copilot)
  --yes, -y          no questions, sensible defaults
  --dry-run          show the plan, change nothing
  --skip-auth        don't reconnect Oura
  --skip-sync        don't download history
  --skip-services    don't install launchd jobs
  --skip-menubar     don't build OuraBar
  --with-telegram    set up Telegram
  --days N           days of history to pull (default 90)
  --help, -h         this help
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --prefix) TARGET="${2:?--prefix requires a path}"; shift 2 ;;
        --yes|-y) ASSUME_YES=1; shift ;;
        --dry-run) DRY_RUN=1; shift ;;
        --skip-auth) SKIP_AUTH=1; shift ;;
        --skip-sync) SKIP_SYNC=1; shift ;;
        --skip-services) SKIP_SERVICES=1; shift ;;
        --skip-menubar) SKIP_MENUBAR=1; shift ;;
        --with-telegram) WITH_TELEGRAM=1; shift ;;
        --days) SYNC_DAYS="${2:?--days requires a number}"; shift 2 ;;
        --help|-h) usage; exit 0 ;;
        *) printf 'Unknown argument: %s\n\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
done

TARGET="${TARGET/#\~/$HOME}"
if [[ -t 1 && -z "${NO_COLOR:-}" ]]; then
    RESET=$'\033[0m'; BOLD=$'\033[1m'; DIM=$'\033[2m'
    MINT=$'\033[38;5;121m'; VIOLET=$'\033[38;5;141m'
    AMBER=$'\033[38;5;221m'; ROSE=$'\033[38;5;204m'
    GRAY=$'\033[38;5;245m'; WHITE=$'\033[38;5;255m'
else
    RESET=""; BOLD=""; DIM=""; MINT=""; VIOLET=""
    AMBER=""; ROSE=""; GRAY=""; WHITE=""
fi

log() { printf '[%s] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
ok() { printf "  ${MINT}✓${RESET} %s\n" "$1"; }
warn() { printf "  ${AMBER}!${RESET} %s\n" "$1"; }
fail() { printf "  ${ROSE}✕${RESET} %s\n" "$1"; }
info() { printf "  ${GRAY}·${RESET} %s\n" "$1"; }

step_no=0
step() {
    step_no=$((step_no + 1))
    printf "\n  ${VIOLET}◆${RESET} ${BOLD}%d/8${RESET}  %s\n" "$step_no" "$1"
    printf "  ${GRAY}%s${RESET}\n" "$(printf '─%.0s' {1..56})"
}

ask_default() {
    local prompt="$1" default="$2" answer=""
    if (( ASSUME_YES )); then printf '%s' "$default"; return; fi
    printf "  ${GRAY}›${RESET} %s ${DIM}[%s]${RESET}: " "$prompt" "$default"
    read -r answer || answer=""
    printf '%s' "${answer:-$default}"
}

ask_yes_no() {
    local prompt="$1" default="$2" answer="" hint
    if (( ASSUME_YES )); then [[ "$default" == "yes" ]]; return; fi
    if [[ "$default" == "yes" ]]; then hint="[Y/n]"; else hint="[y/N]"; fi
    printf "  ${GRAY}›${RESET} %s %s: " "$prompt" "$hint"
    read -r answer || answer=""
    answer="${answer:-$default}"
    [[ "$answer" == [yYдД]* ]]
}

ask_secret() {
    local prompt="$1" answer=""
    printf "  ${GRAY}›${RESET} %s ${DIM}(input hidden)${RESET}: " "$prompt"
    read -rs answer || answer=""
    printf '\n'
    printf '%s' "$answer"
}

print_logo() {
    printf '\n'
    printf "  ${MINT}        ◢◤◢◤◢◤◢◤${RESET}\n"
    printf "  ${MINT}     ◢◤          ◥◣${RESET}\n"
    printf "  ${VIOLET}    ◢◤      ◉      ◥◣${RESET}\n"
    printf "  ${VIOLET}    ◥◣             ◢◤${RESET}\n"
    printf "  ${VIOLET}     ◥◣          ◢◤${RESET}\n"
    printf "  ${VIOLET}        ◥◣◥◣◥◣◥◣${RESET}\n"
    printf '\n'
    printf "  ${BOLD}${WHITE}O U R A   C O P I L O T${RESET}\n"
    printf "  ${GRAY}local layer over Oura Ring · v%s${RESET}\n" "$VERSION"
    printf '\n'
}

run_step() {
    local message="$1"; shift
    if (( DRY_RUN )); then
        ok "$message ${DIM}(dry-run)${RESET}"
        return 0
    fi
    local tmp rc=0
    tmp="$(mktemp "${TMPDIR:-/tmp}/oura-install.XXXXXX")"
    if [[ -t 1 ]]; then
        local frames=("⠋" "⠙" "⠹" "⠸" "⠼" "⠴" "⠦" "⠧" "⠇" "⠏")
        local i=1
        "$@" >"$tmp" 2>&1 &
        local pid=$!
        while kill -0 "$pid" 2>/dev/null; do
            printf "\r  ${MINT}%s${RESET} %s\033[K" "${frames[$(( (i - 1) % 10 + 1 ))]}" "$message"
            sleep 0.08
            i=$((i + 1))
        done
        wait "$pid" && rc=0 || rc=$?
    else
        "$@" >"$tmp" 2>&1 && rc=0 || rc=$?
    fi
    cat "$tmp" >> "$LOG"
    if [[ $rc -eq 0 ]]; then
        printf "\r  ${MINT}✓${RESET} %s\033[K\n" "$message"
    else
        printf "\r  ${ROSE}✕${RESET} %s\033[K\n" "$message"
        tail -n 15 "$tmp" | sed 's/^/    /'
    fi
    rm -f "$tmp"
    return $rc
}

die() {
    printf "\n  ${ROSE}✕ %s${RESET}\n" "$1"
    printf "  Log: %s\n\n" "$LOG"
    exit 1
}

on_error() {
    local code=$?
    printf "\n  ${ROSE}✕ Installation interrupted.${RESET}\n"
    printf "  Log: %s\n" "$LOG"
    printf "  You can run it again — data and tokens are safe.\n\n"
    exit "$code"
}
trap on_error ERR

find_python() {
    local candidate
    for candidate in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
        if command -v "$candidate" >/dev/null 2>&1; then
            if "$candidate" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
                command -v "$candidate"
                return 0
            fi
        fi
    done
    return 1
}

preflight() {
    step "Checking the system"
    if [[ "$(uname -s)" == "Darwin" ]]; then
        ok "macOS $(sw_vers -productVersion)"
    else
        warn "This is not macOS: launchd and OuraBar will be unavailable"
    fi

    if PYTHON_BIN="$(find_python)"; then
        ok "Python $("$PYTHON_BIN" -c 'import platform; print(platform.python_version())')"
    else
        warn "Python 3.10+ not found"
        if command -v brew >/dev/null 2>&1; then
            if ask_yes_no "Install Python 3.12 via Homebrew?" yes; then
                run_step "Installing Python 3.12" brew install python@3.12 || die "Homebrew could not install Python"
                export PATH="$(brew --prefix python@3.12)/bin:$PATH"
                PYTHON_BIN="$(find_python)" || die "Python still not found"
                ok "Python $("$PYTHON_BIN" -c 'import platform; print(platform.python_version())')"
            else
                die "Install Python 3.10+ from python.org or via Homebrew"
            fi
        else
            die "Install Python 3.10+ from https://www.python.org/downloads/"
        fi
    fi
    export PATH="$(dirname "$PYTHON_BIN"):$PATH"

    if command -v swiftc >/dev/null 2>&1; then
        ok "Swift: $(swiftc --version 2>/dev/null | head -1 | sed 's/.*Apple Swift version //')"
    else
        warn "swiftc not found — skipping OuraBar (run xcode-select --install)"
        SKIP_MENUBAR=1
    fi

    local free_kb
    free_kb="$(df -k "$HOME" | awk 'NR==2 {print $4}')"
    if [[ -n "$free_kb" ]] && (( free_kb < 200000 )); then
        warn "Less than 200 MB free — may not be enough"
    else
        ok "Disk space: $(( free_kb / 1024 )) MB"
    fi

    if [[ -d "$TARGET" ]]; then
        local old_version="?"
        [[ -f "$TARGET/oura_copilot/__init__.py" ]] && old_version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$TARGET/oura_copilot/__init__.py" | head -1)"
        info "Found existing installation: $TARGET (v${old_version:-?})"
        if ! ask_yes_no "Update and keep your data?" yes; then
            printf "\n  Cancelled.\n\n"
            exit 0
        fi
    fi
}

choose_target() {
    step "Where to install"
    info "Database, tokens and settings live separately and survive updates."
    TARGET="$(ask_default "Application folder" "$TARGET")"
    TARGET="${TARGET/#\~/$HOME}"
    if [[ -z "$TARGET" ]]; then
        die "Install path is empty"
    fi
    if [[ "$TARGET" == "/" || "$TARGET" == "$HOME" ]]; then
        die "Can't install directly into $TARGET"
    fi
    info "App:  $TARGET"
    info "Data: $HOME/Library/Application Support/oura-copilot"
}

copy_files() {
    step "Copying the app"
    if [[ "$SOURCE_DIR" == "$TARGET" ]]; then
        ok "Already running from the target folder"
    else
        mkdir -p "$TARGET"
        if ! run_step "Copying files" rsync -a --delete \
            --exclude '.git' --exclude '.ruff_cache' --exclude '__pycache__' \
            --exclude 'build' --exclude 'dist' --exclude 'tests' \
            --exclude '.DS_Store' "$SOURCE_DIR"/ "$TARGET"/; then
            die "Failed to copy files to $TARGET"
        fi
    fi
    if [[ -d "$TARGET/scripts" ]]; then
        find "$TARGET/scripts" -maxdepth 1 -name '*.sh' -exec chmod +x {} + 2>/dev/null || true
    fi
    [[ -f "$TARGET/oura-copilot" ]] && chmod +x "$TARGET/oura-copilot" 2>/dev/null || true
    ok "Version $VERSION in place"
    log "installed version $VERSION to $TARGET"
}

has_auth() {
    OURA_LANG=ru "$TARGET/oura-copilot" status 2>/dev/null | grep -q "Токен: есть"
}

auth_step() {
    step "Connecting Oura"
    if (( SKIP_AUTH )); then
        warn "Skipped (--skip-auth)"
        return 0
    fi
    if has_auth; then
        ok "Oura is already connected"
        if ! ask_yes_no "Reconnect from scratch?" no; then
            return 0
        fi
    fi

    printf "\n  ${BOLD}You need an Oura OAuth client${RESET}\n"
    printf "  ${GRAY}The applications page will open. Create an app:\n"
    printf "  · Redirect URI: ${WHITE}http://localhost:8765/callback${GRAY}\n"
    printf "  · Scopes: all read scopes (email, personal, daily, heartrate,\n"
    printf "    workout, tag, session, spo2, ring_configuration, stress, heart_health)\n"
    printf "  · If it asks for a Website — https://example.com works${RESET}\n\n"
    open "https://developer.ouraring.com/applications" >/dev/null 2>&1 || true

    local client_id="" client_secret="" attempt
    for attempt in 1 2 3; do
        printf "  ${GRAY}›${RESET} Client ID: "
        read -r client_id || client_id=""
        client_id="${client_id//[[:space:]]/}"
        if [[ -z "$client_id" ]]; then
            warn "Client ID is empty"
            continue
        fi
        client_secret="$(ask_secret "Client Secret")"
        client_secret="${client_secret//[[:space:]]/}"
        if [[ -z "$client_secret" ]]; then
            warn "Client Secret is empty"
            continue
        fi
        printf "\n  ${GRAY}Opening the browser. Grant access — the window below will catch the callback.${RESET}\n\n"
        if OURA_CLIENT_ID="$client_id" OURA_CLIENT_SECRET="$client_secret" \
            "$TARGET/oura-copilot" auth --timeout 300; then
            unset OURA_CLIENT_ID OURA_CLIENT_SECRET
            ok "Token saved"
            log "oauth connected"
            return 0
        fi
        unset OURA_CLIENT_ID OURA_CLIENT_SECRET
        warn "Failed (attempt $attempt of 3)"
        if ! ask_yes_no "Try again?" yes; then
            return 1
        fi
    done
    fail "OAuth not completed. Later: $TARGET/oura-copilot auth"
    return 1
}

sync_step() {
    step "Downloading history"
    if (( SKIP_SYNC )); then
        warn "Skipped (--skip-sync)"
        return 0
    fi
    if ! has_auth; then
        warn "No Oura token — sync skipped"
        return 0
    fi

    SYNC_DAYS="$(ask_default "How many days of history to download" "$SYNC_DAYS")"
    if [[ ! "$SYNC_DAYS" =~ ^[0-9]+$ ]] || (( SYNC_DAYS < 1 )); then
        SYNC_DAYS=90
    fi
    if ask_yes_no "Also download raw heart rate? This takes noticeably longer" no; then
        RAW_HR=1
    fi

    local args=(sync --days "$SYNC_DAYS")
    if (( RAW_HR )); then
        args+=(--include-heart-rate --hr-days "$SYNC_DAYS")
    fi
    if ! run_step "Syncing Oura ($SYNC_DAYS days)" "$TARGET/oura-copilot" "${args[@]}"; then
        warn "Sync failed — you can retry later"
        return 0
    fi
    local summary
    summary="$(grep -m1 -E 'Синхронизировано документов|Documents synced' "$LOG" | tail -1 || true)"
    [[ -n "$summary" ]] && info "$summary"
    ok "Data is in the local database"
}

telegram_configured() {
    local config_dir="${OURA_COPILOT_CONFIG_DIR:-$HOME/.config/oura-copilot}"
    [[ -s "$config_dir/telegram_token" && -s "$config_dir/telegram_chat_id" ]]
}

telegram_step() {
    step "Telegram (optional)"
    if telegram_configured; then
        ok "Telegram is already configured"
        return 0
    fi
    if (( ! WITH_TELEGRAM )) && ! ask_yes_no "Set up the Telegram bot?" no; then
        info "Skipped — you can do it later"
        return 0
    fi

    printf "\n  ${GRAY}1. @BotFather will open — create a bot with /newbot.\n"
    printf "  2. Copy the token.\n"
    printf "  3. Send /start to your bot and come back here.${RESET}\n\n"
    open "https://t.me/BotFather" >/dev/null 2>&1 || true

    local token="" chat_id=""
    token="$(ask_secret "Bot token")"
    token="${token//[[:space:]]/}"
    if [[ -z "$token" ]]; then
        warn "Token is empty — skipping"
        return 0
    fi

    printf "  ${GRAY}›${RESET} Send /start to the bot and press Enter… "
    read -r _dummy || true
    chat_id="$("$TARGET/oura-copilot" telegram id --token "$token" 2>/dev/null | grep -Eo -- '-?[0-9]{5,}' | head -1 || true)"
    if [[ -z "$chat_id" ]]; then
        chat_id="$(ask_default "Chat ID (empty to skip)" "")"
    fi
    if [[ -z "$chat_id" ]]; then
        warn "Chat ID not found — Telegram skipped"
        return 0
    fi
    if run_step "Saving Telegram" "$TARGET/oura-copilot" telegram setup "$token" "$chat_id"; then
        "$TARGET/oura-copilot" telegram send "Oura Copilot connected ✅" >/dev/null 2>&1 || true
        ok "Telegram is ready"
        log "telegram configured"
    else
        warn "Could not configure Telegram"
    fi
}

install_one() {
    local label="$1" script="$2"; shift 2
    if [[ ! -x "$TARGET/scripts/$script" ]]; then
        warn "Installer $script not found"
        return 0
    fi
    if ! run_step "$label" "$TARGET/scripts/$script" "$@"; then
        warn "$label — failed, check the log"
    fi
}

services_step() {
    step "Background services"
    if (( SKIP_SERVICES )); then
        warn "Skipped (--skip-services)"
        return 0
    fi

    local do_sync=1 do_morning=1 do_evening=1 do_daemon=1
    local do_server=1 do_weekly=1 do_backup=1 do_menubar=1
    local choice
    printf "  ${GRAY}1) Everything at once — recommended\n"
    printf "  2) Minimal: server, backup, menu bar\n"
    printf "  3) Choose manually${RESET}\n"
    choice="$(ask_default "What to install" "1")"
    case "$choice" in
        2)
            do_sync=0; do_morning=0; do_evening=0; do_daemon=0
            do_weekly=0
            ;;
        3)
            ask_yes_no "Sync Oura at 09:00?" yes || do_sync=0
            ask_yes_no "Morning briefing at 09:05?" yes || do_morning=0
            ask_yes_no "Evening digest at 21:00?" yes || do_evening=0
            ask_yes_no "Daemon every 5 minutes?" yes || do_daemon=0
            ask_yes_no "Web cockpit on 8787?" yes || do_server=0
            ask_yes_no "Weekly review?" yes || do_weekly=0
            ask_yes_no "Backup on Sundays?" yes || do_backup=0
            ask_yes_no "OuraBar in the menu bar?" yes || do_menubar=0
            ;;
    esac

    (( do_sync )) && install_one "Sync at 09:00" install-launchd.sh
    (( do_morning )) && install_one "Briefing at 09:05" install-morning.sh
    (( do_evening )) && install_one "Digest at 21:00" install-evening.sh
    (( do_daemon )) && install_one "Daemon every 5 minutes" install-daemon.sh
    (( do_server )) && install_one "Web cockpit on 8787" install-server.sh 8787 0.0.0.0
    (( do_backup )) && install_one "Backup on Sundays" install-backup.sh

    if telegram_configured; then
        (( do_weekly )) && install_one "Weekly review" install-weekly.sh
        install_one "Telegram long polling" install-telegram.sh
    else
        info "Telegram is not configured — bot and weekly sending skipped"
    fi

    if (( do_menubar && ! SKIP_MENUBAR )); then
        install_one "OuraBar in the menu bar" install-menubar.sh
    elif (( do_menubar && SKIP_MENUBAR )); then
        warn "OuraBar skipped: no swiftc"
    fi

    if (( do_server )); then
        local i
        for i in {1..20}; do
            curl -fsS "http://127.0.0.1:8787/healthz" >/dev/null 2>&1 && break
            sleep 0.5
        done
        if curl -fsS "http://127.0.0.1:8787/healthz" >/dev/null 2>&1; then
            ok "Server is responding"
        else
            warn "Server not responding yet — check ~/Library/Logs/oura-copilot-server.log"
        fi
    fi
}

dashboard_url() {
    local token="" ip=""
    token="$(cat "$HOME/.config/oura-copilot/http_token" 2>/dev/null || true)"
    [[ -z "$token" ]] && token="${OURA_HTTP_TOKEN:-}"
    ip="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
    [[ -z "$ip" ]] && ip="127.0.0.1"
    printf 'http://%s:8787/?token=%s' "$ip" "$token"
}

finish() {
    step "Done"
    local url
    url="$(dashboard_url)"
    if (( DRY_RUN )); then
        printf "\n  ${AMBER}${BOLD}This was a dry run — nothing was changed.${RESET}\n\n"
        printf "  ${GRAY}Would install to:${RESET} %s\n" "$TARGET"
        printf "  ${GRAY}Version:${RESET} %s\n\n" "$VERSION"
        return 0
    fi
    printf "\n  ${MINT}${BOLD}Oura Copilot is installed.${RESET}\n\n"
    printf "  ${GRAY}Dashboard:${RESET}  %s\n" "$url"
    printf "  ${GRAY}CLI:${RESET}        %s/oura-copilot\n" "$TARGET"
    printf "  ${GRAY}Data:${RESET}       %s/Library/Application Support/oura-copilot/oura.db\n" "$HOME"
    printf "  ${GRAY}Logs:${RESET}       %s/Library/Logs/oura-copilot-*.log\n\n" "$HOME"
    printf "  ${GRAY}Next:${RESET}\n"
    printf "    · open the dashboard on your iPhone and add it to the Home Screen\n"
    printf "    · a briefing arrives at 09:05, a summary at 21:00\n"
    printf "    · menu bar: a colored dot and R/S in the status bar\n"
    printf "    · language: %s/oura-copilot lang ru (or en)\n\n" "$TARGET"

    if (( ! ASSUME_YES )) && ask_yes_no "Open the dashboard now?" yes; then
        open "$url" >/dev/null 2>&1 || true
    fi
    log "install finished"
    printf "  ${MINT}Thanks for using Oura Copilot.${RESET}\n\n"
}

print_logo
log "install start version=$VERSION target=$TARGET dry_run=$DRY_RUN"
preflight
choose_target
copy_files
auth_step || true
sync_step
telegram_step
services_step
finish
