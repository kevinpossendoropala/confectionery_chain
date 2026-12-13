#!/usr/bin/env bash
# BQSSampler particlization. Reassembles the split grad_coeffs table first.
source "$(dirname "${BASH_SOURCE[0]}")/../common.sh"
require_conda

src="$WORKDIR/models/BQSSampler"
[[ -d "$src" ]] || die "models/BQSSampler missing — run: git submodule update --init models/BQSSampler"

# Apply local BQSSampler source patches kept in setup/patches/ (ship fixes
# without committing the submodule). git-independent + idempotent (see ccake.sh).
for patch_file in "$WORKDIR"/setup/patches/bqssampler-*.patch; do
  [[ -e "$patch_file" ]] || continue
  pname="$(basename "$patch_file")"
  if patch -p1 -R --dry-run -f -d "$src" <"$patch_file" >/dev/null 2>&1; then
    log "BQSSampler patch already applied: $pname"
  elif patch -p1 --dry-run -f -d "$src" <"$patch_file" >/dev/null 2>&1; then
    patch -p1 -d "$src" <"$patch_file" >/dev/null
    log "applied BQSSampler patch: $pname"
  else
    warn "BQSSampler patch does not apply cleanly, skipping: $pname"
  fi
done

# Reassemble the table when it is missing or a part is newer (a submodule update
# brings new parts; a stale assembled table would otherwise be kept and copied on).
grad="$src/tables/grad_coeffs.dat"
if [[ ! -s "$grad" || -n "$(find "$src/tables" -maxdepth 1 -name 'grad_coeffs.dat.part_*' -newer "$grad")" ]]; then
  log "assembling $grad"
  cat "$src"/tables/grad_coeffs.dat.part_* > "$grad"
fi

cmake_build "$src"
log "BQSSampler built: $src/build/particlizer"
