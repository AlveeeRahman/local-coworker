#!/usr/bin/env bash
# Build the Tandem engine inside an NVIDIA CUDA development container, with no GPU present.
#
# A hosted runner has no GPU, so the engine cannot be run there. What can be
# proved is everything up to that point for a given CUDA version: the pinned
# source is fetched, the patches apply, CMake configures against that toolkit,
# and the server compiles and links (against the toolkit's stub of the driver
# library, since there is no driver). The binary is then inspected: the only
# shared library it may be missing is the one the GPU driver provides.
#
#   docker run --rm -v "$PWD":/src:ro nvidia/cuda:<version>-devel-<os> \
#     bash /src/scripts/cuda-build-check.sh 89 PACKAGE...
#
# The first argument is the CUDA compute capability to compile for (89 is the
# RTX 40 series). PACKAGE... is `local-coworker dependencies --apt core` plus cmake and
# build-essential; the CUDA toolkit comes from the image.
set -euo pipefail

if [[ "${1:-}" == "as-user" ]]; then
  arch="$2"
  project="$HOME/local-coworker"
  root="$HOME/engine-check"
  echo "== toolkit"
  nvcc --version | tail -n 2
  # A machine with an NVIDIA GPU has the driver, and the driver brings libcuda.so.1. This
  # container has neither, and the final link needs that library to resolve its symbols. The
  # toolkit ships a stub of it for exactly this purpose (building where there is no GPU), so the
  # stub stands in for the driver while the engine is linked, and is taken away again before the
  # result is inspected.
  stub="$(dirname "$(dirname "$(readlink -f "$(command -v nvcc)")")")/lib64/stubs/libcuda.so"
  test -f "$stub" || { echo "error: the toolkit has no libcuda stub at $stub" >&2; exit 1; }
  mkdir -p "$HOME/driver-stand-in"
  ln -sf "$stub" "$HOME/driver-stand-in/libcuda.so.1"
  echo "== build"
  LD_LIBRARY_PATH="$HOME/driver-stand-in:${LD_LIBRARY_PATH:-}" \
    "$project/bin/local-coworker" add engine --cuda-arch "$arch" --root "$root" --ui none --no-links
  binary="$root/engine/build/bin/llama-server"
  test -x "$binary"
  ls -l "$binary" | awk '{print "built:", $5, "bytes"}'
  echo "== does it start? (with the stub in place of the driver; it cannot find a GPU either way)"
  LD_LIBRARY_PATH="$HOME/driver-stand-in:${LD_LIBRARY_PATH:-}" timeout 60 "$binary" --version 2>&1 | head -n 5 ||
    echo "(it did not report a version without a driver; that is not counted as a failure)"
  echo "== libraries it needs that are not in this container"
  missing="$(ldd "$binary" | awk '/not found/ {print $1}' | sort -u | tr '\n' ' ')"
  echo "${missing:-none}"
  for library in $missing; do
    case "$library" in
      libcuda.so.1|libnvidia-ml.so.1) ;;     # these come with the GPU driver, never with the toolkit
      *) echo "error: the engine needs $library, which neither the toolkit nor the driver provides" >&2; exit 1 ;;
    esac
  done
  echo "engine build for CUDA architecture $arch: ok"
  exit 0
fi

arch="${1:?usage: cuda-build-check.sh ARCH PACKAGE...}"
shift
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends "$@" >/dev/null
echo "installed only: $*"
mkdir -p /work && useradd --create-home --home-dir /work/tester tester
cp -r /src /work/tester/local-coworker
chown -R tester /work/tester/local-coworker
exec runuser -u tester -- env HOME=/work/tester "PATH=$PATH" "LD_LIBRARY_PATH=${LD_LIBRARY_PATH:-}" \
  bash /work/tester/local-coworker/scripts/cuda-build-check.sh as-user "$arch"
