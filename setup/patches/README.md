# Local submodule patches

Source patches that the chain applies to its submodules **at build time**, so a
fix can ship (and reach fresh clones / container images) without committing it
inside the submodule's own repo.

- `ccake-*.patch` — applied to `models/CCAKE` by `setup/modules/ccake.sh` before
  the build. Applied with `patch` (not `git apply`) so it works where `.git` is
  absent (container builds); a reverse dry-run makes re-application a safe no-op.
- `bqssampler-*.patch` — applied to `models/BQSSampler` by
  `setup/modules/bqssampler.sh`, same mechanism.
- `iccing-*.patch` — applied to `models/ICCING` by `setup/modules/iccing.sh`, same
  mechanism, **on macOS only**.

## Current patches
- **`ccake-neighbour-grid-4x.patch`** — `src/system_state.cpp`: neighbour-grid
  extent `2×` → `4×` the initial domain, so the post-freeze-out remnant can expand
  without running off the grid.
- **`iccing-libcxx-cyl-bessel-k.patch`** (macOS only) — `src/correlation.cpp`: with
  libc++, which has no C++17 special math functions, take `cyl_bessel_k` from
  Boost.Math. Results differ from libstdc++'s in the last bits. Belongs upstream in ICCING.

The jet final-state patch (parton PDG id, `jet_final.dat`) and the BQSSampler
config-spaces patch were retired: both changes are in the modules' `main`.

## Regenerating a patch
From a submodule with the change in its working tree:
```sh
git -C models/CCAKE diff -- src/system_state.cpp > setup/patches/ccake-<name>.patch
```

## Retiring a patch
Once the change is committed to the submodule's fork and its gitlink is bumped,
delete the patch file — `ccake.sh`'s reverse dry-run will already treat it as a
no-op in the meantime, so there's no rush.
