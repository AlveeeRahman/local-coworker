# Sourced by deskdive-local and playwright-local: find the user's graphical session.
#
# The agent's background process is often started before anyone logs in, or over SSH, and then has
# no DISPLAY to pass on. Hermes hands over the literal text "${DISPLAY}" in that case. The user's
# systemd session knows the real one as soon as they log in, so it is asked when the given value
# does not point at a running X server.
display_is_live() {
  local value="${1:-}" number
  [[ "$value" =~ ^:([0-9]+)(\.[0-9]+)?$ ]] || { [[ -n "$value" && "$value" != *'$'* ]]; return; }
  number="${BASH_REMATCH[1]}"
  [[ -S "/tmp/.X11-unix/X$number" ]]
}

find_session_display() {
  local line name found_display="" found_auth=""
  [[ "${XAUTHORITY:-}" == *'$'* ]] && unset XAUTHORITY
  if display_is_live "${DISPLAY:-}"; then
    return 0
  fi
  unset DISPLAY
  export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
  while IFS= read -r line; do
    name="${line%%=*}"
    case "$name" in
      DISPLAY) found_display="${line#*=}" ;;
      XAUTHORITY) found_auth="${line#*=}" ;;
    esac
  done < <(systemctl --user show-environment 2>/dev/null || true)
  display_is_live "$found_display" || return 1
  export DISPLAY="$found_display"
  if [[ -n "$found_auth" ]]; then
    export XAUTHORITY="$found_auth"
  fi
}
