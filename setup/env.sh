#!/usr/bin/env bash
# Persist chain environment variables into the active conda env so they are
# set automatically on every `conda activate`. Rerunnable.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
# WORKDIR and SMASH_DIR are not stored: setup/common.sh derives them from the
# checkout it lives in, so several checkouts can share one env. Older versions of
# this script stored them; they are removed from the env here.
require_conda

if ! command -v conda >/dev/null 2>&1; then
  warn "no 'conda' command (micromamba?): the variables are not stored in the env;" \
       "the chain's scripts set them themselves (setup/common.sh)"
  exit 0
fi

log "persisting environment variables into conda env at $PREFIX"
conda env config vars unset WORKDIR SMASH_DIR >/dev/null 2>&1 || true
conda env config vars set \
  PREFIX="$PREFIX" \
  CPATH="$PREFIX/include" \
  CABANASRC="$CABANASRC" \
  KOKKOSSRC="$KOKKOSSRC" \
  EIGEN3_ROOT="$EIGEN3_ROOT" \
  PYTHIA8DIR="$PYTHIA8DIR" \
  PYTHIA8_ROOT_DIR="$PYTHIA8_ROOT_DIR" \
  HEPMC_DIR="$HEPMC_DIR"

log "done — deactivate and reactivate the env for the variables to take effect"
