#!/bin/sh
# Fetch museum changes automatically on this Mac, using macOS's own scheduler.
#
#   scripts/schedule-updates.sh install     Start the schedule
#   scripts/schedule-updates.sh run         Run it once now, in the background
#   scripts/schedule-updates.sh status      Show the schedule and the latest log
#   scripts/schedule-updates.sh uninstall   Stop the schedule
#
# It starts every day at 12:00, or when the Mac next wakes. The command itself does
# nothing until 5 days have passed since the last complete update, so a day when the
# Mac or the database was off is made up for on the next one.
set -eu

name="local.archaeosearch.updates"
project=$(cd "$(dirname "$0")/.." && pwd)
plist="$HOME/Library/LaunchAgents/$name.plist"
log="$HOME/Library/Logs/ArchaeoSearch/updates.log"
domain="gui/$(id -u)"

case "${1:-}" in
install)
    uv=$(command -v uv) || { echo "error: uv is not installed" >&2; exit 1; }
    [ -f "$project/.env" ] || { echo "error: create .env first" >&2; exit 1; }
    mkdir -p "$(dirname "$plist")" "$(dirname "$log")"
    rm -f "$plist"
    # plutil writes each value, so paths with special characters stay correct.
    plutil -create xml1 "$plist"
    plutil -insert Label -string "$name" "$plist"
    plutil -insert WorkingDirectory -string "$project" "$plist"
    plutil -insert StandardOutPath -string "$log" "$plist"
    plutil -insert StandardErrorPath -string "$log" "$plist"
    plutil -insert StartCalendarInterval -json '{"Hour": 12, "Minute": 0}' "$plist"
    plutil -insert ProgramArguments -array "$plist"
    # caffeinate keeps the Mac awake until the update ends.
    for argument in /usr/bin/caffeinate -i "$uv" run --env-file .env \
        python -m app.ingestion met --changed --every-days 5; do
        plutil -insert ProgramArguments -string "$argument" -append "$plist"
    done
    launchctl bootout "$domain/$name" 2>/dev/null || true
    launchctl bootstrap "$domain" "$plist"
    echo "Installed. Log: $log"
    ;;
run)
    launchctl kickstart "$domain/$name"
    echo "Started. Log: $log"
    ;;
status)
    launchctl print "$domain/$name" 2>/dev/null |
        grep -E '^	(state|runs|last exit code) =' || echo "Not installed."
    [ ! -f "$log" ] || tail -n 15 "$log"
    ;;
uninstall)
    launchctl bootout "$domain/$name" 2>/dev/null || true
    rm -f "$plist"
    echo "Uninstalled."
    ;;
*)
    echo "usage: $0 install | run | status | uninstall" >&2
    exit 2
    ;;
esac
