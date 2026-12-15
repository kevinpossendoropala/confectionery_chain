# confectionery_chain

Runs a heavy-ion collision event through a chain of codes: an initial
condition, an optional overlay and pre-equilibrium stage, viscous
hydrodynamics, particlization, an afterburner and the flow analysis. Each
stage is one program, and one YAML file says which program runs at each stage
and with which settings.

```
initial_conditions -> overlay -> preequilibrium -> hydrodynamics
   -> particlization -> afterburner -> analysis
```

The stages pass files to each other on disk. A stage set to `none` is skipped,
so a run can also start from the output of an earlier one (for example a
freeze-out surface).

## Modules

| Module | Stage | Repository | Branch |
|---|---|---|---|
| [AMPT](models/AMPT) | initial condition | the-nuclear-confectionery/AMPT | main |
| [trento](models/trento) | initial condition | the-nuclear-confectionery/trento | main |
| [AMPTGenesis](models/AMPTGenesis) | overlay: AMPT partons onto the hydro grid | the-nuclear-confectionery/AMPTGenesis | main |
| [ICCING](models/ICCING) | overlay: B, S, Q charge fluctuations | the-nuclear-confectionery/ICCING | main |
| [freestream](models/freestream) | pre-equilibrium (free streaming) | Duke-QCD/freestream | fixed commit |
| [CCAKE](models/CCAKE) | hydrodynamics | the-nuclear-confectionery/CCAKE | main |
| [BQSSampler](models/BQSSampler) | particlization | the-nuclear-confectionery/BQSSampler | main |
| [analytical_cooperfrye](models/analytical_cooperfrye) | particlization (analytic spectra) | in this repository | |
| [smash](models/smash) | afterburner | the-nuclear-confectionery/smash | main |
| [decays](models/decays) | afterburner (decays only) | the-nuclear-confectionery/decays | nuc |
| [qvector_writter](models/qvector_writter) | analysis: Q-vectors | the-nuclear-confectionery/qvector_writter | main |
| [qvector_analysis](analysis/qvector_analysis) | analysis: flow from the Q-vectors | the-nuclear-confectionery/qvector_analysis | overhaul-with-centrality |
| [sample_dijets](utils/sample_dijets) | dijets for CCAKE | in this repository | |
| [fragment_jets](utils/fragment_jets) | PYTHIA 8 fragmentation after CCAKE | in this repository | |

Each module is a git submodule. This repository records the exact commit of
each one, so a given commit of the chain always builds the same codes.

## Installation

The chain runs on Linux (also under WSL 2 on Windows) and on Macs with Apple
silicon. You need internet access during the install, about 15 GB of disk
(4.6 GB for the conda environment, 4 GB for the modules and tables, and about
6 GB of downloaded packages, which `conda clean --all` removes afterwards), and
a few system tools: git, make, patch, rsync and curl. Clusters have them; on a
fresh Ubuntu or WSL install them with

```sh
sudo apt install git make patch rsync curl
```

(`sudo dnf install ...` on Rocky or Fedora). On a Mac they come with Xcode's
command line tools and the conda environment. `./chain install` stops and names
any that are missing.

### 1. conda

You need conda 23.10 or newer, or mamba. Older versions of conda take hours to
set up this environment, or run out of memory. Check with

```sh
conda --version
conda config --show solver     # should say libmamba
```

If you have no conda, or an older one:

- on a cluster, look for a module first (`module avail conda`, `module avail
  forge`). On Delta: `module load miniforge3-python`, then `conda init bash`
  once and log in again;
- anywhere else, install Miniforge in your own folder (no admin rights needed):

  ```sh
  curl -L -O "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-$(uname)-$(uname -m).sh"
  bash Miniforge3-$(uname)-$(uname -m).sh -b -p ~/miniforge3
  ~/miniforge3/bin/conda init "$(basename "$SHELL")"     # then open a new terminal
  ```

If your home folder has a small quota, as on most clusters, keep the
environment and conda's downloads on a bigger disk:

```sh
conda config --add envs_dirs /a/bigger/disk/conda/envs
conda config --add pkgs_dirs /a/bigger/disk/conda/pkgs
```

