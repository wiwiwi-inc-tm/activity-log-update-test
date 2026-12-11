#!/usr/bin/env bash
set -euo pipefail

source tests/x11-dialog.sh
mkdir -p out/evidence
openbox > out/evidence/openbox-gtk.log 2>&1 &
for action in 'Not now' 'Close' 'Update and restart'; do
  timeout 35s tests/gtk/target/debug/gtk-confirmation-probe > out/evidence/result &
  probe=$!
  dialog_action "$action"
  wait "$probe"
  got=$(cat out/evidence/result)
  printf '%s -> %s\n' "$action" "$got" | tee -a out/evidence/gtk.log
  if [[ "$action" == 'Update and restart' ]]; then test "$got" = Ok; else test "$got" = Cancel; fi
done
