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
This is a patch the chain applies to CCAKE when it builds it
(`setup/patches/ccake-neighbour-grid-4x.patch`), until CCAKE's `main` has the change
(CCAKE pull request #36).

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
quark pair may leave in a cell; the chain passes it on when it is set
(`input.overlay.parameters.max_charge_to_energy`). Its default, 0, means no limit.
`pbpb_tiny` and the `pbpb_5p02_trento_iccing` example set it to 1. Measured on the
`pbpb_tiny` event (40 ICCING seeds) and on 16 separate 0-5% events at 0.06 fm:

- aborts below τ = 3 fm/c: 8 of 40 without the limit, 0 of 40 with it; 4 of 16 and 1 of
  16. The one left (event 12, τ = 1.65 fm/c) aborts with and without the limit, so it is
  not a charge problem;
- the energy density is identical and the net B, S, Q stay zero. The summed |ρ_B| and
  |ρ_Q| change by at most 1.5%, |ρ_S| drops by 3-4% (2σ). The charge eccentricities agree
  within their errors, except that ε₃ of B and Q is 6-10% lower on the `pbpb_tiny` event
  (2-3σ); the 16 separate events, with errors of 9-11%, do not show it.

So set it for ICCING runs unless the dilute edge itself is being studied.

---

## 6. TRENTo stops when `~/.local/share` does not exist

**Status:** worked around in the chain. **Severity:** TRENTo exits 1 before the first event.

TRENTo caches its cross-section parameter in `$XDG_DATA_HOME/trento` (default
`~/.local/share/trento`) and makes that folder with `fs::create_directory`
(`src/nucleon.cxx`), which does not make missing parents. On a machine where
`~/.local/share` does not exist (a fresh CI runner, a new account) it stops with
`boost::filesystem::create_directory: No such file or directory`.

**Workaround:** the chain's TRENTo stage makes the folder before it runs TRENTo
(`ensure_trento_data_home` in `wrapper/specializations/trento_initial_condition.py`).
Running TRENTo by hand on such a machine still needs `mkdir -p ~/.local/share` (or an
`XDG_DATA_HOME` that exists).

**Real fix:** `fs::create_directories` in TRENTo.


---

## 7. TRENTo + ICCING Pb+Pb: late CCAKE aborts with the default bulk relaxation time

**Status:** avoided in the configs; CCAKE's default is unchanged. **Severity:** the event
aborts while the last fluid freezes out, and `freeze_out.dat` is left empty.

On the `pbpb_tiny` event (2D, 0-5% Pb+Pb, bulk `cs2_dependent`), CCAKE ran normally until
τ ≈ 11-13 fm/c, then one particle's entropy ran away and the EoS inversion failed (exit
148, sometimes 255 from a matrix inverse).

**Cause:** the bulk relaxation time. CCAKE's `cs2_dependent` τ_Π is
`bulk_tau_pi_coeff`·A/T, and the coefficient is 5.0 unless it is set, i.e. τ_Π ≈ 5-11
fm/c, as long as the evolution. The BES tune uses 0.25. Runs to the end out of 40
ICCING seeds, with CCAKE 8cdc5ade:

| `bulk_tau_pi_coeff` | λ_ΠΠ | finish | abort below 3 fm/c (#5) | abort later |
|---|---|---|---|---|
| 5.0 (CCAKE's default) | on | 1 | 8 | 31 |
| 5.0 | off | 33 | 7 | 0 |
| 5.0, half the time step | on | 6 | 8 | 26 |
| 0.25 | on | 31 | 8 | 1 |
| 0.25 | off | 32 | 8 | 0 |
| 0.25, A = 2.6 | off | 31 | 8 | 1 |
| 0.25, A = 2.6, `max_charge_to_energy: 1` | off | **40** | 0 | 0 |

The shear → bulk coupling λ_ΠΠ is what drives Π when τ_Π is long, which is why switching
it off also helps. Its sign in CCAKE is right: in a uniform Bjorken expansion the bulk
equation gives 0.99 times the λ_ΠΠ of Denicol, Jeon and Gale (arXiv:1403.0962, Eq. 1).
CCAKE 0024421f (July, the pin before v2) had this term with the opposite sign and
finished most of these events.

**In the configs:** `pbpb_tiny` and the `pbpb_5p02_trento_iccing` example set the bulk
setup of the BES tune (`cs2_dependent_zeta_A: 2.6`, `bulk_tau_pi_coeff: 0.25`,
`lambda_Pipi_mode: disabled`). The example then finishes 15 of 16 separate 0-5% events;
the last one (event 12 of #5) finishes with `h_T: 0.5`, as do the other 15.
On CCAKE `main` 8e9fac1c, the chain's pin, the same settings give the same: 40 of 40 and
15 of 16 (event 12 again).

**Still open:** the other examples and the schema keep CCAKE's default (5.0, λ_ΠΠ on).
They run, but a long τ_Π is not a neutral choice: set `bulk_tau_pi_coeff` explicitly.
