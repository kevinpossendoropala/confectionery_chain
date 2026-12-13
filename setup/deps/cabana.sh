#!/usr/bin/env bash
# Cabana (on top of Kokkos) into the conda prefix. Idempotent via stamp.
# The same Cabana as CCAKE's own CI (models/CCAKE/ci/install-deps.sh): release 0.8.0
# with CCAKE's neighbour-list patch (per-particle radii for the adaptive smoothing
# length, 64-bit offsets), checked by the checksum of the patched header.
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

CABANA_VERSION=0.8.0
CABANA_COMMIT=44c43577c905626d1d38c257f89c305dad6e7e37
CABANA_VERLETLIST_SHA256=d699acd074c3f27380eba20ecf3eb482133beda8be9764b61e5246b5c1c05301
PATCH="$WORKDIR/models/CCAKE/ci/cabana-0.8.0-verletlist.patch"
STAMP="cabana-$CABANA_VERSION-$CABANA_VERLETLIST_SHA256"

if has_stamp "$STAMP"; then
  log "Cabana $CABANA_VERSION (CCAKE patch) already installed — skipping"
  exit 0
fi
[[ -f "$PATCH" ]] || die "$PATCH missing — run: git submodule update --init models/CCAKE"

[[ -d "$CABANASRC/.git" ]] || git clone https://github.com/ECP-copa/Cabana.git "$CABANASRC"
git -C "$CABANASRC" fetch --quiet --tags origin || true
git -C "$CABANASRC" checkout --quiet --force "$CABANA_COMMIT"
VERLET="$CABANASRC/core/src/Cabana_VerletList.hpp"
if git -C "$CABANASRC" apply --check "$PATCH" 2>/dev/null; then
  git -C "$CABANASRC" apply "$PATCH"
fi
[[ "$(sha256sum "$VERLET" | cut -d' ' -f1)" == "$CABANA_VERLETLIST_SHA256" ]] \
  || die "Cabana_VerletList.hpp is not the expected file after the patch"

# Core only. MPI and HDF5 are switched off on purpose (the env has both): with MPI
# found every build of CCAKE would need MPI, and Cabana refuses HDF5 without MPI.
rm -rf "$CABANASRC/build"
cmake -S "$CABANASRC" -B "$CABANASRC/build" \
  -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_CXX_STANDARD=17 \
  -DCMAKE_PREFIX_PATH="$PREFIX" \
  -DCMAKE_INSTALL_PREFIX="$PREFIX" \
  -DCMAKE_CXX_COMPILER=g++ \
  -DCMAKE_DISABLE_FIND_PACKAGE_MPI=ON \
  -DCMAKE_DISABLE_FIND_PACKAGE_HDF5=ON \
  -DCabana_REQUIRE_CUDA=OFF \
  -DCabana_ENABLE_GRID=OFF \
  -DCabana_ENABLE_TESTING=OFF \
  -DCabana_ENABLE_EXAMPLES=OFF \
  -DCabana_ENABLE_PERFORMANCE_TESTING=OFF
cmake --build "$CABANASRC/build" -j "$JOBS" --target install

put_stamp "$STAMP"
log "Cabana installed"
