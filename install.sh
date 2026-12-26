#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
BIN_DIR="${TUTTI_INSTALL_DIR:-$HOME/.local/bin}"
TUTTI_BUS="${TUTTI_BUS:-$HOME/.tutti}"
RULES_DIR="$TUTTI_BUS/rules"
INSTALL_SKILL=0
INSTALL_LAUNCHD=0

for arg in "$@"; do
  case "$arg" in
    --with-skill) INSTALL_SKILL=1 ;;
    --launchd) INSTALL_LAUNCHD=1 ;;
    -h|--help)
      echo "Usage: ./install.sh [--with-skill] [--launchd]"
      echo "  --with-skill   Install skills/tutti/SKILL.md into detected AI agent skill directories"
      echo "  --launchd      (macOS) Register tutti-queue as a background LaunchAgent"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 1
      ;;
  esac
done

command -v python3 >/dev/null || { echo "Error: python3 (3.9+) is required." >&2; exit 1; }
command -v git >/dev/null || { echo "Error: git is required." >&2; exit 1; }
command -v tmux >/dev/null || { echo "Warning: tmux not found; install tmux before dispatching tasks." >&2; }

mkdir -p "$BIN_DIR" "$RULES_DIR" "$TUTTI_BUS/tasks" "$TUTTI_BUS/logs"

EXEC_FILES=(tutti cx cx-run cx-report see-progress tutti-queue tutti-gc tutti-own tutti-ultra tutti-bridge gemini-run)
LIB_FILES=(tutti_config.py tutti_policy.py gemini_policy.py claude_policy.py)

for f in "${EXEC_FILES[@]}"; do
  install -m 755 "$ROOT/bin/$f" "$BIN_DIR/$f"
done

for f in "${LIB_FILES[@]}"; do
  install -m 644 "$ROOT/bin/$f" "$BIN_DIR/$f"
done

if [[ ! -f "$BIN_DIR/engines.json" ]]; then
  install -m 644 "$ROOT/bin/engines.json" "$BIN_DIR/engines.json"
  echo "Initialized $BIN_DIR/engines.json"
else
  echo "Kept existing $BIN_DIR/engines.json (template at $ROOT/bin/engines.json)"
fi

for r in rules.md lint.json known-reds.json concurrency.json; do
  if [[ ! -f "$RULES_DIR/$r" ]]; then
    install -m 644 "$ROOT/rules/$r" "$RULES_DIR/$r"
  fi
done

echo "Installed Tutti CLI to $BIN_DIR"
echo "Detected engines:"
for cli in codex claude agy; do
  if command -v "$cli" >/dev/null 2>&1; then
    echo "  [ok] $cli -> $(command -v "$cli")"
  else
    echo "  [--] $cli (not in PATH)"
  fi
done

if [[ "$INSTALL_SKILL" -eq 1 ]]; then
  for base in "$HOME/.claude/skills" "$HOME/.codex/skills" "$HOME/.gemini/antigravity/skills"; do
    mkdir -p "$base/tutti"
    install -m 644 "$ROOT/skills/tutti/SKILL.md" "$base/tutti/SKILL.md"
    echo "Installed skill -> $base/tutti/SKILL.md"
  done
fi

if [[ "$INSTALL_LAUNCHD" -eq 1 ]]; then
  if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "Skipping --launchd (macOS only)."
  else
    PLIST="$HOME/Library/LaunchAgents/com.tutti.queue.plist"
    mkdir -p "$HOME/Library/LaunchAgents"
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>EnvironmentVariables</key>
	<dict>
		<key>LANG</key>
		<string>en_US.UTF-8</string>
		<key>LC_ALL</key>
		<string>en_US.UTF-8</string>
		<key>PATH</key>
		<string>$BIN_DIR:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
	</dict>
	<key>KeepAlive</key>
	<true/>
	<key>Label</key>
	<string>com.tutti.queue</string>
	<key>ProgramArguments</key>
	<array>
		<string>$(command -v python3)</string>
		<string>$BIN_DIR/tutti-queue</string>
		<string>serve</string>
	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>StandardErrorPath</key>
	<string>$TUTTI_BUS/logs/tutti-queue.err.log</string>
	<key>StandardOutPath</key>
	<string>$TUTTI_BUS/logs/tutti-queue.out.log</string>
	<key>ThrottleInterval</key>
	<integer>5</integer>
</dict>
</plist>
EOF
    launchctl bootout "gui/$(id -u)" "$PLIST" 2>/dev/null || true
    launchctl bootstrap "gui/$(id -u)" "$PLIST"
    echo "Started LaunchAgent com.tutti.queue"
  fi
fi

if [[ ":$PATH:" != *":$BIN_DIR:"* ]]; then
  echo ""
  echo "Note: add $BIN_DIR to your PATH, e.g.:"
  echo "  export PATH=\"$BIN_DIR:\$PATH\""
fi
echo "Done. Run 'tutti guide' or 'tutti status --json' to verify."
