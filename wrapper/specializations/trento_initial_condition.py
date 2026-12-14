import math
import warnings
import os
import shutil
import subprocess
import re
import pandas as pd
import random
import numpy as np
from utils.db import insert_initial_condition
from stages.initial_condition import InitialCondition


def ensure_trento_data_home() -> str:
    """Make the folder in which TRENTo caches its cross-section parameter.

    TRENTo uses $XDG_DATA_HOME/trento, or ~/.local/share/trento when XDG_DATA_HOME is
    not set (get_data_home in src/nucleon.cxx), and makes only the last folder of that
    path. On a machine without ~/.local/share it stops before the first event
    (docs/KNOWN_ISSUES.md #6), so the parent is made here first.
    """
    data_home = os.environ.get('XDG_DATA_HOME')
    if data_home is None:
        data_home = os.path.join(os.environ['HOME'], '.local', 'share')
    os.makedirs(data_home, exist_ok=True)
    return data_home


# ---------------------------------------------------------------------------
# Standalone sparse-file utilities (importable without the wrapper class)
# ---------------------------------------------------------------------------

def read_sparse_trento_file(path: str) -> dict:
    """Read a sparse TRENTo output file (ic*.dat, TA*.dat, or TB*.dat).

    Header format (line 1):
        event_num  dxy  mult  xmin  ymin

    Data lines:
        row_coord  col_coord  value   (only non-zero cells are listed)

    TRENTo writes its TR_[iy][ix] grid row by row, so the first coordinate is
    the row's (y) and the second the column's (x), both at the cell's lower
    corner, even though TRENTo names the first one xcoor.

    Returns a dict with keys:
        dxy, mult, xmin, ymin, n_steps, grid (2-D numpy array, shape [n_steps, n_steps])

    The grid is laid out as TRENTo stores it, grid[iy, ix], with cell centres
        x = xmin + (ix + 1/2) * dxy
        y = ymin + (iy + 1/2) * dxy
    """
    with open(path, 'r') as f:
        lines = f.readlines()

    if not lines:
        raise RuntimeError(f"Empty file: {path}")

    # Parse header
    header = lines[0].split()
    dxy  = float(header[1])
    mult = float(header[2])
    xmin = float(header[3])
    ymin = float(header[4])

    # xmin = -nsteps*dxy/2 is the grid's outer edge (Trento's write_sparse_file)
    xmax   = -xmin
    n_steps = int(round(2.0 * xmax / dxy))

    grid = np.zeros((n_steps, n_steps), dtype=np.float64)

    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        y, x, val = float(parts[0]), float(parts[1]), float(parts[2])
        ix = int(round((x - xmin) / dxy))
        iy = int(round((y - ymin) / dxy))
        if 0 <= ix < n_steps and 0 <= iy < n_steps:
            grid[iy, ix] = val

    return {
        'dxy':    dxy,
        'mult':   mult,
        'xmin':   xmin,
        'ymin':   ymin,
        'n_steps': n_steps,
        'grid':   grid,
    }


def read_ncoll_list_file(ncoll_list_path: str) -> np.ndarray:
    """Read the binary-collision position list file ``ncoll_list{n}.dat`` written
    by the TRENTo C++ binary (requires ``ncoll = true``).

    Each line contains the transverse midpoint ``x y`` of one binary collision
    (average of the two participant nucleon positions).

    Parameters
    ----------
    ncoll_list_path : str
        Path to the ncoll_list{n}.dat file.

    Returns
    -------
    numpy array of shape (Ncoll, 2), columns [x, y] in fm.
    Returns an empty (0, 2) array if no collisions are found.
    """
    points = []
    with open(ncoll_list_path, 'r') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 2:
                points.append((float(parts[0]), float(parts[1])))
    return np.array(points, dtype=np.float64).reshape(-1, 2)


