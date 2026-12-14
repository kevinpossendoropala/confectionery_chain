#!/usr/bin/env bash
# ci/portability.sh [environment file]
#
# From a fresh checkout: make the conda env with micromamba, then ./chain install,
# ./chain doctor, the t0 tests and the t1 chains. The portability workflow runs it on
# each platform it tries (a runner, a Linux container, WSL). Nothing in it is specific
# to GitHub, so it also runs by hand on a new machine.
#
#   CHAIN_ENV_PREFIX   where the env goes          (default: ~/chain-env)
#   CHAIN_LOG_DIR      where the t1 logs go         (default: ~/chain-t1)
#   CHAIN_JOBS         parallel build jobs          (default: every core)
set -euo pipefail

envfile="${1:-environment.yaml}"
cd "$(dirname "$0")/.."
ENV_PREFIX="${CHAIN_ENV_PREFIX:-$HOME/chain-env}"
T1_DIR="${CHAIN_LOG_DIR:-$HOME/chain-t1}"
MICROMAMBA_VERSION=2.10.0-0

say() { printf '\n\033[1;34m== %s\033[0m\n' "$*"; }

say "machine"
uname -a
if [[ -r /etc/os-release ]]; then . /etc/os-release; echo "$PRETTY_NAME"; fi
command -v sw_vers >/dev/null 2>&1 && sw_vers
ldd --version 2>/dev/null | head -1 || true
echo "cores: $(nproc 2>/dev/null || sysctl -n hw.ncpu)"

# micromamba, a single binary, checked against its published SHA-256
case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)  plat=linux-64 ;;
  Linux-aarch64) plat=linux-aarch64 ;;
  Darwin-arm64)  plat=osx-arm64 ;;
  Darwin-x86_64) plat=osx-64 ;;
  *) echo "no micromamba build for $(uname -s)-$(uname -m)" >&2; exit 1 ;;
esac
export MAMBA_ROOT_PREFIX="${MAMBA_ROOT_PREFIX:-$HOME/micromamba}"
mm="$MAMBA_ROOT_PREFIX/bin/micromamba"
if [[ ! -x "$mm" ]]; then
  say "micromamba $MICROMAMBA_VERSION ($plat)"
  mkdir -p "$MAMBA_ROOT_PREFIX/bin"
  url="https://github.com/mamba-org/micromamba-releases/releases/download/$MICROMAMBA_VERSION/micromamba-$plat"
  curl -fsSL --retry 3 -o "$mm" "$url"
  want="$(curl -fsSL --retry 3 "$url.sha256" | cut -d' ' -f1)"
  have="$( (sha256sum "$mm" 2>/dev/null || shasum -a 256 "$mm") | cut -d' ' -f1)"
  [[ "$have" == "$want" ]] || { echo "micromamba checksum mismatch" >&2; exit 1; }
  chmod +x "$mm"
fi

say "conda env from $envfile"
set +u
eval "$("$mm" shell hook -s bash)"
[[ -d "$ENV_PREFIX/conda-meta" ]] || micromamba create -y -p "$ENV_PREFIX" -f "$envfile"
micromamba activate "$ENV_PREFIX"
set -u

# Each step runs even when an earlier one failed, so one run shows every problem.
rc=0
say "./chain install"
./chain install || rc=1

say "./chain doctor"
./chain doctor || rc=1

say "t0"
python -m pytest tests/t0 -q || rc=1

say "t1"
# TRENTo makes its cache folder without its parents (docs/KNOWN_ISSUES.md #6)
mkdir -p "${XDG_DATA_HOME:-$HOME/.local/share}"
python -m pytest tests/t1 -v -rs --basetemp="$T1_DIR" || rc=1

exit "$rc"
