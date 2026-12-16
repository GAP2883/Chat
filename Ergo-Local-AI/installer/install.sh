#!/data/data/com.termux/files/usr/bin/bash

set -Eeuo pipefail

APP_NAME="Ergo"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PROJECT="$REPO_ROOT/Ergo-Local-AI"

APP_DIR="$HOME/cactus-android/webapp"
TOOLS_FILE="$HOME/cactus-android/tools.json"
BACKUP_DIR="$HOME/cactus-android/backups"

MODE="${1:---check}"

say() {
    printf '\n========== %s ==========\n' "$1"
}

fail() {
    echo "ERROR: $1" >&2
    exit 1
}

ROLLBACK_READY=0
INSTALL_SUCCESS=0

rollback_on_exit() {
    local exit_code=$?

    if [ "$exit_code" -eq 0 ] || [ "$ROLLBACK_READY" != "1" ] || [ "$INSTALL_SUCCESS" = "1" ]; then
        return
    fi

    trap - EXIT
    set +e

    echo
    echo "========== INSTALLATION FAILED: RESTORING BACKUPS =========="

    local rollback_failed=0

    restore_file() {
        local backup_path="$1"
        local target_path="$2"

        if [ -f "$backup_path" ]; then
            if cp -p "$backup_path" "$target_path"; then
                echo "RESTORED: $target_path"
            else
                echo "RESTORE FAILED: $target_path" >&2
                rollback_failed=1
            fi
        else
            if rm -f "$target_path"; then
                echo "REMOVED NEW FILE: $target_path"
            else
                echo "CLEANUP FAILED: $target_path" >&2
                rollback_failed=1
            fi
        fi
    }

    restore_file "$CODE_BACKUP/server_v5.py" "$APP_DIR/server_v5.py"
    restore_file "$CODE_BACKUP/needle_actions.py" "$APP_DIR/needle_actions.py"
    restore_file "$CODE_BACKUP/tools.json" "$TOOLS_FILE"

    for tool in ergo-start ergo-stop ergo-status ergo-doctor ergo-download-qwen; do
        restore_file "$CODE_BACKUP/$tool" "$PREFIX/bin/$tool"
    done

    if [ "$rollback_failed" -eq 0 ]; then
        echo "ROLLBACK COMPLETE: Previous files restored."
    else
        echo "WARNING: Some files could not be restored. Check the messages above."
    fi

    exit "$exit_code"
}

trap rollback_on_exit EXIT

say "ERGO INSTALLER"

[ -d "$PROJECT" ] || fail "Ergo source directory not found."
[ -f "$PROJECT/webapp/server_v5.py" ] || fail "server_v5.py missing."
[ -f "$PROJECT/webapp/needle_actions.py" ] || fail "needle_actions.py missing."
[ -f "$PROJECT/tools.json" ] || fail "tools.json missing."

for file in install.sh ergo-start ergo-stop ergo-status ergo-doctor download-qwen-model.sh; do
    [ -f "$PROJECT/installer/$file" ] || fail "Installer file missing: $file"
    bash -n "$PROJECT/installer/$file" || fail "Shell syntax error: $file"
done


[ "$(uname -m)" = "aarch64" ] || fail "This installer currently requires ARM64 Android."

command -v pkg >/dev/null 2>&1 || fail "Termux package manager not found."
command -v python >/dev/null 2>&1 || fail "Python is required."

say "SOURCE VALIDATION"
python -c 'import ast,pathlib,sys; [ast.parse(pathlib.Path(p).read_text(), filename=p) for p in sys.argv[1:]]' \
    "$PROJECT/webapp/server_v5.py" \
    "$PROJECT/webapp/needle_actions.py" \
    || fail "Python source validation failed."

echo "Ergo v5 source files: OK"
echo "Architecture: $(uname -m)"
echo "Python: $(python --version)"

if [ "$MODE" = "--check" ]; then
    say "CHECK COMPLETE"
    echo "No application files or user data were changed."
    echo "To install, run this script with --install."
    exit 0
