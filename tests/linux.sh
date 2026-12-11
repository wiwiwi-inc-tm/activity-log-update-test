#!/usr/bin/env bash
set -euo pipefail

bundle=$1
export TMPDIR="$PWD/out/tmp"
export XDG_RUNTIME_DIR="$PWD/out/runtime"
export XDG_CONFIG_HOME="$PWD/out/config"
export XDG_CACHE_HOME="$PWD/out/cache"
source tests/x11-dialog.sh
export RUST_LOG=tauri_plugin_updater=debug
state="$TMPDIR/activity-updater-s0"
log="$state/events.log"
mkdir -p "$state" "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME/activity-log" "$XDG_CACHE_HOME/activity-log" out/evidence out/bin
chmod 700 "$XDG_RUNTIME_DIR"
printf 's0-persistence-marker' > "$state/fixture"
settings="$XDG_CONFIG_HOME/activity-log/config.toml"
cache="$XDG_CACHE_HOME/activity-log/day.json"
printf 'fixture-setting' > "$settings"
printf 'fixture-cache' > "$cache"
sha256sum "$settings" "$cache" > out/evidence/data.sha256
trap 'test ! -f "$log" || cat "$log"; cp -f "$log" out/evidence/ 2>/dev/null || true' EXIT

extension=$bundle
if [[ "$bundle" == appimage ]]; then extension=AppImage; fi
asset="$PWD/out/s0-1.0.0.$extension"
curl --fail --silent --show-error --location --retry 4 \
  "https://github.com/wiwiwi-inc-tm/activity-log-update-test/releases/download/v1.0.0/s0-1.0.0.$extension" -o "$asset"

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

wait_for '^1\.0\.0 .*started'
command_run bad
wait_for '^1\.0\.0 .*failed.*(Minisign|Signature)'
kill -0 "$original"

if [[ "$bundle" == appimage ]]; then
  command_run dialog
  dialog_action 'Not now'
  wait_for '^1\.0\.0 .*dialog=Cancel'
  wait_for '^1\.0\.0 .*declined'

  command_run dialog
  dialog_action Close
  wait_for '^1\.0\.0 .*dialog=Cancel' 2
  wait_for '^1\.0\.0 .*declined' 2
  kill -0 "$original"
  command_run dialog
  dialog_action 'Update and restart'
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
sha256sum --check out/evidence/data.sha256 | tee out/evidence/persistence.txt
