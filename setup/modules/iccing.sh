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

cmake_build "$src"
log "ICCING built: $src/build/iccing"