def save_sparse_trento_file(path: str, grid_dict: dict, event_num: int = 0,
                             threshold: float = 0.0) -> None:
    """Write a dense numpy grid to TRENTo sparse format, exactly as TRENTo does.

    Parameters
    ----------
    path       : output file path
    grid_dict  : dict as returned by ``read_sparse_trento_file`` (grid[iy, ix])
    event_num  : event number written in the header (default 0)
    threshold  : cells with value <= threshold are skipped (default 0)
    """
    dxy    = grid_dict['dxy']
    xmin   = grid_dict['xmin']
    ymin   = grid_dict['ymin']
    grid   = grid_dict['grid']
    mult   = float(grid.sum() * dxy * dxy)  # proxy multiplicity

    with open(path, 'w') as f:
        f.write(f"{event_num} {dxy} {mult} {xmin} {ymin}\n")
        n = grid.shape[0]
        for iy in range(n):
            y = ymin + iy * dxy
            for ix in range(n):
                val = grid[iy, ix]
                if val > threshold:
                    x = xmin + ix * dxy
                    f.write(f"{y} {x} {val}\n")   # row (y) first, as TRENTo writes

SHIPPED_ENTROPY_DICT = os.path.join('misc', 'PbPb_5020_sigma0d30_3M.dat')


def centrality_requested(params):
    """TRENTo selects a centrality class unless centrality-min and -max are both negative."""
    return not (params['centrality-min'] < 0 and params['centrality-max'] < 0)


def entropy_dict_path(params, basedir):
    """The entropy dictionary as TRENTo must see it: a relative path is taken from basedir
    (TRENTo runs in the event directory). 'default' means none."""
    path = params['entropy-dict-dir']
    if path == 'default' or os.path.isabs(path):
        return path
    return os.path.join(basedir, path)


