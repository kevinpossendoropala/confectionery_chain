#!/usr/bin/env bash
# Persist chain environment variables into the active conda env so they are
# set automatically on every `conda activate`. Rerunnable.
source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
# Persist THIS repo's location (where env.sh lives), overriding any stale WORKDIR
# still exported from a previous location. So after MOVING the repo, just re-run
# `bash setup/env.sh` here and reactivate — WORKDIR/SMASH_DIR get redefined to the
# new path even if the old one is still active in the shell.
export WORKDIR="$CHAIN_ROOT"
require_conda

log "persisting environment variables into conda env at $PREFIX (WORKDIR=$WORKDIR)"
conda env config vars set \
  PREFIX="$PREFIX" \
  WORKDIR="$WORKDIR" \
  CPATH="$PREFIX/include" \
  CABANASRC="$CABANASRC" \
  KOKKOSSRC="$KOKKOSSRC" \
  EIGEN3_ROOT="$EIGEN3_ROOT" \
  PYTHIA8DIR="$PYTHIA8DIR" \
  PYTHIA8_ROOT_DIR="$PYTHIA8_ROOT_DIR" \
  HEPMC_DIR="$HEPMC_DIR" \
  SMASH_DIR="$SMASH_DIR"

log "done — deactivate and reactivate the env for the variables to take effect"
