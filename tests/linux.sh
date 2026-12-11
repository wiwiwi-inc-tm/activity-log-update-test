#!/usr/bin/env bash
set -euo pipefail

bundle=$1
export TMPDIR="$PWD/out/tmp"
export XDG_RUNTIME_DIR="$PWD/out/runtime"
export NO_AT_BRIDGE=0
export RUST_LOG=tauri_plugin_updater=debug
state="$TMPDIR/activity-updater-s0"
log="$state/events.log"
mkdir -p "$state" "$XDG_RUNTIME_DIR" out/evidence out/bin
chmod 700 "$XDG_RUNTIME_DIR"
printf 's0-persistence-marker' > "$state/fixture"
trap 'test ! -f "$log" || cat "$log"; cp -f "$log" out/evidence/ 2>/dev/null || true' EXIT

asset="$PWD/out/s0-1.0.0.$bundle"
curl --fail --silent --show-error --location --retry 4 \
  "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/download/v1.0.0/s0-1.0.0.$bundle" -o "$asset"

case "$bundle" in
  appimage)
    chmod +x "$asset"
    export APPIMAGE_EXTRACT_AND_RUN=1
    app="$asset"
    ;;
  deb|rpm)
    if [[ "$bundle" == deb ]]; then
      sudo dpkg -i "$asset"
    else
      sudo rpm -U "$asset"
    fi
    app="$(command -v activity-log-update-test)"
    # The runner has no interactive PolicyKit agent. Keep package install real, and
    # record exactly which privilege commands would have prompted.
    export S0_PRIVILEGE_LOG="$PWD/out/evidence/privilege.log"
    export S0_PRIVILEGE_DECISION="$PWD/out/privilege-decision"
    export S0_REAL_SUDO="$(command -v sudo)"
    cat > out/bin/pkexec <<'SH'
#!/bin/sh
printf 'pkexec %s %s\n' "$1" "$2" >> "$S0_PRIVILEGE_LOG"
exit 126
SH
    cat > out/bin/zenity <<'SH'
#!/bin/sh
printf 'zenity %s\n' "$1" >> "$S0_PRIVILEGE_LOG"
exit 1
SH
    cat > out/bin/kdialog <<'SH'
#!/bin/sh
printf 'kdialog %s\n' "$1" >> "$S0_PRIVILEGE_LOG"
exit 1
SH
    cat > out/bin/sudo <<'SH'
#!/bin/sh
printf 'terminal sudo %s %s\n' "$1" "$2" >> "$S0_PRIVILEGE_LOG"
test "$(cat "$S0_PRIVILEGE_DECISION")" = approve || exit 1
exec "$S0_REAL_SUDO" -n "$@"
SH
    chmod +x out/bin/*
    export PATH="$PWD/out/bin:$PATH"
    ;;
esac

openbox > out/evidence/openbox.log 2>&1 &
"$app" > out/evidence/app.log 2>&1 &
original=$!

wait_for() {
  local pattern=$1 count=${2:-1}
  for _ in {1..120}; do
    if [[ -f "$log" ]] && [[ $(grep -cE "$pattern" "$log" || true) -ge "$count" ]]; then return; fi
    sleep .5
  done
  echo "Timed out waiting for $pattern ($count)" >&2
  exit 1
}

command_run() {
  printf '%s' "$1" > "$state/next"
  mv "$state/next" "$state/command"
}

dialog_window() {
  for _ in {1..75}; do
    local window
    window=$(xdotool search --onlyvisible --name '^Update Activity Log$' | head -n1 || true)
    if [[ -n "$window" ]]; then printf '%s\n' "$window"; return; fi
    sleep .4
  done
  return 1
}

click_button() {
  local action=$1
  dialog_window >/dev/null
  import -window "$(dialog_window)" "out/evidence/$action.png" || true
  /usr/bin/python3 tests/gtk-button.py "$action"
}

wait_for '^1\.0\.0 .*started'
command_run bad
wait_for '^1\.0\.0 .*failed.*(Minisign|Signature)'
kill -0 "$original"

if [[ "$bundle" == appimage ]]; then
  command_run dialog
  click_button 'Not now'
  wait_for '^1\.0\.0 .*dialog=Cancel'
  wait_for '^1\.0\.0 .*declined'

  command_run dialog
  window=$(dialog_window)
  xdotool windowactivate --sync "$window" key alt+F4
  wait_for '^1\.0\.0 .*dialog=Cancel' 2
  wait_for '^1\.0\.0 .*declined' 2
  kill -0 "$original"
  command_run dialog
  click_button 'Update and restart'
  wait_for '^1\.0\.0 .*dialog=Ok'
else
  printf deny > "$S0_PRIVILEGE_DECISION"
  command_run install
  wait_for '^1\.0\.0 .*failed.*PackageInstallFailed'
  kill -0 "$original"
  printf approve > "$S0_PRIVILEGE_DECISION"
  command_run install
  wait_for '^1\.0\.0 .*installed; requesting restart'
fi
wait_for '^1\.0\.1 .*started.*fixture="s0-persistence-marker"'
if [[ -f out/evidence/privilege.log ]]; then cat out/evidence/privilege.log; fi