On a Mac you also need Xcode's command line tools: `xcode-select --install`.

### 2. Install

```sh
git clone https://github.com/the-nuclear-confectionery/confectionery_chain.git
cd confectionery_chain

conda create -n ctop --file conda-linux-64.lock   # on a Mac: conda-osx-arm64.lock
conda activate ctop

./chain install
conda deactivate && conda activate ctop  # loads the variables the install stored in the env
./chain doctor                           # checks that everything was built
```

The lock files list the exact packages the chain was tested with, so conda has
nothing to solve. `environment.yaml` (`environment-macos.yaml` on a Mac, and
on an Intel Mac) lists what the chain needs without fixing the versions:
`conda env create -f environment.yaml` gives the newest versions that fit,
which nobody has tested yet.

`./chain install` checks out the submodules, builds the libraries the modules
need (HepMC3, PYTHIA 8, Kokkos and Cabana, installed into the conda
environment), builds every module and downloads the tables. If one piece
fails, the others are still built; the message names the failed pieces, and
`setup/logs/<name>.log` has the build output. Running it again only redoes what
is missing.

It took 12 minutes on 32 cores of Delta and about 20 minutes on a MacBook.
`CHAIN_JOBS` sets the number of parallel build jobs (the default is every
core); on a Mac with 16 GB of memory or less, use `CHAIN_JOBS=4`.

Do not install into the conda `base` environment: `./chain` refuses to.

### On a cluster

- Several modules are compiled for the processor of the machine that builds
  them. Build on the kind of node you will run on: a program built on another
  kind can stop with "Illegal instruction".
- A few packages in `conda-linux-64.lock` (pythia8, awkward-cpp) are built for
  processors with AVX2 (Intel since 2013, AMD since 2015). On older nodes, create
  the env from `environment.yaml` instead: conda then picks builds for that
  processor.
- `./chain install` downloads code and tables. If the compute nodes have no
  internet, run it on a login node with `CHAIN_JOBS=4`.

### On Windows

Use WSL 2 with Ubuntu, and clone into your Linux home folder (`~`), not under
`/mnt/c`: files there are much slower and lose their Unix permissions.

### On a Mac

Tested on Apple silicon with macOS 26. The Mac uses ROOT 6.32.16 and Boost 1.85,
while Linux uses Boost 1.78: with Boost 1.78, conda-forge gives the Mac ROOT
6.32.0, whose interpreter does not work there. The install chooses a macOS SDK
that the environment's compiler can use (the newest SDKs can be too new for it)
and applies a few build settings that only macOS needs; `CHANGELOG.md` lists them.
ICCING uses Boost's Bessel function on a Mac, so its numbers can differ from
Linux in the last digits.

## Running an example

The examples are in [examples/](examples/); its README lists what each one
runs. The quickest is `pbpb_5p02_trento_ccake`: one Pb+Pb event at 5.02 TeV,
TRENTo, then CCAKE in 2+1D, BQSSampler, SMASH decays and the Q-vectors. It runs
in about a minute and a half on 12 cores.

1. Copy the config and fill in its three paths: where the results go, a
   scratch folder, and this repository.

   ```sh
   cp examples/pbpb_5p02_trento_ccake/config.yml my_pbpb.yml
   sed -i.bak -e "s|<REPLACE:/path/for/results>|$PWD/runs/pbpb|" \
              -e "s|<REPLACE:/path/for/scratch>|$PWD/runs/pbpb_tmp|" \
              -e "s|<REPLACE:/path/to/confectionery_chain>|$PWD|" my_pbpb.yml
   ```

2. Run event 0:

   ```sh
   export OMP_NUM_THREADS=12      # threads CCAKE uses
   python wrapper/main.py 0 runs/pbpb.db my_pbpb.yml
   ```

   The three arguments are the event number, a SQLite file that records each
   event (made if it does not exist), and the config.

