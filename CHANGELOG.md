# Changelog

## v2 (unreleased)

Every module now comes from its `main`, with its own tests and CI. This section lists
what changes for someone running the chain.

### Results that change

- **TRENTo centrality.** A centrality class without `entropy-dict-dir` used to fall back to
  minimum bias without a word; the chain now stops with an error. The
  `pbpb_5p02_trento_iccing` example now uses the shipped dictionary
  (`misc/PbPb_5020_sigma0d30_3M.dat`) and really runs 0-5%. `pbpb_5p02_trento_ccake` and
  `pbpb_5p02_trento_jets` (nucleon width 0.5, for which no dictionary exists) always ran
  minimum bias, and a peripheral event can leave no cell above `energy_cutoff`, so the run
  stops at particlization. They now select 0-5% by impact parameter (`b-max: 3.5` fm, the
  geometric 0-5% of Pb+Pb).
- **ICCING ran every input event for each chain event** (`last_event` was the number of
  events minus 1). It now runs one event. ICCING main also has a CMake build and honours
  its seed, so ICCING outputs differ from the old pin.
- **AMPTGenesis** main defaults to `milne_momentum: grid`; the old pin always used
  `parton`. The AMPT examples and tiny configs set `milne_momentum: parton`, the convention
  in which K = 1.44 was calibrated. `sample_radius` is now in units of 2 sigma (default 1;
  it was sigma, default 2). AMPTGenesis main also fixes several bugs of the old pin
  (u/d charges, the initial bulk column, `debug.root` always written).
