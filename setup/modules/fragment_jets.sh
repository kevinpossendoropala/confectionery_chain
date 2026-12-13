#!/usr/bin/env bash
# fragment_jets: PYTHIA8 hadronization of the BBMG-quenched jet partons (needs PYTHIA8).
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

src="$WORKDIR/utils/fragment_jets"
[[ -f "$src/fragment_jets.cpp" ]] || die "utils/fragment_jets sources missing"
[[ -x "$PYTHIA8DIR/bin/pythia8-config" ]] || die "PYTHIA8 not found at $PYTHIA8DIR — run ./chain install first"

if [[ "${CLEAN:-0}" == "1" ]]; then
  make -C "$src" clean || true
fi
make -C "$src" PYTHIA8="$PYTHIA8DIR"
log "fragment_jets built: $src/fragment_jets"
