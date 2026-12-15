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
export JOBS="${CHAIN_JOBS:-$(nproc 2>/dev/null || sysctl -n hw.ncpu 2>/dev/null || echo 8)}"

# The C++ compiler given to the libraries built here (Kokkos, Cabana): the env's g++ on
# Linux; on macOS the env's clang++ (environment-macos.yaml), which $CXX names.
if [[ -z "${CHAIN_CXX:-}" ]]; then
  if [[ "$(uname -s)" == Darwin ]]; then CHAIN_CXX="${CXX:-clang++}"; else CHAIN_CXX=g++; fi
fi
export CHAIN_CXX

log()  { printf '\033[1;34m[chain]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[chain] WARNING:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[chain] ERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# fetch <url> <file>: download with wget, or with curl where there is no wget (macOS).
fetch() {
  if command -v wget >/dev/null 2>&1; then
    wget -O "$2" "$1"
  else
    curl -fL --retry 3 -o "$2" "$1"
  fi
}

# sha256_of <file>: the SHA-256 of a file (sha256sum on Linux, shasum on macOS).
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | cut -d' ' -f1
  else
    shasum -a 256 "$1" | cut -d' ' -f1
  fi
}

# require_tools: the system tools the install and the runs use that the conda env does
# not provide. Without patch, the CCAKE patch would be skipped with only a warning;
# without rsync, every event fails (the wrapper copies the tables with it).
require_tools() {
  local t missing=()
  for t in git make patch rsync; do
    command -v "$t" >/dev/null 2>&1 || missing+=("$t")
  done
  command -v curl >/dev/null 2>&1 || command -v wget >/dev/null 2>&1 || missing+=(curl)
  (( ${#missing[@]} == 0 )) && return 0
  die "missing system tools: ${missing[*]}. Install them, then run ./chain again:
      Ubuntu, Debian or WSL:  sudo apt install ${missing[*]}
      Rocky, Fedora or RHEL:  sudo dnf install ${missing[*]}"
}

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
  _gxx="$(command -v "$CHAIN_CXX" || true)"
  [[ "$_gxx" == "$CONDA_PREFIX"/* ]] || warn "$CHAIN_CXX resolves to ${_gxx:-<none>} (outside the env); builds may use a system compiler. Prefer the env's compiler (module purge; reactivate)."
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
  if [[ "$(uname -s)" == Darwin ]]; then macos_pick_sdk; fi
}

# macOS only: choose the SDK the builds use, once per ./chain run (the choice is exported
# in CHAIN_MACOS_SDK, so module scripts reuse it). The env's clang 16 cannot compile
# <complex> in C++20 against the newest SDKs (their math.h needs a newer compiler), so try
# xcrun's SDK first, then every other installed SDK, newest first, and take the first one
# with which a small C++20 program (<complex>, std::to_chars of a double) compiles and
# links with the flags the builds use.
macos_pick_sdk() {
  if [[ -n "${CHAIN_MACOS_SDK:-}" ]]; then
    export SDKROOT="$CHAIN_MACOS_SDK"
    return 0
  fi
  local tmp sdk real ver ok="" tried=" " candidates=()
  tmp="$(mktemp -d)"
  cat >"$tmp/probe.cpp" <<'EOF'
#include <charconv>
#include <complex>
int main() {
  char buf[64];
  const std::complex<double> z(3.0, 4.0);
  return std::to_chars(buf, buf + sizeof(buf), std::abs(z)).ec == std::errc() ? 0 : 1;
}
EOF
  sdk="$(xcrun --show-sdk-path 2>/dev/null || true)"
  [[ -n "$sdk" ]] && candidates+=("$sdk")
  while IFS= read -r sdk; do candidates+=("$sdk"); done < <(
    for sdk in /Library/Developer/CommandLineTools/SDKs/MacOSX*.sdk \
               "$(xcode-select -p 2>/dev/null)"/Platforms/MacOSX.platform/Developer/SDKs/MacOSX*.sdk \
               /Applications/Xcode*.app/Contents/Developer/Platforms/MacOSX.platform/Developer/SDKs/MacOSX*.sdk; do
      [[ -d "$sdk" ]] || continue
      # The version is in the name of the link (MacOSX15.sdk) or of its target
      ver="$(basename "$sdk" .sdk | sed 's/^MacOSX//')"
      real="$(cd -P "$sdk" && pwd)"
      [[ -n "$ver" ]] || ver="$(basename "$real" .sdk | sed 's/^MacOSX//')"
      printf '%s\t%s\n' "$ver" "$real"
    done | sort -t$'\t' -k1,1Vr | cut -f2)
  for sdk in "${candidates[@]}"; do
    real="$(cd -P "$sdk" 2>/dev/null && pwd)" || continue
    [[ "$tried" == *" $real "* ]] && continue
    tried+="$real "
    # shellcheck disable=SC2086  # the env's flag variables are lists of words
    if "$CHAIN_CXX" -std=c++20 -D_LIBCPP_DISABLE_AVAILABILITY -isysroot "$real" \
         ${CPPFLAGS:-} ${CXXFLAGS:-} ${LDFLAGS:-} "$tmp/probe.cpp" -o "$tmp/probe" >/dev/null 2>&1; then
      ok="$real"
      break
    fi
  done
  rm -rf "$tmp"
  if [[ -n "$ok" ]]; then
    log "macOS SDK: $ok"
    export SDKROOT="$ok"
  else
    warn "no installed macOS SDK compiles C++20 <complex> with $CHAIN_CXX; keeping SDKROOT=${SDKROOT:-<unset>} (C++20 modules such as qvector_writter will likely fail)"
  fi
  export CHAIN_MACOS_SDK="${SDKROOT:-}"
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
  if [[ "$(uname -s)" == Darwin ]]; then
    # macOS only: libc++ settings (setup/macos.cmake) and the SDK macos_pick_sdk chose
    cmake -S "$src" -B "$src/build" \
      -DCMAKE_PROJECT_INCLUDE="$WORKDIR/setup/macos.cmake" \
      ${SDKROOT:+-DCMAKE_OSX_SYSROOT="$SDKROOT"} "$@"
  else
    cmake -S "$src" -B "$src/build" "$@"
  fi
  cmake --build "$src/build" -j "$JOBS"
}
