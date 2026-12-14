#!/usr/bin/env bash
# Kokkos (OpenMP+Serial, no CUDA) into the conda prefix. Idempotent via stamp.
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

KOKKOS_TAG=4.1.00

STAMP="kokkos-$KOKKOS_TAG"
EXTRA_ARGS=()
if [[ "$(uname -s)" == Darwin ]]; then
  # macOS only: build against the SDK setup/common.sh chose. Kokkos's exported
  # Kokkos::LIBDL target names the SDK's usr/include; when that is another SDK than the
  # one a module builds with, the module finds the wrong C headers (CCAKE: "<cstddef>
  # tried including <stddef.h> but didn't find libc++'s"). The SDK is in the stamp, so a
  # different choice rebuilds Kokkos.
  STAMP="kokkos-$KOKKOS_TAG-$(basename "${SDKROOT:-default}" .sdk)"
  EXTRA_ARGS=(${SDKROOT:+-DCMAKE_OSX_SYSROOT="$SDKROOT"})
fi

if has_stamp "$STAMP"; then
  log "Kokkos $KOKKOS_TAG already installed — skipping"
  exit 0
fi

[[ -d "$KOKKOSSRC/.git" ]] || git clone https://github.com/kokkos/kokkos.git "$KOKKOSSRC"
git -C "$KOKKOSSRC" fetch --quiet origin || true
git -C "$KOKKOSSRC" checkout --quiet "$KOKKOS_TAG"

# macOS: a fresh build dir, or CMake would keep the header path cached for another SDK
if [[ "$(uname -s)" == Darwin ]]; then rm -rf "$KOKKOSSRC/build"; fi
mkdir -p "$KOKKOSSRC/build"
cmake -S "$KOKKOSSRC" -B "$KOKKOSSRC/build" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DCMAKE_CXX_COMPILER="$CHAIN_CXX" \
  -DCMAKE_CXX_STANDARD=17 \
  -DCMAKE_CXX_EXTENSIONS=Off \
  -DKokkos_ENABLE_COMPILER_WARNINGS=ON \
  -DKokkos_ENABLE_CUDA=Off \
  -DKokkos_ENABLE_CUDA_LAMBDA=Off \
  -DKokkos_ENABLE_OPENMP=On \
  -DKokkos_ENABLE_SERIAL=On \
  -DKokkos_ENABLE_TESTS=Off \
  -DKokkos_ARCH_AMPERE80=Off \
  ${EXTRA_ARGS[@]+"${EXTRA_ARGS[@]}"}
cmake --build "$KOKKOSSRC/build" -j "$JOBS" --target install

put_stamp "$STAMP"
log "Kokkos installed"