class TrentoInitialCondition(InitialCondition):
    def validate(self):
        """Perform validation specific to TRENTo if it's enabled."""
        if self.config['input']['initial_conditions']['type'] != 'Trento':
            return  # Skip validation if TRENTo is not the active IC

        grid = self.config['global']['grid']
        if grid['x_max'] != grid['y_max']:
            warnings.warn("Grid x_max and y_max are different. Using x_max as default.")

        if grid['step_eta'] > 0:
            warnings.warn("step_eta is non-zero, but TRENTo is 2D, setting it to zero.")
            self.config['global']['grid']['step_eta'] = 0


        # A centrality class needs an entropy dictionary. Until 2026-12 the chain reset the
        # class to minimum bias when none was given, so such a config never ran the class
        # it asked for; now it stops.
        params = self.config['input']['initial_conditions']['parameters']
        if centrality_requested(params):
            if params['entropy-dict-dir'] == 'default':
                raise ValueError(
                    f"TRENTo: centrality-min = {params['centrality-min']} and centrality-max = "
                    f"{params['centrality-max']} select a centrality class, which needs an entropy "
                    "dictionary, but entropy-dict-dir is not set. Set it (the chain ships "
                    f"{SHIPPED_ENTROPY_DICT}, for Pb+Pb at 5.02 TeV with nucleon-width 0.3; a "
                    "relative path is taken from global.basedir), or set both centrality-min and "
                    "centrality-max negative for minimum bias between b-min and b-max.")
            path = entropy_dict_path(params, self.config['global']['basedir'])
            if not os.path.isfile(path):
                raise ValueError(f"TRENTo: entropy-dict-dir {path} is not a file.")


        print("Base validation for TRENTo completed.")

    def generate_seed(self):
        """Check if a seed is provided; if set to random, generate a random seed."""
        if self.config['input']['initial_conditions']['parameters']['seed'] == 'random':
            seed = random.randint(0, 2**31 - 1)
            print(f"Generated random seed for TRENTo: {seed}")
        else:
            seed = self.config['input']['initial_conditions']['parameters']['seed']
            print(f"Using provided seed for TRENTo: {seed}")
        return seed

    def create_temp_config(self, seed,event_id):
        """Create a temporary TRENTo configuration file using the YAML-provided parameters."""
        if self.config['input']['initial_conditions']['type'] != 'Trento':
            raise ValueError("create_temp_config should only be called when TRENTo is the active IC.")

        params = self.config['input']['initial_conditions']['parameters']
        event_dir = os.path.join(self.config['global']['output'], "event_" + str(event_id))
        os.makedirs(os.path.join(event_dir, 'trento'), exist_ok=True)

        # TRENTo runs in the event directory (see run) and gets its output path relative to
        # it: TRENTo treats any output path containing ".h" as an HDF5 file and then writes
        # no text files, so an absolute path through a directory such as "runs.hydro" would
        # lose the output.
        output_dir = 'trento'
        if self.config['input'].get('preequilibrium', {}).get('type') == 'freestreaming':
            output_dir = os.path.join('trento', 'ic.hdf')

        config_dir = os.path.join(self.config['global']['output'], "event_" + str(event_id), 'configs')
        os.makedirs(config_dir, exist_ok=True)

        

        config_file_path = os.path.join(config_dir, 'trento_config.dat')

        with open(config_file_path, 'w') as f:
            f.write(f"random-seed = {seed}\n")
            f.write(f"projectile = {params['ion_A']['species']}\n")
            f.write(f"projectile = {params['ion_B']['species']}\n")  # Fixed duplicate "projectile"
            f.write(f"number-events = {params['number-events']}\n")
            f.write(f"entropy-dict-dir = {entropy_dict_path(params, self.config['global']['basedir'])}\n")
            f.write(f"output = {output_dir}\n")
            f.write(f"quiet = {str(params['quiet']).lower()}\n")
            f.write(f"no-header = {str(params['no-header']).lower()}\n")
            f.write(f"ncoll = {str(params['ncoll']).lower()}\n")
            f.write(f"sparse-output = {str(params['sparse-output']).lower()}\n")
            f.write(f"output-format = {str(params['output-format']).lower()}\n")
            f.write(f"reduced-thickness = {params['reduced-thickness']}\n")
            f.write(f"fluctuation = {params['fluctuation']}\n")
            f.write(f"fluctuation-type = {params['fluctuation-type']}\n")
            f.write(f"nucleon-width = {params['nucleon-width']}\n")
            f.write(f"nucleon-width-probability = {params['nucleon-width-probability']}\n")
            f.write(f"constit-width = {params['constit-width']}\n")
            f.write(f"constit-number = {params['constit-number']}\n")
            f.write(f"nucleon-min-dist = {params['nucleon-min-dist']}\n")
            f.write(f"number-nucleons = {params['number-nucleons']}\n")
            f.write(f"woods-saxon-radius = {params['woods-saxon-radius']}\n")
            f.write(f"woods-saxon-thickness = {params['woods-saxon-thickness']}\n")
            f.write(f"woods-saxon-omega = {params['woods-saxon-omega']}\n")
            f.write(f"beta2 = {params['beta2']}\n")
            f.write(f"beta3 = {params['beta3']}\n")
            f.write(f"beta4 = {params['beta4']}\n")
            f.write(f"cross-section = {params['cross-section']}\n")
            f.write(f"normalization = {params['normalization']}\n")
            f.write(f"b-min = {params['b-min']}\n")
            f.write(f"b-max = {params['b-max']}\n")
            f.write(f"centrality-min = {params['centrality-min']}\n")
            f.write(f"centrality-max = {params['centrality-max']}\n")
            f.write(f"grid-max = {self.config['global']['grid']['x_max']}\n")
            f.write(f"grid-step = {self.config['global']['grid']['step_x']}\n")
            # f.write(f"reduced-thickness-form = {params['reduced-thickness-form']}\n")

        print(f"TRENTo config file created at {config_file_path}")
        return config_file_path

    def run(self, event_id):
        """Run the TRENTo IC generator and insert results into the database."""
        if self.config['input']['initial_conditions']['type'] != 'Trento':
            print("Skipping TRENTo execution because it is not the active initial condition.")
            return

        seed = self.generate_seed()
        # absolute: TRENTo runs in the event directory
        config_file_path = os.path.abspath(self.create_temp_config(seed, event_id))
        tmp_trento_dir = os.path.join(self.config['global']['tmp'], "event_" + str(event_id), 'trento')
        output_file = os.path.join(os.path.dirname(tmp_trento_dir), f'trento_output_{event_id}.txt')

        ## Run TRENTo
        # trento executable from basedir
        trento_executable = self.config['global']['basedir'] + '/models/trento/build/src/trento'
        print(f"Running: {trento_executable} -c {config_file_path} > {output_file}")
        event_dir = os.path.join(self.config['global']['output'], "event_" + str(event_id))
        ensure_trento_data_home()
        with open(output_file, 'w') as f:
            result = subprocess.run([trento_executable, '-c', config_file_path],
                                    stdout=f, stderr=subprocess.STDOUT, cwd=event_dir)
        if result.returncode != 0:
            with open(output_file) as f:
                tail = f.read()[-2000:]
            raise RuntimeError(
                f"TRENTo failed (exit {result.returncode}) — tail of {output_file}:\n{tail}")

        # Parse the output and insert results into the database
        events_data = self.parse_output(output_file)
        if events_data:
            event_data = events_data[0]  # Assume one event per execution
            insert_initial_condition(
                self.db_connection,
                event_id=event_id,
                seed=seed,
                seed2=None,
                ic_type='trento'
            )
            self.centrality_estimator = event_data['s']/self.config['input']['initial_conditions']['parameters']['normalization']


        #convert to ccake format
        ccake_ic_path = os.path.join(self.config['global']['output'], "event_" + str(event_id), 'trento', f'ccake_ic.dat')
        sparse_output = False
        #check for freestreaming
        if self.config['input'].get('preequilibrium', {}).get('type') != 'freestreaming':
            if self.config['input']['initial_conditions']['parameters']['sparse-output'] == True:
                sparse_output = True
                trento_ic_path = os.path.join(self.config['global']['output'], "event_" + str(event_id), 'trento', f'ic0.dat')

            else:
                trento_ic_path = os.path.join(self.config['global']['output'], "event_" + str(event_id), 'trento', f'0.dat')
            self.convert_to_ccake( trento_ic_path,ccake_ic_path, sparse_output)

        # When ncoll = true, TRENTo writes ncoll_list{n}.dat with the (x,y)
        # midpoints of each binary collision.  Log the count as a sanity check.
        ncoll_enabled = self.config['input']['initial_conditions']['parameters'].get('ncoll', False)
        if ncoll_enabled:
            try:
                self.read_ncoll_list(event_id, event_num=0)
            except FileNotFoundError as exc:
                print(f"[ncoll] Warning: {exc}")

        # persist the CCAKE-format initial condition to the top-level output dir
        # so it survives end-of-run cleanup. Controlled by the per-stage
        # 'keep_result' flag.
        keep_result = self.config['input']['initial_conditions']['parameters'].get('keep_result', False)
        if keep_result and os.path.exists(ccake_ic_path):
            dest = os.path.join(self.config['global']['output'], f"ccake_ic_{event_id}.dat")
            shutil.copy2(ccake_ic_path, dest)
            print(f"Persisted initial condition to {dest}")

    def parse_output(self, output_file):
        """Parse the output file to extract entropy and eccentricity information."""
        with open(output_file, 'r') as f:
            lines = f.readlines()

        events_data = []
        ncoll_enabled = self.config['input']['initial_conditions']['parameters'].get('ncoll', False)

        for line in lines:
            fields = re.split(r'\s+', line.strip())
            if len(fields) < 8 or not fields[0].isdigit():
                continue

            try:
                if ncoll_enabled and len(fields) == 9:
                    event = {
                        'ev': int(fields[0]),
                        'b': float(fields[1]),
                        'Npart': int(fields[2]),
                        'Ncoll': int(fields[3]),
                        's': float(fields[4]),
                        'e2': float(fields[5]),
                        'e3': float(fields[6]),
                        'e4': float(fields[7]),
                        'e5': float(fields[8])
                    }
                    events_data.append(event)
                elif not ncoll_enabled and len(fields) == 8:
                    event = {
                        'ev': int(fields[0]),
                        'b': float(fields[1]),
                        'Npart': int(fields[2]),
                        's': float(fields[3]),
                        'e2': float(fields[4]),
                        'e3': float(fields[5]),
                        'e4': float(fields[6]),
                        'e5': float(fields[7])
                    }
                    events_data.append(event)
                self.centrality_estimator = event['s']
            except ValueError:
                continue

        return events_data
    

    # ------------------------------------------------------------------
    # Binary-collision density helpers
    # ------------------------------------------------------------------

    def read_ncoll_list(self, event_id: int, event_num: int = 0) -> np.ndarray:
        """Read the binary-collision position list from ``ncoll_list{event_num}.dat``.

        TRENTo writes this file when ``ncoll = true``.  Each line is the
        transverse midpoint (x, y) of one colliding nucleon pair.

        Parameters
        ----------
        event_id  : pipeline event identifier (used to locate the output directory)
        event_num : TRENTo event index within that run (default 0 for single-event runs)

        Returns
        -------
        numpy array of shape (Ncoll, 2), columns [x, y] in fm.
        """
        trento_dir = os.path.join(
            self.config['global']['output'], f"event_{event_id}", 'trento'
        )
        ncoll_path = os.path.join(trento_dir, f'ncoll_list{event_num}.dat')

        if not os.path.isfile(ncoll_path):
            raise FileNotFoundError(
                f"ncoll_list{event_num}.dat not found at {ncoll_path}. "
                "Make sure ncoll = true in the TRENTo config."
            )

        positions = read_ncoll_list_file(ncoll_path)
        print(f"[ncoll] event {event_id} (TRENTo #{event_num}): Ncoll = {len(positions)}")
        return positions

    def convert_to_ccake(self, input_file, output_file, sparse_output):
        """Convert the TRENTo output to CCAKE input format, in TRENTo's own frame.

        TRENTo stores its grid as TR_[iy][ix] (event.cxx): a row is one y, a
        column one x, and the impact parameter lies along x (the binary-collision
        list ncoll_list*.dat is in the same frame). Positions written here are
        cell centres, where TRENTo evaluated the profile:
        (i + 1/2)*step - xymax, with xymax = nsteps*step/2.
        """
        step = self.config['global']['grid']['step_x']  # TRENTo grids are square
        stepEta = 0.1
        etamin = -0.5

        with open(input_file, 'r') as infile:
            lines = infile.readlines()

        rows = []
        if sparse_output:
            # TRENTo's write_sparse_file walks the grid row by row and writes
            # "<row coord> <column coord> value", i.e. "y x value" despite naming
            # the first one xcoor, both at the cell's lower corner (from -xymax).
            # The optional header line has 5 fields, so keep exactly the 3-field
            # lines: works with and without no-header, never drops a data line.
            nsteps = math.ceil(2.0 * self.config['global']['grid']['x_max'] / step)
            for line in lines:
                fields = line.split()
                if len(fields) != 3 or fields[0].startswith('#'):
                    continue
                try:
                    y, x, eps = map(float, fields)
                except ValueError:
                    continue
                rows.append((x + 0.5 * step, y + 0.5 * step, eps))
        else:
            # Dense block grid: one data row per y, one column per x. '#' header
            # lines are excluded from the row count.
            data = [line.split() for line in lines
                    if line.strip() and not line.lstrip().startswith('#')]
            nsteps = len(data)
            xymax = 0.5 * nsteps * step
            for iy, eps_values in enumerate(data):
                y = (iy + 0.5) * step - xymax
                for ix, eps in enumerate(eps_values):
                    rows.append(((ix + 0.5) * step - xymax, y, eps))

        first_centre = round(0.5 * step - 0.5 * nsteps * step, 12)
        with open(output_file, 'w') as outfile:
            outfile.write(f"#0 {step} {step} {stepEta} 0 {first_centre} {first_centre} {etamin}\n")
            for x, y, eps in rows:
                outfile.write(f"{round(x, 12)} {round(y, 12)} 0 {eps} 0 0 0 0 0 0 0 0 0 0 0 0 0\n")
