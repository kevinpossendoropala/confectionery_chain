#!/usr/bin/env bash
# ICCING overlay (CMake).
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

src="$WORKDIR/models/ICCING"
[[ -d "$src" ]] || die "models/ICCING missing — run: git submodule update --init models/ICCING"
[[ -f "$src/CMakeLists.txt" ]] || die "models/ICCING has no CMakeLists.txt — the pinned ICCING commit predates the CMake build; run: git submodule update models/ICCING"

# Leftovers of the old in-source Makefile build (an unoptimised binary at the
# old path), so nothing can pick them up by mistake.
rm -f "$src"/*.o "$src/iccing"

# macOS only: apply setup/patches/iccing-*.patch (the same mechanism as ccake.sh). libc++
# lacks std::cyl_bessel_k, which ICCING needs; the patch takes Boost.Math's instead.
if [[ "$(uname -s)" == Darwin ]]; then
  for patch_file in "$WORKDIR"/setup/patches/iccing-*.patch; do
    [[ -e "$patch_file" ]] || continue
    pname="$(basename "$patch_file")"
    if patch -p1 -R --dry-run -f -d "$src" <"$patch_file" >/dev/null 2>&1; then
      log "ICCING patch already applied: $pname"
    elif patch -p1 --dry-run -f -d "$src" <"$patch_file" >/dev/null 2>&1; then
      patch -p1 -d "$src" <"$patch_file" >/dev/null
      log "applied ICCING patch: $pname"
    else
      warn "ICCING patch does not apply cleanly, skipping: $pname"
    fi
  done
fi

cmake_build "$src"
log "ICCING built: $src/build/iccing"
