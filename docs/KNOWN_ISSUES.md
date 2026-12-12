# Known issues

Open, understood-but-not-yet-fixed problems in the chain. Each entry: what
breaks, the impact, the current workaround, and what a real fix needs. Keep
new findings here rather than scattering them across commit messages.

---

## 0. CCAKE segfaults on grid overflow (size the grid generously)

**Status:** open, mitigated by config. **Severity:** hard crash (SIGSEGV) mid-run.

CCAKE SIGSEGVs when radial/longitudinal outflow reaches the edge of the SPH
grid — it does not gracefully delete particles that leave the domain. Observed
as a late-time crash (~t=14 fm/c) after an otherwise healthy evolution: a
±10 fm transverse grid overflows for both central Au+Au (19.6 GeV) and Pb+Pb
(5.02 TeV). `buffer_particles` (which would pad the edge) is **non-functional
in the current CCAKE build**, so it cannot rescue this.

**Root cause + fix applied:** CCAKE's auxiliary *neighbour* grid
(`src/system_state.cpp`, `reset_neighbour_list`) was hardcoded to **2×** the
initial domain; the post-freeze-out remnant expands past it and the Cabana
neighbour lookup goes out of bounds → SIGSEGV (exit 139/148). Freeze-out is
already complete when this happens (the surface is written; it prints "0
freeze-out particles"), so nothing physical is lost — CCAKE is just grinding
on a dead remnant. **Changed the factor to 4×** (a ±14 config domain → ±56
neighbour grid), which lets the remnant evolve to `max_tau` without overflow.
This is a local modification to the CCAKE submodule — push it upstream.

**Alternative workarounds (no code change):** cap `max_tau` (~15 for central
Pb+Pb — freeze-out is done by then; the pbpb example uses this), or use a large
config grid. `buffer_particles` would also help but is non-functional in the
current CCAKE build.

---

## 1. AMPT per-event RNG bias — FIXED upstream (AMPT f5d8123)

**Status:** resolved. **Severity:** was a physics bias for symmetric systems.

Running AMPT one event per process (`NEVNT=1`) used to inject a spurious
forward (+η) bias — **~+3 charged particles/event at midrapidity (~15σ at
100k events)** in symmetric O+O (true value 0). Cause: AMPT seeded its
generators once per process before the event loop; several restarted from
fixed/default seeds (PYTHIA `RLU`, ZPC `ran1`) and the HIJING LCG had a
correlated head, so one-event-per-process correlated every event the same way.

**Fixed in AMPT commit `f5d8123`** (now the pinned submodule tip): all
generators are reseeded from `NSEED` at event start — HIJING/ART `RANART`
switched to splitmix64 (`SEEDART`), and PYTHIA `RLU` / ZPC `iseedp` reseeded
via `IHASH(NSEED, salt)` (`main.f`, `amptsub.f`). One-event-per-process
(`NEVNT=1`, the mode the wrapper uses) is now properly decorrelated.

Notes for the wrapper (`ampt_initial_condition.py`): input.ampt format is
unchanged, so no wrapper change is needed. With `ihjsed=0` (the default),
`NSEED` = the wrapper's `hijing_seed`, which now drives *all* generators —
so a run is fully reproducible from that one seed. The wrapper's separate
`parton_cascade_seed` is now overridden by `IHASH(NSEED)` (harmless, just
redundant). Original analysis:
`~/git_repos/test/test2/AMPT/AMPT_per_event_RNG_bias_findings.md`.

---

## 2. Free-streaming (FS) → CCAKE handoff — FIXED

**Status:** resolved in the wrapper; the original "dropped cells" symptom was
not reproduced. **Severity:** was a wrong IC handed to hydro when FS is on.

The FS stage (`wrapper/specializations/freestreaming_preequilibrium.py`) wrote
the wrong components into `fs.dat`: π^ττ as π^xx, π^τx as π^xy, and its own
π^xx (our y) as π^yy. It also swapped u^x and u^y relative to the positions,
stretched the grid by n/(n−1), set π^ηη = 0 (it is −e/(3τ²)), and on top of
that CCAKE zeroed the shear unless `input_initial_shear` was set. Now:

- The columns are in TRENTo's frame (see #4). `tests/t0/test_freestream.py`
  checks them against a direct evaluation of the free-streaming integral.
- The grid is TRENTo's real one (`nsteps·step/2`, even when `step_x` does not
  divide `2·x_max`), and only `event_0` of `ic.hdf` is used.
