# Shared helpers for chain setup scripts. Source this; do not execute.
# shellcheck shell=bash
set -euo pipefail

# Repo root = parent of the setup/ directory this file lives in
CHAIN_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# WORKDIR is always the checkout this file belongs to. A WORKDIR exported by the shell or
# stored in a conda env (older setup/env.sh did that) would make these scripts act on
# another checkout, so it is ignored.
if [[ -n "${WORKDIR:-}" && "$WORKDIR" != "$CHAIN_ROOT" ]]; then
  printf '\033[1;33m[chain] WARNING:\033[0m ignoring WORKDIR=%s from the environment; using %s\n' \
    "$WORKDIR" "$CHAIN_ROOT" >&2
fi
export WORKDIR="$CHAIN_ROOT"
export JOBS="${CHAIN_JOBS:-$(nproc 2>/dev/null || echo 8)}"

log()  { printf '\033[1;34m[chain]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[chain] WARNING:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[chain] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

require_conda() {
  [[ -n "${CONDA_PREFIX:-}" ]] || die "no active conda environment — create and activate the chain env first:
      conda env create -f environment.yaml && conda activate ctop"
  if [[ "${CONDA_DEFAULT_ENV:-}" == "base" ]]; then
    die "the 'base' conda env is active (CONDA_PREFIX=$CONDA_PREFIX).
      The chain must build into its OWN env, not base — otherwise it uses base's python/compilers.
      Run:  conda env create -f environment.yaml && conda activate ctop   (then re-run)"
  fi
  # Env can be "active" (CONDA_PREFIX set) yet PATH still resolve python/gcc to a
  # system location — e.g. an Lmod 'module load' or a PATH entry sourced after
  # conda init. Catch that here so the build doesn't silently use the wrong tools.
  local _py _gxx
  _py="$(command -v python || true)"
  if [[ "$_py" != "$CONDA_PREFIX"/* ]]; then
    die "conda env '${CONDA_DEFAULT_ENV:-?}' is active but 'python' resolves to:
        ${_py:-<none>}
      which is OUTSIDE \$CONDA_PREFIX ($CONDA_PREFIX). Your PATH is shadowing the env
      (often a 'module load' ahead of conda, or conda init not sourced last).
      Fix so 'which python' is \$CONDA_PREFIX/bin/python — e.g.:  module purge; conda activate ${CONDA_DEFAULT_ENV:-ctop}"
  fi
  _gxx="$(command -v g++ || true)"
  [[ "$_gxx" == "$CONDA_PREFIX"/* ]] || warn "g++ resolves to ${_gxx:-<none>} (outside the env); builds may use a system compiler. Prefer the env's compiler (module purge; reactivate)."
  export PREFIX="$CONDA_PREFIX"
  # Build-time locations expected by the modules (same values `setup/env.sh`
  # persists into the conda env itself).
  export CPATH="${PREFIX}/include"
  export CABANASRC="${PREFIX}/cabana"
  export KOKKOSSRC="${PREFIX}/kokkos"
  export EIGEN3_ROOT="${PREFIX}/eigen3"
  export PYTHIA8DIR="${PREFIX}/pythia8316"
  export PYTHIA8_ROOT_DIR="${PREFIX}/pythia8316"
  export HEPMC_DIR="${PREFIX}"
  export SMASH_DIR="${WORKDIR}/models/smash"
}

# Stamps mark completed external-dependency installs inside the conda prefix,
# so reruns of `chain install` skip them.
stamp_dir() { echo "$PREFIX/.chain_stamps"; }
has_stamp() { [[ -f "$(stamp_dir)/$1" ]]; }
put_stamp() { mkdir -p "$(stamp_dir)"; touch "$(stamp_dir)/$1"; }

# cmake_build <src_dir> [extra cmake args...]
# Configure+build in <src_dir>/build; wipes the build dir first when CLEAN=1.
cmake_build() {
  local src="$1"; shift
  [[ -d "$src" ]] || die "source dir not found: $src (run 'git submodule update --init' first?)"
  if [[ "${CLEAN:-0}" == "1" ]]; then
    log "removing $src/build"
    rm -rf "$src/build"
  fi
  mkdir -p "$src/build"
  cmake -S "$src" -B "$src/build" "$@"
  cmake --build "$src/build" -j "$JOBS"
}
