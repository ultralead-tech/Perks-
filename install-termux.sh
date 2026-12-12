#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail
umask 077
ROOT="$HOME/ult-dl/ULT-DL22T"
STAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP="$ROOT/backup/v2.2-preinstall-$STAMP"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/backup" "$ROOT/tools" "$ROOT/queue" "$ROOT/logs" "$ROOT/failed" "$ROOT/db" "$ROOT/complete" "$ROOT/tmp"
chmod 700 "$ROOT" "$ROOT/backup" "$ROOT/tools" "$ROOT/queue" "$ROOT/logs" "$ROOT/failed" "$ROOT/db" "$ROOT/complete" "$ROOT/tmp"
mkdir -p "$BACKUP"
for item in ult-dl.sh ult_dl.py config.json history.sqlite3; do
  case "$item" in
    ult-dl.sh) src="$ROOT/$item" ;;
    ult_dl.py) src="$ROOT/$item" ;;
    *) src="$HOME/.ult-dl/$item" ;;
  esac
  if [ -f "$src" ]; then cp -a "$src" "$BACKUP/"; fi
done
install -m 700 "$SCRIPT_DIR/ult_dl.py" "$ROOT/ult_dl.py"
cat > "$ROOT/ult-dl2" <<'LAUNCH'
#!/data/data/com.termux/files/usr/bin/bash
exec python "$HOME/ult-dl/ULT-DL22T/ult_dl.py" "$@"
LAUNCH
chmod 700 "$ROOT/ult-dl2"
install -m 700 "$ROOT/ult-dl2" "$PREFIX/bin/ult-dl2"
echo
echo "ULT-DL V2.2 installed."
echo "Backup: $BACKUP"
echo "Existing ~/.ult-dl configuration, database, queues and archives were preserved."
echo "Run: ult-dl"
if ! command -v yt-dlp >/dev/null 2>&1; then echo "MISSING: yt-dlp. Install with: python -m pip install --user 'yt-dlp[default]'"; fi
if ! command -v ffmpeg >/dev/null 2>&1; then echo "MISSING: ffmpeg. Install with: pkg install ffmpeg"; fi
if ! command -v node >/dev/null 2>&1; then echo "OPTIONAL/RECOMMENDED: Node.js for supported yt-dlp JavaScript runtimes: pkg install nodejs"; fi
if ! command -v termux-setup-storage >/dev/null 2>&1; then echo "Run termux-setup-storage if you want shared Android storage destinations."; fi
