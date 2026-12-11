#!/usr/bin/env bash
set -euo pipefail

export NO_AT_BRIDGE=0
mkdir -p out/evidence
openbox > out/evidence/openbox-gtk.log 2>&1 &
for action in 'Not now' 'Close' 'Update and restart'; do
  tests/gtk/target/debug/gtk-confirmation-probe > out/evidence/result &
  probe=$!
  window=""
  for _ in {1..75}; do
    window=$(xdotool search --onlyvisible --name '^Update Activity Log$' | head -n1 || true)
    [[ -z "$window" ]] || break
    sleep .2
  done
  test -n "$window"
  import -window "$window" "out/evidence/$action.png" || true
  if [[ "$action" == Close ]]; then
    xdotool windowactivate --sync "$window" key alt+F4
  else
    /usr/bin/python3 tests/gtk-button.py "$action"
  fi
  wait "$probe"
  got=$(cat out/evidence/result)
  printf '%s -> %s\n' "$action" "$got" | tee -a out/evidence/gtk.log
  if [[ "$action" == 'Update and restart' ]]; then test "$got" = Ok; else test "$got" = Cancel; fi
done
