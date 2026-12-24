#!/usr/bin/env bash
# Build the files of one release into a folder, from the commit that is checked out.
#
#   scripts/build-release.sh OUTDIR
#
# Writes, for the version in src/local_coworker/__init__.py:
#   local-coworker-<version>.tar.gz   Local Coworker, as one folder named local-coworker-<version>
#   get.sh                            the one-line installer, carrying that archive's version and SHA-256
#   VERSION                           the version number, for `local-coworker update` and get.sh to read
#   SHA256SUMS                        checksums of the three files above
#
# The release workflow runs this, and so does CI and the release test, so what
# is published is built the same way as what was tested.
set -euo pipefail
here="$(cd -- "$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")/.." && pwd -P)"
out="${1:?usage: scripts/build-release.sh OUTDIR}"
# The version is read from the commit too, like everything else that goes into the release.
version="$(git -C "$here" show HEAD:src/local_coworker/__init__.py | sed -n 's/^__version__ = "\(.*\)"$/\1/p')"
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "error: no version in src/local_coworker/__init__.py" >&2; exit 1; }
mkdir -p "$out"
out="$(cd -- "$out" && pwd -P)"
archive="local-coworker-$version.tar.gz"

# Files are taken from the commit, not the working folder, so nothing uncommitted
# or untracked can end up in a release. The repository's own CI settings are left
# out here, by name. (Marking them export-ignore in .gitattributes would do the
# same, but it also hides them from tools that read the repository as an archive:
# OpenSSF Scorecard then reports that there are no workflows.) The logo and banners
# in docs/assets are left out too: Local Coworker doesn't need them, and the name and logo
# are not under the code's licence. .gitattributes marks them export-ignore as well,
# for GitHub's own source downloads.
#
# Versions up to 1.0.x update themselves only to an archive that holds kit.sh and
# kit/cli.py, and then start kit.sh. These two small files let them.
prefix="local-coworker-$version"
git -C "$here" archive --format=tar --prefix="$prefix/" \
  HEAD -- . ':(exclude).github' ':(exclude)docs/assets' > "$out/release.tar"
shim="$(mktemp -d)"
trap 'rm -rf "$shim"' EXIT
mkdir -p "$shim/$prefix/kit"
echo "# Only here so that versions up to 1.0.x accept this archive. The program is in src/." > "$shim/$prefix/kit/cli.py"
printf '%s\n' '#!/usr/bin/env bash' '# The name of bin/local-coworker up to 1.0.x, which start this file after an update.' \
  'exec "$(dirname -- "$(readlink -f -- "$0")")/bin/local-coworker" "$@"' > "$shim/$prefix/kit.sh"
chmod 755 "$shim/$prefix/kit.sh"
chmod 644 "$shim/$prefix/kit/cli.py"
tar --append --file "$out/release.tar" --owner=0 --group=0 --numeric-owner --mtime="@$(git -C "$here" log -1 --format=%ct)" \
  -C "$shim" "$prefix/kit.sh" "$prefix/kit/cli.py"
gzip -n -9 < "$out/release.tar" > "$out/$archive"
rm "$out/release.tar"
sum="$(sha256sum "$out/$archive" | cut -d' ' -f1)"
git -C "$here" show HEAD:get.sh | sed -e "s/@VERSION@/$version/" -e "s/@SHA256@/$sum/" > "$out/get.sh"
grep -q "pinned_version=\"$version\" pinned_sha256=\"$sum\"" "$out/get.sh" ||
  { echo "error: get.sh was not given its version and checksum" >&2; exit 1; }
printf '%s\n' "$version" > "$out/VERSION"
(cd "$out" && sha256sum "$archive" get.sh VERSION > SHA256SUMS)
echo "built $version in $out"
