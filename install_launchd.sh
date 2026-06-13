#!/bin/bash
# install_launchd.sh — Installs a macOS LaunchAgent that runs fetch_orca.py
# every morning at 8:00 AM. Run once to set it up.

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_NAME="com.ryan.orca.update"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_FILE="$PLIST_DIR/$PLIST_NAME.plist"

mkdir -p "$PLIST_DIR"

# Write the plist
cat > "$PLIST_FILE" << EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>

    <key>ProgramArguments</key>
    <array>
        <string>/bin/bash</string>
        <string>${SCRIPT_DIR}/update.sh</string>
    </array>

    <!-- Run every day at 8:00 AM -->
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>8</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>

    <key>StandardOutPath</key>
    <string>${SCRIPT_DIR}/data/launchd.log</string>
    <key>StandardErrorPath</key>
    <string>${SCRIPT_DIR}/data/launchd.log</string>

    <!-- Give launchd a PATH that includes conda so 'python' resolves correctly -->
    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>${HOME}/miniforge3/bin:${HOME}/miniforge3/condabin:/usr/local/bin:/usr/bin:/bin</string>
        <key>HOME</key>
        <string>${HOME}</string>
    </dict>

    <!-- Don't run at load — only on schedule -->
    <key>RunAtLoad</key>
    <false/>

    <!-- Keep trying if Mac was asleep during scheduled time -->
    <key>StartInterval</key>
    <integer>3600</integer>
</dict>
</plist>
EOF

# Unload existing (if any) then load fresh
launchctl unload "$PLIST_FILE" 2>/dev/null || true
launchctl load -w "$PLIST_FILE"

echo ""
echo "✅  LaunchAgent installed!"
echo "    ORCA data will be fetched automatically every morning at 8:00 AM."
echo ""
echo "    To check status:     launchctl list | grep orca"
echo "    To see logs:         tail -f $SCRIPT_DIR/data/update.log"
echo "    To run now:          bash $SCRIPT_DIR/update.sh"
echo "    To uninstall:        launchctl unload $PLIST_FILE && rm $PLIST_FILE"
echo ""
