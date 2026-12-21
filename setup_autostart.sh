#!/bin/bash
# Register the installed DictaFern.app once per graphical login, for this user only.
set -euo pipefail
export PATH=/usr/bin:/bin:/usr/sbin:/sbin

if [[ $(uname -s) != Darwin || $EUID == 0 ]]; then
    echo "Run this on macOS as the signed-in user, without sudo." >&2
    exit 1
fi

label=io.github.bhargav-krishnamurthy.dictafern.autostart
domain="gui/$UID"
service="$domain/$label"
agents="$HOME/Library/LaunchAgents"
plist="$agents/$label.plist"

loaded() {
    launchctl print "$service" >/dev/null 2>&1
}

case "${1:---install}" in
    --status)
        launchctl print "$service"
        exit 0
        ;;
    --uninstall)
        if loaded; then
            launchctl bootout "$service"
        fi
        rm -f "$plist"
        echo "DictaFern login launch removed. A running copy stays open."
        exit 0
        ;;
    --install) ;;
    *)
        echo "Usage: $0 [--install | --status | --uninstall]" >&2
        exit 2
        ;;
esac

app="$HOME/Applications/DictaFern.app"
if [[ ! -d "$app" ]]; then
    app="/Applications/DictaFern.app"
fi
if [[ ! -x "$app/Contents/MacOS/DictaFern" ]] ||
   [[ $(plutil -extract CFBundleIdentifier raw "$app/Contents/Info.plist") != io.github.bhargav-krishnamurthy.dictafern ]]; then
    echo "Install DictaFern.app in ~/Applications or /Applications first." >&2
    exit 1
fi

mkdir -p "$agents"
temp=$(mktemp "$agents/.$label.XXXXXX")
trap 'rm -f "$temp"' EXIT
plutil -create xml1 "$temp"
plutil -insert Label -string "$label" "$temp"
plutil -insert LimitLoadToSessionType -string Aqua "$temp"
plutil -insert RunAtLoad -bool true "$temp"
# LaunchServices reuses an open copy. No KeepAlive, so Quit still works.
plutil -insert ProgramArguments -json '["/usr/bin/open","-g"]' "$temp"
plutil -insert ProgramArguments.2 -string "$app" "$temp"
plutil -lint -s "$temp"

if ! cmp -s "$temp" "$plist"; then
    if loaded; then
        launchctl bootout "$service"
    fi
    mv -f "$temp" "$plist"
fi
if ! loaded; then
    launchctl enable "$service"
    launchctl bootstrap "$domain" "$plist"
fi
launchctl print "$service" >/dev/null
echo "DictaFern will open at login from $app"
