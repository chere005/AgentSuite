#!/bin/bash
# Runs a Godot project's rounded-corner shots with the real renderer, in a window nobody sees, and
# judges them. On a Mac or in Git Bash on a PC.
#
#   run.sh [--out dir] [--keep] [--no-lint] project-dir shots-script [-- args for the script]
#
#   project-dir    the folder with project.godot
#   shots-script   the project's script (extends SceneTree) that draws its scenes and calls
#                  round_check.gd's shoot(); it gets ROUND_CHECK_GD (the path of round_check.gd)
#                  and `out=<dir>` after `--`
#   --out dir      where shots and crops go (default: a temp folder, removed when all is well)
#   --keep         keep the shots even when everything passed
#   args           e.g. `scales=1,1.25 sizes=1280x800` to narrow the run
#
# Hidden from the start: on a Mac Godot runs through a wrapper bundle marked LSUIElement (no Dock icon;
# a link to the installed Godot, nothing is copied or re-signed), and on both systems a temporary
# override.cfg makes the window borderless, transparent, unfocusable and 64 pixels wide; the script's
# first act (round_check.gd hide_window) moves it off every screen. override.cfg is removed afterwards;
# a project that already has one is left alone and the run refuses.
# One Godot process, never in parallel with another: it waits for a running one to finish.
# Set GODOT if Godot is not in its usual place.
set -uo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out=""; keep=""; lint=1
while [ $# -gt 0 ]; do
  case "$1" in
    --out) out=$2; shift ;;
    --keep) keep=1 ;;
    --no-lint) lint="" ;;
    *) break ;;
  esac
  shift
done
[ $# -ge 2 ] || { sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
project="$(cd "$1" && pwd)"; script=$2; shift 2
[ "${1:-}" = "--" ] && shift
[ -f "$project/project.godot" ] || { echo "no project.godot in $project" >&2; exit 2; }
command -v node >/dev/null || { echo "node is needed to measure the shots" >&2; exit 2; }

status=0
if [ -n "$lint" ]; then
  py=python3; python3 -c "" >/dev/null 2>&1 || py="py -X utf8"  # Windows has a python3 that only opens the Store
  $py -B "$here/lint.py" "$project" || status=1
fi

made_out=""
if [ -z "$out" ]; then out=$(mktemp -d "${TMPDIR:-/tmp}/round-check.XXXXXX"); made_out=1; fi
mkdir -p "$out/shots"; out="$(cd "$out" && pwd)"
rm -f "$out"/shots/*.png "$out"/shots/*.json "$out"/shots/*.lint 2>/dev/null
rm -rf "$out/crops"

case "$(uname -s)" in
  Darwin)
    real=${GODOT:-/Applications/Godot.app/Contents/MacOS/Godot}
    [ -x "$real" ] || { echo "Godot not found at $real: set GODOT" >&2; exit 2; }
    agent="${TMPDIR:-/tmp}/round-check-godot/GodotAgent.app"
    mkdir -p "$agent/Contents/MacOS"
    ln -sf "$real" "$agent/Contents/MacOS/Godot"
    cat > "$agent/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>Godot</string>
<key>CFBundleIdentifier</key><string>com.seancheren.round-check.godot-agent</string>
<key>CFBundleName</key><string>GodotAgent</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleVersion</key><string>1</string>
<key>LSUIElement</key><true/>
<key>NSHighResolutionCapable</key><true/>
</dict></plist>
PLIST
    godot="$agent/Contents/MacOS/Godot"
    # Godot activates itself when its bundle id is not the one it was launched under: say it is.
    export __CFBundleIdentifier=com.seancheren.round-check.godot-agent ;;
  MINGW*|MSYS*) godot=${GODOT:-$HOME/ThirdParty/godot/4.6-stable/Godot_v4.6-stable_win64_console.exe} ;;
  *) godot=${GODOT:-godot} ;;
esac

cfg="$project/override.cfg"
[ -e "$cfg" ] && { echo "$cfg already exists; not touching it" >&2; exit 2; }
lock="${TMPDIR:-/tmp}/round-check-godot.lock"
mkdir -p "$(dirname "$lock")"
waited=0
until mkdir "$lock" 2>/dev/null; do  # one check at a time; a lock whose owner is gone is taken over
  owner=$(cat "$lock/pid" 2>/dev/null || true)
  if [ -n "$owner" ] && ! kill -0 "$owner" 2>/dev/null; then rm -f "$lock/pid"; rmdir "$lock" 2>/dev/null; continue; fi
  [ $((waited % 30)) -eq 0 ] && echo "round-check: waiting for another round check to finish (pid ${owner:-?})" >&2
  sleep 2; waited=$((waited + 2))
done
echo $$ > "$lock/pid"
cleanup() { rm -f "$cfg" "$lock/pid"; rmdir "$lock" 2>/dev/null; return 0; }
trap cleanup EXIT
waited=0
while pgrep -x Godot >/dev/null 2>&1; do  # one Godot at a time on a machine; never stopped from here
  [ $((waited % 30)) -eq 0 ] && echo "round-check: waiting for a running Godot to finish" >&2
  sleep 2; waited=$((waited + 2))
done
sh "$here/../../quiet-time.sh" yield "round check"  # a timing test of any project first; shoot() asks again before every shot
cat > "$cfg" <<'CFG'
[application]
config/project_settings_override=""
run/low_processor_mode=false
[display]
window/size/borderless=true
window/size/transparent=true
window/size/no_focus=true
window/size/mode=0
window/per_pixel_transparency/allowed=true
CFG

log="$out/godot.log"
ROUND_CHECK_GD="$here/round_check.gd" ROUND_CHECK_OUT="$out/shots" "$godot" --path "$project" --resolution 64x64 -s "$script" -- "out=$out/shots" "$@" > "$log" 2>&1 &
pid=$!
limit=${ROUND_CHECK_SECONDS:-900}; n=0
while kill -0 $pid 2>/dev/null; do
  sh "$here/../../quiet-time.sh" yield "round check" 2>/dev/null  # paused for a timing test: that is not counted
  sleep 1; n=$((n + 1))
  if [ $n -ge "$limit" ]; then echo "the shots took over ${limit}s: stopped" >&2; kill $pid; status=1; break; fi
done
wait $pid; rc=$?
rm -f "$cfg"
if [ $rc -ne 0 ]; then echo "the shots script failed (exit $rc); the end of its log:" >&2; tail -15 "$log" >&2; status=1; fi
if grep -E "SCRIPT ERROR|Parse Error" "$log" >/dev/null; then echo "the shots script logged script errors:" >&2; grep -E -A2 "SCRIPT ERROR|Parse Error" "$log" | head -30 >&2; status=1; fi

ignore=()
[ -f "$project/tests/round-ignore.json" ] && ignore=(--ignore "$project/tests/round-ignore.json")
node "$here/check.mjs" --out "$out/crops" ${ignore[@]+"${ignore[@]}"} "$out/shots" || status=1
if [ $status -ne 0 ] || [ -n "$keep" ] || [ -z "$made_out" ]; then echo "shots and crops: $out"; else rm -rf "$out"; fi
exit $status
