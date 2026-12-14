#!/usr/bin/env bash
# Analytical Cooper-Frye particlization (in-tree make).
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

src="$WORKDIR/models/analytical_cooperfrye"
if [[ "${CLEAN:-0}" == "1" ]]; then
  make -C "$src" clean || true
fi
if [[ "$(uname -s)" == Darwin ]]; then
  # The Makefile's CC = c++ is Apple's clang, which cannot link with the env's ld64
  # against the newer SDKs: use the env's compiler instead.
  make -C "$src" -j"$JOBS" CC="$CHAIN_CXX"
else
  make -C "$src" -j"$JOBS"
fi
log "analytical_cooperfrye built: $src/fo"
