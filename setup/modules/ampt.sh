#!/usr/bin/env bash
# AMPT (Fortran). Built in-tree with gfortran via its own Makefile.
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

src="$WORKDIR/models/AMPT"
[[ -f "$src/Makefile" ]] || die "models/AMPT missing — run: git submodule update --init models/AMPT"

if [[ "${CLEAN:-0}" == "1" ]]; then
  make -C "$src" clean || true
fi
if [[ "$(uname -s)" == Darwin ]]; then
  # macOS only: conda-forge's gfortran adds -rpath $PREFIX/lib several times, and dyld
  # refuses to start a program linked against a recent SDK that has the same LC_RPATH
  # twice. -nodefaultrpaths leaves the one rpath the env's libgfortran needs. An ampt
  # linked before this has the duplicates: remove it so that make links it again.
  if [[ -f "$src/ampt" ]] && [[ -n "$(otool -l "$src/ampt" | awk '/ path /{print $2}' | sort | uniq -d)" ]]; then
    rm -f "$src/ampt"
  fi
  make -C "$src" -j"$JOBS" FC=gfortran F77="gfortran -nodefaultrpaths"
else
  make -C "$src" -j"$JOBS" FC=gfortran
fi
log "AMPT built: $src/ampt"
