#!/usr/bin/env bash
# Install Local Coworker in an otherwise empty container, using only what config/dependencies.json declares.
#
# This is the test of whether the list of dependencies is complete: the container
# starts with nothing but its base system, gets exactly the declared packages,
# and then an ordinary user runs the documented install. Anything the list
# forgot shows up here as a failure, instead of on someone's machine.
#
#   docker run --rm -v "$PWD":/src:ro IMAGE bash /src/scripts/clean-room.sh apt  PACKAGE...
#   docker run --rm -v "$PWD":/src:ro IMAGE bash /src/scripts/clean-room.sh dnf  PACKAGE...
#
# PACKAGE... is the output of `local-coworker dependencies --apt core` (or --dnf core). It runs as
# root only to install those packages and create the user.
set -euo pipefail

if [[ "${1:-}" == "as-user" ]]; then
  cd "$HOME"
  project="$HOME/local-coworker"
  echo "== Local Coworker's own check of its dependencies"
  "$project/bin/local-coworker" dependencies | sed -n '1,12p'
  echo "== unit tests"
  (cd "$project" && python3 -I -m unittest discover -s tests > "$HOME/tests.txt" 2>&1) ||
    { grep -A 40 -E '^(FAIL|ERROR):' "$HOME/tests.txt"; exit 1; }
  tail -n 3 "$HOME/tests.txt"
  echo "== install"
  key="sk-or-v1-$(python3 -c 'import secrets; print(secrets.token_hex(24))')"   # made up here; sent nowhere
  umask 077
  printf '{"brain": "cloud", "providers": ["openrouter"], "key_openrouter": "%s",\n "components": ["memory", "skills"], "skill_packs": ["included", "hermes-optional"]}\n' "$key" > "$HOME/answers.json"
  "$project/install.sh" --answers "$HOME/answers.json" --root "$HOME/coworker" --no-links
  echo "== doctor"
  "$project/bin/local-coworker" doctor --root "$HOME/coworker" --ui none
  echo "== the agent starts"
  "$HOME/coworker/bin/coworker" --version
  echo "== the same install again changes nothing"
  "$project/install.sh" --answers "$HOME/answers.json" --root "$HOME/coworker" --no-links > "$HOME/again.txt" 2>&1 || { cat "$HOME/again.txt"; exit 1; }
  test -s "$HOME/coworker/skills/upstream/deep-research/SKILL.md"
  test -s "$HOME/coworker/skills/upstream/grill-me/SKILL.md"
  grep -q '"environment"' "$HOME/coworker/install-state.json"
  echo "clean-room install: ok"
  exit 0
fi

manager="${1:?usage: clean-room.sh apt|dnf PACKAGE...}"
shift
case "$manager" in
  apt)
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -qq
    apt-get install -y -qq --no-install-recommends "$@" >/dev/null
    ;;
  dnf)
    dnf install -y -q --setopt=install_weak_deps=False "$@" >/dev/null
    ;;
  *) echo "unknown package manager: $manager" >&2; exit 2 ;;
esac
echo "installed only: $*"
mkdir -p /work && useradd --create-home --home-dir /work/tester tester
cp -r /src /work/tester/local-coworker
chown -R tester /work/tester/local-coworker
exec runuser -u tester -- env HOME=/work/tester "PATH=$PATH" bash /work/tester/local-coworker/scripts/clean-room.sh as-user
