# Local submodule patches

Source patches that test_chain applies to its submodules **at build time**, so a
fix can ship (and reach fresh clones / container images) without committing it
inside the submodule's own repo.

- `ccake-*.patch` — applied to `models/CCAKE` by `setup/modules/ccake.sh` before
  the build. Applied with `patch` (not `git apply`) so it works where `.git` is
  absent (container builds); a reverse dry-run makes re-application a safe no-op.
- `bqssampler-*.patch` — applied to `models/BQSSampler` by
  `setup/modules/bqssampler.sh`, same mechanism.

## Current patches
- **`ccake-neighbour-grid-4x.patch`** — `src/system_state.cpp`: neighbour-grid
  extent `2×` → `4×` the initial domain, so the post-freeze-out remnant can expand
  without running off the grid.
- **`ccake-jet-final-state.patch`** — `include/jets.h`, `include/output.h`,
  `include/settings.h`, `src/output.cpp`, `src/BSQHydro.cpp`: BBMG jets carry the
  parton PDG id (optional 7th column of the jets file), record when each parton
  stops, and write `jet_final.dat` at the end of every jet run. Required by
  `utils/fragment_jets` (`jets_sampling.fragment`).
- **`bqssampler-config-spaces.patch`** — `src/settings.cpp`: read the rest of the
  line as each config value (instead of one whitespace-delimited token), so paths
  containing spaces (e.g. a `.../Área de trabalho/...` output dir) are not
  truncated. Without it the particlizer aborts with "Could not open surface file."

## Regenerating a patch
From a submodule with the change in its working tree:
```sh
git -C models/CCAKE diff -- src/system_state.cpp > setup/patches/ccake-<name>.patch
```

## Retiring a patch
Once the change is committed to the submodule's fork and its gitlink is bumped,
delete the patch file — `ccake.sh`'s reverse dry-run will already treat it as a
no-op in the meantime, so there's no rush.
