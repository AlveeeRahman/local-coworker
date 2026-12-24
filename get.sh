#!/usr/bin/env bash
# Local Coworker: download a released version, check it, and start its installer.
#
#   curl -fsSL https://github.com/AlveeeRahman/local-coworker/releases/latest/download/get.sh | bash
#   curl -fsSL .../get.sh | bash -s -- --dry-run      arguments after -- go to the installer
#
# The copy of this script attached to a release carries the version and the
# SHA-256 of that release's archive, so the archive is checked against a value
# you can read here before anything in it runs. Read it first if you like:
#   curl -fsSL .../get.sh -o get.sh && less get.sh && bash get.sh
#
# Environment:
#   LOCAL_COWORKER_VERSION   install this version (for example 1.0.0) instead
#   LOCAL_COWORKER_HOME      where Local Coworker itself is kept (default ~/.local/share/local-coworker)
#   LOCAL_COWORKER_NO_RUN    set to 1 to download and check only
#   LOCAL_COWORKER_RELEASES  another place to download from (a mirror, or a test server)
#
# It needs Linux, bash, curl, tar and sha256sum. It never runs sudo and writes
# only under LOCAL_COWORKER_HOME until the installer it starts asks you where
# to install.

# The whole script is one function, so a partly downloaded copy runs nothing.
main() {
  set -euo pipefail
  local repo="AlveeeRahman/local-coworker"
  local pinned_version="@VERSION@" pinned_sha256="@SHA256@"   # filled in when a release is built
  local releases="${LOCAL_COWORKER_RELEASES:-https://github.com/$repo/releases}"
  local home="${LOCAL_COWORKER_HOME:-$HOME/.local/share/local-coworker}"
  local version="${LOCAL_COWORKER_VERSION:-}" want="" tool work archive have listing proto

  fail() { echo "error: $*" >&2; exit 1; }

  [[ "$(uname -s)" == "Linux" ]] || fail "Local Coworker supports Linux for now. This is $(uname -s)."
  [[ "$(uname -m)" == "x86_64" ]] || fail "Local Coworker supports x86_64 for now. This is $(uname -m)."
  [[ "${EUID:-$(id -u)}" -ne 0 ]] || fail "do not run this as root. It installs into your home folder."
  for tool in curl tar sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || fail "$tool is needed. On Ubuntu: sudo apt install $tool"
  done
  case "$releases" in
    https://*) proto="=https" ;;
    http://127.0.0.1:*|http://localhost:*) proto="=http" ;;
    *) fail "LOCAL_COWORKER_RELEASES must be an https:// address" ;;
  esac
  fetch() { curl --fail --silent --show-error --location --proto "$proto" --retry 3 --max-time 600 "$@"; }

  # Which version, and which checksum to hold it to.
  if [[ -z "$version" && "$pinned_version" != @*@ ]]; then
    version="$pinned_version"
    want="$pinned_sha256"
  fi
  if [[ -z "$version" ]]; then
    version="$(fetch "$releases/latest/download/VERSION" | tr -d '[:space:]')" ||
      fail "could not find the latest release at $releases"
  fi
  version="${version#v}"
  [[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.]+)?$ ]] || fail "'$version' is not a version number"
  archive="local-coworker-$version.tar.gz"

  work="$(mktemp -d)"
  trap 'rm -rf "$work"' EXIT
  echo "Local Coworker $version"
  echo "  downloading $archive"
  fetch --output "$work/$archive" "$releases/download/v$version/$archive" ||
    fail "version $version could not be downloaded from $releases"
  if [[ -z "$want" ]]; then
    # Not the version this script was released with: use that release's own list.
    want="$(fetch "$releases/download/v$version/SHA256SUMS" | awk -v name="$archive" '$2 == name || $2 == "*" name {print $1}')"
  fi
  [[ "$want" =~ ^[0-9a-f]{64}$ ]] || fail "no checksum was found for $archive. Nothing was unpacked."
  have="$(sha256sum "$work/$archive" | cut -d' ' -f1)"
  [[ "$have" == "$want" ]] ||
    fail "$archive does not match its checksum (got ${have:0:16}..., expected ${want:0:16}...). Nothing was unpacked."
  echo "  checksum verified"

  # Provenance is checked when the GitHub CLI is here to do it. It proves the
  # archive was built by this repository's release workflow.
  if [[ "$releases" == https://github.com/* ]] && command -v gh >/dev/null 2>&1; then
    if gh attestation verify "$work/$archive" --repo "$repo" >/dev/null 2>&1; then
      echo "  build provenance verified (gh attestation verify)"
    elif [[ "${LOCAL_COWORKER_REQUIRE_PROVENANCE:-}" == "1" ]]; then
      fail "build provenance could not be verified. Nothing was unpacked."
    else
      echo "  build provenance not checked (gh could not verify it; it needs a signed-in gh and network access)"
    fi
  fi

  # Unpack only an archive that holds exactly one folder of the expected name.
  listing="$(tar -tzf "$work/$archive")" || fail "$archive could not be read"
  if grep -qvE "^local-coworker-$version(/|\$)" <<<"$listing" || grep -qE '(^|/)\.\.(/|$)' <<<"$listing"; then
    fail "$archive holds files outside local-coworker-$version/. Nothing was unpacked."
  fi
  mkdir -p "$home/versions"
  rm -rf "$home/versions/.incoming"
  mkdir "$home/versions/.incoming"
  tar -xzf "$work/$archive" -C "$home/versions/.incoming" --no-same-owner
  # The new copy must start before it replaces the one that works.
  if command -v python3 >/dev/null 2>&1; then
    have="$home/versions/.incoming/local-coworker-$version"
    [[ -x "$have/bin/local-coworker" ]] && have="$have/bin/local-coworker" || have="$have/kit.sh"     # its name up to 1.0.x
    have="$("$have" --version 2>/dev/null || true)"
    [[ "$have" == "local-coworker $version" ]] ||
      fail "the unpacked version did not start (it answered '${have:-nothing}'). The previous copy, if any, was left in place."
  fi
  rm -rf "$home/versions/$version"
  mv "$home/versions/.incoming/local-coworker-$version" "$home/versions/$version"
  rmdir "$home/versions/.incoming"
  ln -sfn "versions/$version" "$home/current.new"
  mv -T "$home/current.new" "$home/current"
  echo "  unpacked to $home/versions/$version"

  if [[ "${LOCAL_COWORKER_NO_RUN:-}" == "1" ]]; then
    echo "Not started (LOCAL_COWORKER_NO_RUN=1). Start it with: $home/current/install.sh"
    exit 0
  fi
  trap - EXIT
  rm -rf "$work"
  exec "$home/current/install.sh" "$@"
}

main "$@"