- With FS, the CCAKE wrapper forces `input_as_entropy: false` and
  `input_initial_shear: true`, and rejects `input_initial_diffusion: true`
  (fs.dat has no diffusion columns) and `bulk_from_trace: true` (fs.dat carries
  Π itself, not a trace).

**Energy budget** (T1 event `tests/t1/configs/trento_fs_tiny.yml`, b = 7 fm):
fs.dat reproduces TRENTo's dE/dη to 1e-6, no cell fails Landau matching, and
the 0.15 GeV/fm³ energy cutoff drops 0.12% of the energy. CCAKE's t0 state
carries fs.dat's u^μ and π^μν to 1e-6 (`check_freestream_handoff` in
`tests/t1/test_smoke.py`). If a cell-dropping symptom is seen again, start from
that check.

---

## 3. `critical_scaling_bulk` vs `critical_scaling_enabled` key mismatch — FIXED

**Status:** fixed in the chain (v2). **Severity:** was cosmetic (silently ignored).

CCAKE's `input.cpp` reads the bulk critical-scaling flag as
`hydro.viscous_parameters.bulk.critical_scaling_enabled`; the chain's schema
offered `critical_scaling_bulk`, and the wrapper wrote `critical_scaling_enabled`
from that key only, so setting the key CCAKE reads had no effect. The schema now
has `critical_scaling_enabled` (with `critical_scaling_local_xi0` and
`critical_scaling_max`), the wrapper writes it from that key (the old name is still
read when the new one is absent), and `critical_scaling_bulk` is no longer written.
Test: `tests/t0/test_ccake_wrapper.py::test_critical_scaling_enabled_reaches_ccake`.

---

## 4. TRENTo output read with x and y swapped — FIXED

**Status:** resolved (wrapper + ICCING reader). **Severity:** was a 90° mirror
(x ↔ y) of every TRENTo-based medium.

TRENTo stores its grid as `TR_[iy][ix]` (`event.cxx`): a row is one y, a column
one x, and the impact parameter lies along x. Its sparse writer walks that grid
row by row and writes `<row coord> <column coord> value`, i.e. **y first**, even
though it names the first one `xcoor`. Both coordinates sit at the cell's lower
corner. Every reader took the first sparse column, or the dense row index, as x,
so the medium reached CCAKE mirrored across the diagonal. Event-plane and
cumulant vₙ are unaffected. But anything placed in TRENTo's physical frame was
not: the binary-collision list `ncoll_list0.dat`, and with it TRENTo-sourced
dijet vertices, sat on the mirror image of the medium. Now the readers follow
what TRENTo writes:

- `convert_to_ccake` (sparse and dense) and `read/save_sparse_trento_file` in
  `wrapper/specializations/trento_initial_condition.py`. Positions are also cell
  centres now, and `#` header lines no longer shift the dense grid.
- `freestream_to_ccake`: FreeStreamer's native layout is TRENTo's.
- ICCING's `ReadSparseGrid` and its full-grid ic/TA/TB readers (`models/ICCING/io.cpp`).
  This is a local change to the ICCING submodule: push it upstream.

`tests/t1/test_trento_frame.py` runs TRENTo at b = 10 fm with `ncoll = true` and
checks each reader's medium against the collision points. The medium must be
narrow along x, and denser on the points than on their x ↔ y mirror.

**Still open:**

- ICCING writes `densities0.dat` at cell *corners* (`-grid_max + i*step`), so the
  ICCING → CCAKE path still sits half a cell (−step/2 in x and y) off TRENTo's
  cell centres.
- With HDF5 output (the freestreaming path) TRENTo silently writes no
  `ncoll_list0.dat`: it tries to put it inside `ic.hdf/`. So
  `jets_sampling.vertex_source: trento` cannot be combined with freestreaming yet.

