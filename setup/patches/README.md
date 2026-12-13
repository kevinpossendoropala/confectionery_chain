# Local submodule patches

Source patches that the chain applies to its submodules **at build time**, so a
fix can ship (and reach fresh clones / container images) without committing it
inside the submodule's own repo.

- `ccake-*.patch` — applied to `models/CCAKE` by `setup/modules/ccake.sh` before
  the build. Applied with `patch` (not `git apply`) so it works where `.git` is
  absent (container builds); a reverse dry-run makes re-application a safe no-op.
- `bqssampler-*.patch` — applied to `models/BQSSampler` by
  `setup/modules/bqssampler.sh`, same mechanism.

## Current patches
None. Retired, because the modules have the changes themselves: the 4× neighbour grid
(`ccake-neighbour-grid-4x.patch`), the jet final state (parton PDG id, `jet_final.dat`)
and the BQSSampler config-spaces patch.

## Regenerating a patch
From a submodule with the change in its working tree:
```sh
git -C models/CCAKE diff -- src/system_state.cpp > setup/patches/ccake-<name>.patch
```

## Retiring a patch
Once the change is committed to the submodule's fork and its gitlink is bumped,
delete the patch file — `ccake.sh`'s reverse dry-run will already treat it as a
no-op in the meantime, so there's no rush.