fi

[ "$MODE" = "--install" ] || fail "Use --check or --install."

[ -n "${PREFIX:-}" ] || fail "Termux PREFIX is not set."

say "CHECKING FOR RUNNING ERGO SERVICES"

python -c 'import socket,sys
for port in (8000,8081):
    sock=socket.socket()
    sock.settimeout(1)
    try:
        sock.connect(("127.0.0.1",port))
        print("STOP: A service is responding on port",port)
        sys.exit(1)
    except OSError:
        pass
    finally:
        sock.close()
' || fail "A service is running. Do not overwrite active application files."


say "INSTALLING TERMUX PACKAGES"
pkg install -y python curl git coreutils llama-cpp \
    || fail "Termux package installation failed."

say "PREPARING APPLICATION DIRECTORIES"
mkdir -p "$APP_DIR" "$APP_DIR/generated_images" "$BACKUP_DIR"

STAMP="$(date +%Y%m%d-%H%M%S)"
CODE_BACKUP="$BACKUP_DIR/ergo-code-$STAMP"

mkdir -p "$CODE_BACKUP"

say "BACKING UP EXISTING APPLICATION CODE"

for file in server_v5.py needle_actions.py; do
    if [ -f "$APP_DIR/$file" ]; then
        cp -p "$APP_DIR/$file" "$CODE_BACKUP/"
        echo "Backed up: $file"
    fi
done

if [ -f "$TOOLS_FILE" ]; then
    cp -p "$TOOLS_FILE" "$CODE_BACKUP/tools.json"
    echo "Backed up: tools.json"
fi

say "BACKING UP EXISTING SERVICE COMMANDS"

for tool in ergo-start ergo-stop ergo-status ergo-doctor ergo-download-qwen; do
    if [ -f "$PREFIX/bin/$tool" ]; then
        cp -p "$PREFIX/bin/$tool" "$CODE_BACKUP/$tool"
        echo "Backed up existing command: $tool"
    fi
done

ROLLBACK_READY=1

say "INSTALLING ERGO V5 FILES"

install -m 644 "$PROJECT/webapp/server_v5.py" "$APP_DIR/server_v5.py"
install -m 644 "$PROJECT/webapp/needle_actions.py" "$APP_DIR/needle_actions.py"
install -m 644 "$PROJECT/tools.json" "$TOOLS_FILE"

say "VERIFYING INSTALLED FILES"

python -c 'import ast,pathlib,sys; [ast.parse(pathlib.Path(p).read_text(), filename=p) for p in sys.argv[1:]]' \
    "$APP_DIR/server_v5.py" \
    "$APP_DIR/needle_actions.py" \
    || fail "Installed Python files failed validation."

echo "Ergo backend: installed"
echo "Shopping action module: installed"
echo "Tool definitions: installed"


say "INSTALLING ERGO SERVICE COMMANDS"

mkdir -p "$PREFIX/bin"

for tool in ergo-start ergo-stop ergo-status ergo-doctor; do
    install -m 700 "$PROJECT/installer/$tool" "$PREFIX/bin/$tool" ||
        fail "Could not install $tool"
    echo "Installed: $tool"
done

install -m 700 "$PROJECT/installer/download-qwen-model.sh" "$PREFIX/bin/ergo-download-qwen" ||
    fail "Could not install model downloader."

echo "Installed: ergo-download-qwen"

say "USER DATA PRESERVATION"

echo "Database path: $APP_DIR/assistant.db"
echo "Generated images: $APP_DIR/generated_images"
echo "Configuration: $HOME/.config/local-ai-assistant"
echo "Model directory: $HOME/cactus-android/models"

echo "Existing database, images, keys and models were not deleted."

say "INSTALLATION COMPLETE"

echo "Ergo v5 files are installed."
echo "Existing services were NOT started or stopped."
echo "Use ergo-start after service scripts are installed."
echo "Code backup: $CODE_BACKUP"

INSTALL_SUCCESS=1
