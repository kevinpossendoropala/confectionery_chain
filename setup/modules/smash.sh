#!/usr/bin/env bash
# SMASH afterburner (installed into the conda prefix; wrapper invokes `smash`).
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

if [[ "$(uname -s)" == Darwin ]]; then
  # macOS only: ROOT's link flags (root-config --libs) and the env's LDFLAGS both carry
  # -Wl,-rpath,$PREFIX/lib, and dyld refuses to load a program or library linked against
  # a recent SDK that has the same LC_RPATH twice (smash, libsmash.dylib, which
  # qvector_writter loads). Link with the env's LDFLAGS minus that rpath when ROOT
  # provides it.
  rpath_flag="-Wl,-rpath,$PREFIX/lib"
  link_ldflags="${LDFLAGS:-}"
  if [[ " $(root-config --libs) " == *" $rpath_flag "* ]]; then
    link_ldflags=" $link_ldflags "
    link_ldflags="${link_ldflags// $rpath_flag / }"
    link_ldflags="$(echo $link_ldflags)"
  fi
  cmake_build "$WORKDIR/models/smash" \
    -DPythia_CONFIG_EXECUTABLE="$PREFIX/pythia8316/bin/pythia8-config" \
    -DCMAKE_INSTALL_PREFIX="$PREFIX" \
    -DCMAKE_EXE_LINKER_FLAGS="$link_ldflags" \
    -DCMAKE_SHARED_LINKER_FLAGS="$link_ldflags" \
    -DCMAKE_MODULE_LINKER_FLAGS="$link_ldflags"
  cmake --build "$WORKDIR/models/smash/build" --target install
  "$PREFIX/bin/smash" --version >/dev/null || die "the installed smash does not start"
else
  cmake_build "$WORKDIR/models/smash" \
    -DPythia_CONFIG_EXECUTABLE="$PREFIX/pythia8316/bin/pythia8-config" \
    -DCMAKE_INSTALL_PREFIX="$PREFIX"
  cmake --build "$WORKDIR/models/smash/build" --target install
fi
log "SMASH installed: $PREFIX/bin/smash"
