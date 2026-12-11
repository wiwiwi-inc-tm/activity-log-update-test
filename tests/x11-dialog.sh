dialog_window() {
  local window
  for _ in {1..75}; do
    window=$(xdotool search --onlyvisible --name '^Update Activity Log$' | head -n1 || true)
    if [[ -n "$window" ]]; then printf '%s\n' "$window"; return; fi
    sleep .2
  done
  return 1
}

dialog_action() {
  local action=$1 window width height x
  window=$(dialog_window)
  import -window "$window" "out/evidence/$action.png" || true
  xdotool windowactivate --sync "$window"
  if [[ "$action" == Close ]]; then
    xdotool key alt+F4
    return
  fi
  read -r width height < <(xdotool getwindowgeometry --shell "$window" |
    awk -F= '/^WIDTH=/ {w=$2} /^HEIGHT=/ {print w, $2}')
  # The captured GTK3 dialog has two equal-width buttons in its bottom row.
  case "$action" in
    'Update and restart') x=$((width / 4));;
    'Not now') x=$((3 * width / 4));;
    *) return 1;;
  esac
  xdotool mousemove --window "$window" "$x" "$((height - 16))" click 1
}