- **`pbpb_5p02_trento_iccing`** now has bulk viscosity (the setup of the BES tune: A = 2.6,
  `bulk_tau_pi_coeff: 0.25`, λ_ΠΠ off, with the sampler's bulk δf) and ICCING's
  `max_charge_to_energy: 1`; it was shear-only, and 3 of 16 separate 0-5% events aborted in
  CCAKE. 15 of 16 now finish. `pbpb_tiny` uses the same setup. Its
  normalisation has not been retuned (KNOWN_ISSUES #5 and #7).
- **The T2 Gubser check** asked for shear `relaxation_mode: gubser`; CCAKE's value is
  `Gubser`, so the check never used the Gubser relaxation time. It now does; its
  tolerances are unchanged, and it passes them.
- **CCAKE** main, with the corrected second-order terms of the bulk and shear equations and
  the other fixes listed in CCAKE's history. The chain still patches its neighbour grid to
  4x the domain (KNOWN_ISSUES #0).

### Configuration

- New CCAKE keys, passed on whenever they are set: `initial_conditions.freezein`, the new
  shear, bulk, diffusion and source modes and parameters. Keys without a schema default are left to CCAKE's own default. Until now the
  wrapper wrote a fixed list of keys and dropped every other one without a word.
- CCAKE: `critical_scaling_enabled` (with `critical_scaling_local_xi0`,
  `critical_scaling_max`) replaces `critical_scaling_bulk`, which CCAKE never read; setting
  the key CCAKE reads had no effect before (KNOWN_ISSUES #3). `particlization.type` is
  gone (freeze-out is always at constant energy density; CCAKE ignored it).
- ICCING: `max_charge_to_energy` (passed only when set); `t_b` accepts only 1;
  `background_points` has no effect in ICCING and is no longer passed; values with spaces
  are quoted as ICCING reads them.
- AMPTGenesis: `milne_momentum`, `eta_deposit_center`, `input.test_particles`,
  `output.debug_root`.
- AMPT: the optional `ithick` line (finite nuclear thickness in the string
  initialisation), written only when set.
- BQSSampler: the keys it never read are gone (`chemical_potentials`,
  `charge_to_baryon_ratio`, `vdw_*`, `bsq_constraints`, `charge_to_baryon`,
  `qvdw_table_cache`); new `sample_negative`, `negative_output_file`,
  `skip_negative_udsigma`, `delta_f_charges`, and for `hrg_model: qvdw` the table keys
  (`qvdw_table` is required and checked).
- TRENTo: `output-format` defaults to false (with true, TRENTo also writes an HDF5 file it
  refuses to overwrite on the next event); TRENTo runs in the event folder.
- Relative paths: the TRENTo entropy dictionary, `freezein.input_file` and
  `sigmaB_table_path` are read against `global.basedir`.
- `configs/all_options/`: keys without a schema default are written commented out, so the
  reference configs set nothing a module did not choose.

### Fixes

- afterdecays raised `KeyError: 'path_to_spectra_uncorrected'` when only
  `path_to_spectra` was given.
- The analytical Cooper-Frye stage did not notice when its program failed.
- The SMASH stage removed its leftovers with an unquoted `rm -rf` through the shell.
- `wrapper/main.py` stopped with "unable to open database file" when the folder of the
  database did not exist yet (`runs/pbpb.db` in a fresh clone); it now makes the folder.
- Free-streaming handoff to CCAKE and the TRENTo frame (x and y, cell centres); see
  KNOWN_ISSUES #2 and #4.
- Setup refuses the conda `base` env, and never acts on another checkout through a
  `WORKDIR` stored in the env.
- TRENTo stopped before the first event on a machine without `~/.local/share`
  (KNOWN_ISSUES #6); the TRENTo stage now makes the folder first.

### New

- Example `restart_from_external_trento`.
- `utils/fragment_jets`: PYTHIA 8 fragmentation of the jet partons after CCAKE, merged into
  the SMASH input.
- TRENTo binary collisions as a dijet vertex source.
- `provenance.yml` in every event folder.

### Installation

- `environment.yaml` installs as is (gsl 2.7, gfortran, sqlite, CMake 3, ROOT 6.32).
- Cabana 0.8.0 with CCAKE's neighbour-list patch, as in CCAKE's own CI.
- HepMC3 is built without its Python bindings, which nothing uses: they picked up
  whichever Python CMake found first and failed to build against the runner's system Python.
- Submodule URLs are HTTPS, so no GitHub SSH key is needed.
- The SLURM scripts carry no personal account or env; `submit_chain_ampt.sh` is now
  `scripts/submit_from_surfaces.sh` and needs its folders set.
- The scripts export `PYTHONNOUSERSITE=1`, so packages in `~/.local` cannot shadow the
  env's.
- Other machines: `environment-macos.yaml` for macOS (clang, OpenMP, gfortran and bash 5
  from conda-forge). The setup scripts work without `wget`, `sha256sum`, `nproc` or `g++`
  (Kokkos and Cabana get their compiler from `CHAIN_CXX`, `g++` on Linux as before).
  `.gitattributes` keeps LF line endings in a checkout made with Windows git.
- macOS: the whole chain builds and runs with the env's clang 16 (which ROOT 6.32 holds
  back) and a recent Command Line Tools. Everything below applies on macOS only.
  - The setup scripts choose the SDK once per `./chain` run: xcrun's, else the newest
    installed one with which C++20 `<complex>` compiles (the math.h of SDK 27 needs a newer
    clang in C++20 mode; qvector_writter and qvector_analysis failed). CMake builds get it
    as `CMAKE_OSX_SYSROOT`; Kokkos is rebuilt when the choice changes.
  - `setup/macos.cmake`, passed to every CMake build: turns off libc++'s availability
    marks, which refused floating-point `std::to_chars` (ICCING), and drops clang's second
    rpath with OpenMP.
  - dyld refuses a program with the same rpath twice: CCAKE, SMASH and AMPT built but did
    not start. SMASH takes the rpath from ROOT only, AMPT links with `-nodefaultrpaths`.
  - ICCING takes `cyl_bessel_k` from Boost.Math, which libc++ lacks
    (`setup/patches/iccing-libcxx-cyl-bessel-k.patch`): its results differ from Linux in
    the last bits.
  - analytical_cooperfrye is built with the env's compiler, not `/usr/bin/c++`.
  - `environment-macos.yaml` adds pkg-config, which HDF5's `h5c++` needs (TRENTo).
  - `environment-macos.yaml` pins ROOT 6.32.16 and Boost 1.85 (Linux keeps Boost 1.78), so
    the Mac env comes from conda-forge alone. With `nodefaults` and Boost 1.78, conda gave
    ROOT 6.32.0, built with runtime C++ modules, whose interpreter fails at start (libc++
    16 has no `<mdspan>`): SMASH aborted and qvector_writter crashed in T1. 6.32.16 cannot
    be installed with Boost 1.78 (icu). Boost 1.85's `cyl_bessel_k` (ICCING) gives the same
    numbers as 1.78's. Boost 1.85 no longer needs libc++ to keep `std::unary_function`,
    which Boost 1.78 did (TRENTo, AMPTGenesis), so `setup/macos.cmake` no longer asks for it.
- `environment.yaml` and `environment-macos.yaml` pin numpy 1.26, the version Linux has
  (Boost 1.78 needs numpy < 2 there); the Mac env had numpy 2.2.
- `./chain` checks for bash 4 or newer and, if it is older, says to activate the env. Under
  macOS's own bash 3.2 it stopped with "unbound variable".
- `./chain install` and `./chain rebuild` first check for the system tools the conda env
  does not provide (git, make, patch, rsync, curl or wget) and name any that are missing;
  `./chain doctor` checks them too, and the README lists them. On a fresh Ubuntu under
  WSL, which has no make, every build failed with CMake's "unable to find a build
  program". Without patch the CCAKE patch was skipped with only a warning; without rsync
  every event failed.
- `environment.yaml` and `environment-macos.yaml` list `nodefaults`: with Miniconda or
  Anaconda, conda otherwise adds Anaconda's own channel (`repo.anaconda.com`), whose
  terms of use can require a licence, and mixes its builds with conda-forge's.
- Lock files: `conda-linux-64.lock` and `conda-osx-arm64.lock` list the exact packages
  the chain was tested with (`conda create -n ctop --file <lock file>`, no solving). They
  were made with `conda list --explicit --md5` from envs that passed the install, the
  doctor, the example, T0 and T1. The README installs from them and explains conda's
  version, Miniforge, clusters, WSL and macOS. In the Linux lock, pythia8 and awkward-cpp
  are builds for processors with AVX2; the README says to use `environment.yaml` on older
  ones.

### Tests and CI

- `chain.yml` keeps its two caches (the env and ccache) per processor, keyed on the flags
  `-march=native` gives on the runner. CCAKE, TRENTo and PYTHIA are built with
  `-march=native`, which ccache treats as the same flag everywhere, so it can hand objects
  compiled for one processor to a runner with another. In pull request #10, CCAKE died
  with SIGILL in T1 after ccache had reused 300 of 421 objects from the nightly run.
- T0 covers the config each stage writes for its module (TRENTo, ICCING, AMPT,
  AMPTGenesis, CCAKE, BQSSampler, the afterburners); every fix above has a test that
  failed before it.
- `ci.yml`: T0 and lint on every pull request; "CI result" is the check to require.
- `chain.yml`: the whole chain built with `./chain install` and the tiny T1 chains,
  nightly and on pull requests that touch the installation, the wrapper or the pins.
- A package source of the runner image that fails `apt-get update` (packages.microsoft.com
  returned 403 on 2026-12-13 and stopped the nightly) is a warning, not a failure
  (`ci/apt-install.sh`); the install itself still has to succeed.
- T2 data folders default to `tests/t2/data/` (`CHAIN_VGCC_DIR`,
  `CHAIN_GOLD_SURFACES_DIR` override).
- `portability.yml` (by hand): `ci/portability.sh`, a fresh install, doctor, T0 and T1, on
  Linux ARM, WSL 2 (Ubuntu 24.04) and Rocky Linux 8 (glibc 2.28). macOS is tested on a
  Mac (GitHub's Apple-silicon runners were not available).

### Removed

- iS3D (stage file and SMASH branch), the build products and job logs that were tracked
  in `models/analytical_cooperfrye`, the retired patches (CCAKE jet final state,
  BQSSampler config spaces).