3. Look at the results, in `runs/pbpb/`:

   | File | What it is |
   |---|---|
   | `event_0/trento/ccake_ic.dat` | the initial condition handed to CCAKE |
   | `event_0/ccake/freeze_out.dat` | the freeze-out surface |
   | `event_0/BQSSampler/particle_list.dat` | the sampled hadrons |
   | `event_0/smash/SMASH_HepMC_particles.root` | the hadrons after the decays |
   | `q_0.root` | the Q-vectors of event 0 |
   | `event_0/configs/` | the input file the chain wrote for each module |
   | `event_0/provenance.yml` | the seeds used, the commit of the chain and of every module, and the full config |

To run more events, change the event number: `python wrapper/main.py 1 ...`,
`2`, and so on. Seeds are drawn at random for each event unless the config sets
them (`seed:`); `provenance.yml` records the ones used. For many events on a SLURM cluster, see `scripts/`.

The other examples work the same way. Some need input that is not in this
repository, such as the baryon-rich equation of state for the Au+Au examples;
the comment at the top of each config says what it needs.

## The `./chain` command

| Command | What it does |
|---|---|
| `./chain install` | builds everything (see Installation) |
| `./chain doctor` | checks the environment, the libraries, the tables and every module's executable |
| `./chain status` | for each module: the commit this repository records, the commit checked out, local changes, built or not |
| `./chain status --remote` | the same, plus the newest commit of each module's branch on GitHub |
| `./chain update <module>` | checks out the recorded commit of a module and rebuilds it |
| `./chain update --all` | the same for every module |
| `./chain update <module> --latest` | moves a module to the newest commit of its branch and rebuilds it |
| `./chain rebuild <module>` | deletes a module's build folder and builds it again |
| `./chain validate t0` (or `t1`, `t2`) | runs the tests (see Tests) |
| `./chain modules` | lists the module names the commands accept |

Add `--no-build` to `update` to change the checkout without rebuilding. `update`
never touches a module with local changes: it says so and skips it.

### Common tasks

**Get the newest version of the chain.** `git pull` brings the new versions of
the chain's own files and the new recorded commits of the modules, but it does
not change the modules' checkouts. Follow it with `./chain update --all`:

```sh
git pull
./chain update --all
./chain status          # the "pinned" and "HEAD" columns should now agree
```

If the lock file changed, make the environment again, then run `./chain install`
(it rebuilds the libraries it keeps in the environment):

```sh
conda deactivate
conda env remove -n ctop
conda create -n ctop --file conda-linux-64.lock   # on a Mac: conda-osx-arm64.lock
conda activate ctop
./chain install
```

**Try the newest commit of one module**, for example CCAKE:

```sh
./chain update ccake --latest
```

To keep it, record it in the chain with `git add models/CCAKE` and
`git commit`. To go back, run `./chain update ccake`.

**Change a module's code.** Edit it under `models/`, then `./chain rebuild
<module>`. While the module has local changes, `./chain update` leaves it
alone; commit, stash or discard them first.

**Something does not build.** Read `setup/logs/<module>.log`, fix the cause,
then `./chain rebuild <module>`. `./chain doctor` lists what is still missing.

## Tests

| Tier | What it checks | Time |
|---|---|---|
| `t0` | every example and test config against the schema; the input file each stage writes for its module; the file converters | under a minute, nothing built needed |
| `t1` | small chains (`tests/t1/configs/`) run end to end: AMPT, TRENTo with ICCING, TRENTo with free streaming, jets | about 20 minutes |
| `t2` | CCAKE against the semi-analytic Gubser solution, and conservation of charge and entropy in a real event | about 30 minutes on 32 cores |

GitHub runs t0 and the lint checks on every pull request, and the full install
with t1 every night and on pull requests that change the installation, the
wrapper or the module commits.

## Where things are

```
chain                   the ./chain command
setup/                  the install and build scripts
wrapper/                the Python code that runs the chain (main.py, one file per module)
wrapper/utils/schema.yml  every config key, its type and its default
configs/all_options/    one config per module with every key, made from the schema
examples/               complete configs, ready to run
tests/                  t0, t1 and t2
scripts/                SLURM scripts
models/, analysis/      the modules (git submodules)
utils/                  the dijet sampler and the jet fragmentation
docs/KNOWN_ISSUES.md    problems we know about, and what to do about them
CHANGELOG.md            what changed between versions
```