---

## 5. CCAKE stops on some ICCING charge realizations ("Negative entropy density")

**Status:** open. **Severity:** an event aborts at the first steps of hydro.

ICCING's charge sampling sometimes leaves a dilute edge cell (e ≲ 1 GeV/fm³)
with |ρ_B,S,Q|/e of order 1–10. CCAKE's EoS inversion then fails within a
step or two and the run aborts with `Negative entropy density`. On the
`pbpb_tiny` TRENTo event this happened for about 1 ICCING seed in 7, with both
the old and the fixed TRENTo reader (#4): seeds 1–6 and 8, CCAKE run to
τ = 0.8 fm. Which seeds fail moves with the reader, because the draws land on
different cells. This is why `pbpb_tiny.yml` moved from seed 8 to seed 1.

**Workaround:** rerun the event with another ICCING seed.

**Real fix:** limit |ρ|/e where ICCING deposits charge into dilute cells, or
make CCAKE's inverter drop or clip such particles instead of aborting.

**Since v2:** ICCING main has `max_charge_to_energy`, the largest |ρ|/e (1/GeV) a
quark pair may leave in a cell, and the chain passes it on when it is set
(`input.overlay.parameters.max_charge_to_energy`). Its default, 0, means no limit,
so nothing changes unless it is set. Whether it removes these aborts, and what it
does to the charge fluctuations, has not been measured.

---

## 6. TRENTo stops when `~/.local/share` does not exist

**Status:** open. **Severity:** TRENTo exits 1 before the first event.

TRENTo caches its cross-section parameter in `$XDG_DATA_HOME/trento` (default
`~/.local/share/trento`) and makes that folder with `fs::create_directory`
(`src/nucleon.cxx`), which does not make missing parents. On a machine where
`~/.local/share` does not exist (a fresh CI runner, a new account) it stops with
`boost::filesystem::create_directory: No such file or directory`.

**Workaround:** `mkdir -p ~/.local/share` (or set `XDG_DATA_HOME` to a folder that
exists). The chain's CI does this before the T1 chains.

**Real fix:** `fs::create_directories` in TRENTo.


---

## 7. TRENTo + ICCING Pb+Pb: CCAKE aborts at τ ≈ 12.8 fm/c with λ_ΠΠ on

**Status:** open, yours to decide. **Severity:** the event aborts while the last fluid
freezes out; `freeze_out.dat` is left empty. `pbpb_tiny` and the
`pbpb_5p02_trento_iccing` example fail this way.

On the `pbpb_tiny` event (2D, 0-5% Pb+Pb, bulk `cs2_dependent`), CCAKE runs normally
until τ ≈ 12.7-13.2 fm/c, then one particle's entropy runs away, the EoS inversion
finds no solution and CCAKE exits 148. With 40 ICCING seeds: 32 (ICCING 9234190) and
31 (ICCING 5cfbb10) such aborts; ICCING is not involved.

- CCAKE 0024421f (July, the chain's pin before v2) finishes these events; every CCAKE
  from 3615e30f ("EoM fixes and closed-form BDNR causality check", 2026-10-20) on
  aborts. Bisected with CCAKE built against both Cabana installs, so the build is not
  the cause.
- 3615e30f with the `src/eom_default.cpp` of its parent finishes them. That file's
  change flips the sign of the λ_ΠΠ (shear → bulk) terms of the bulk equation and lets
  M_bulk enter M_u.
- The current CCAKE finishes them with `bulk.lambda_Pipi_mode: disabled`, and aborts
  with the chain's default `default` (λ_ΠΠ = (8/5)(1/3 − c_s²) τ_Π on). Leaving the key
  out of a bare CCAKE config also turns λ_ΠΠ on (`include/defaults.h` declares the
  bulk mode defaults as `bool`).

**Options:** find what makes the late evolution unstable with λ_ΠΠ on; turn λ_ΠΠ off
by default in the chain (CCAKE's documented default); or cap `max_tau` (the aborts
start at τ ≈ 11 fm/c here).
