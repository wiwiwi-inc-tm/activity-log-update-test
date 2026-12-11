#!/bin/sh
name=${0##*/}
case "$name" in
  pkexec)
    printf 'pkexec %s %s\n' "$1" "$2" >> "$S6_PRIVILEGE_LOG"
    exit 126
    ;;
  zenity|kdialog)
    printf '%s %s\n' "$name" "$1" >> "$S6_PRIVILEGE_LOG"
    exit 1
    ;;
  sudo)
    printf 'terminal sudo %s %s\n' "$1" "$2" >> "$S6_PRIVILEGE_LOG"
    test "$(cat "$S6_PRIVILEGE_DECISION")" = approve || exit 1
    exec "$S6_REAL_SUDO" -n "$@"
    ;;
esac
