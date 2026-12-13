import math
import os
import warnings

import numpy as np
import yaml

import external_packages.freestream as freestream
from stages.preequilibrium import Preequilibrium
from utils.db import insert_preequilibrium


def trento_grid_max(nsteps, step):
    """Half-width TRENTo actually used for an nsteps x nsteps grid of the given step.

    TRENTo sets nsteps = ceil(2*grid-max/grid-step) and then grid-max =
    nsteps*grid-step/2 (event.cxx), so whenever grid-step does not divide
    2*grid-max the real grid is wider than the configured x_max. FreeStreamer must
    be given the real half-width, or the profile is rescaled by
    x_max/(nsteps*step/2) and streamed the wrong distance.
    """
    return 0.5 * nsteps * step


def freestream_to_ccake(ic, grid_max, tau_fs):
    """Free-stream a TRENTo profile to tau_fs and map it onto CCAKE's IC columns.

    Parameters
    ----------
    ic       : (n, n) array, the TRENTo profile tau*T^{tau tau} as TRENTo stores
               it: ic[iy][ix] (a row is one y, a column one x; event.cxx TR_).
    grid_max : outer edge of the outermost cell in fm (TRENTo's xymax_, see
               trento_grid_max), *not* the configured x_max.
    tau_fs   : free-streaming time in fm (= hydro start time).

    Returns
    -------
    (columns, header) where columns is a dict of flat arrays keyed by the
    Preequilibrium.write_preeq argument names (x, y, eta, e, ..., pietaeta) and
    header is (stepx, stepy, stepEta, xmin, ymin, etamin). Units follow ic: a
    TRENTo profile in GeV/fm^2 gives e and pi^{ij} in GeV/fm^3 (pi^{etaeta} in
    GeV/fm^5), which is what CCAKE's read_ccake expects.
    """
    ic = np.asarray(ic, dtype=float)
    if ic.ndim != 2 or ic.shape[0] != ic.shape[1]:
        raise ValueError(f"freestreaming needs a square 2D profile, got shape {ic.shape}")

    fs = freestream.FreeStreamer(ic, grid_max, tau_fs)

    # FreeStreamer works on the same cell-centred grid TRENTo uses:
    # nsteps cells of width 2*grid_max/nsteps, centres at
    # +-grid_max*(1 - 1/nsteps).  Using +-grid_max here would stretch
    # the grid by nsteps/(nsteps-1) and disagree with stepx below.
    nsteps = ic.shape[0]
    xymax = grid_max * (1.0 - 1.0 / nsteps)
    xy = np.linspace(-xymax, xymax, nsteps)
    # Index conventions.  FreeStreamer takes and returns arrays laid out
    # [iy][ix], exactly as TRENTo stores them (it splines initial.T so the
    # spline's first argument is x), and indexes its tensors (tau, x, y) =
    # (0, 1, 2), with component 1 along cos(phi) = x.  So TRENTo's frame is
    # FreeStreamer's frame: x varies along array axis 1, y along axis 0.
    x, y = np.meshgrid(xy, xy)          # x[iy, ix] = xy[ix], y[iy, ix] = xy[iy]
    eta = np.zeros_like(x)

    e = fs.energy_density()
    rhoB = np.zeros_like(e)
    rhoS = np.zeros_like(e)
    rhoQ = np.zeros_like(e)

    ux = fs.flow_velocity(1)
    uy = fs.flow_velocity(2)
    ueta = np.zeros_like(e)

    # Free streaming of massless partons is conformal, so Pi = 0.
    bulk = np.zeros_like(e)

    pi = fs.shear_tensor()
    pixx = pi[..., 1, 1]
    pixy = pi[..., 1, 2]
    piyy = pi[..., 2, 2]
    # Boost invariance + reflection symmetry about eta = 0.
    pixeta = np.zeros_like(e)
    piyeta = np.zeros_like(e)
    # pi^mu_mu = 0 in Milne (g = diag(1, -1, -1, -tau^2)) gives
    # tau^2 pi^etaeta = pi^tautau - pi^xx - pi^yy.  For free
    # streaming this equals -e/3 (vanishing longitudinal pressure),
    # so it is emphatically not zero.
    pietaeta = (pi[..., 0, 0] - pi[..., 1, 1] - pi[..., 2, 2]) / tau_fs**2

    stepx = 2 * grid_max / nsteps
    stepy = 2 * grid_max / nsteps
    stepEta = 1
    header = (stepx, stepy, stepEta, -xymax, -xymax, 0)

    columns = {
        'x': x, 'y': y, 'eta': eta, 'e': e,
        'rhoB': rhoB, 'rhoS': rhoS, 'rhoQ': rhoQ,
        'ux': ux, 'uy': uy, 'ueta': ueta, 'bulk': bulk,
        'pixx': pixx, 'pixy': pixy, 'pixeta': pixeta,
        'piyy': piyy, 'piyeta': piyeta, 'pietaeta': pietaeta,
    }
    return {k: np.asarray(v).flatten() for k, v in columns.items()}, header


def pick_trento_event(names):
    """The ic.hdf dataset to free-stream: event_0, the one TRENTo's stdout line,
    and hence the centrality estimator, refer to (events_data[0])."""
    if not names:
        raise RuntimeError("ic.hdf contains no events")
    if 'event_0' in names:
        return 'event_0'
    return sorted(names)[0]


class Freestreaming(Preequilibrium):
    def __init__(self, config, db_connection):
        super().__init__(config, db_connection)

    def validate(self, event_id):
        if self.config['input']['preequilibrium']['type'] != 'freestreaming':
            raise ValueError("Invalid preequilibrium type specified.")
        # Reject hydro options that cannot work with fs.dat now, before the
        # free streaming runs, rather than after it in the hydro stage.
        hydro = self.config['input'].get('hydrodynamics') or {}
        if str(hydro.get('type')).lower() == 'ccake':
            from specializations.ccake_hydro import reject_freestream_incompatible
            reject_freestream_incompatible(hydro)
        print("Freestreaming validation passed.")

    def create_temp_config(self, event_id):
        """Create a temporary configuration file for freestreaming."""
        output_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", 'freestream')
        config_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", 'configs')
        os.makedirs(output_dir, exist_ok=True)

        config_data = {
            'grid-max': self.config['global']['grid']['x_max'],
            'grid-step': self.config['global']['grid']['step_x'],
            'tau_fs': self.config['global']['tau_hydro'],
            'label': f"event_{event_id}",
            'output': output_dir
        }

        config_file_path = os.path.join(config_dir, 'freestream_config.yaml')
        with open(config_file_path, 'w') as f:
            yaml.dump(config_data, f)

        print(f"Freestreaming config file created at {config_file_path}")
        return config_file_path

    def run(self, event_id):
        """Run the freestreaming module."""
        import h5py

        config_file_path = self.create_temp_config(event_id)
        with open(config_file_path, 'r') as f:
            parsed_file = yaml.safe_load(f)

        x_max = parsed_file['grid-max']
        step = parsed_file['grid-step']
        tau_fs = parsed_file['tau_fs']
        output_path = parsed_file['output']

        initial_file = os.path.join(self.config['global']['output'], f"event_{event_id}", 'trento', 'ic.hdf')
        os.makedirs(output_path, exist_ok=True)
        event_file = os.path.join(output_path, "fs.dat")

        with h5py.File(initial_file, 'r') as event_database:
            names = list(event_database.keys())
            name = pick_trento_event(names)
            if len(names) > 1:
                warnings.warn(
                    f"{initial_file} holds {len(names)} events; free-streaming only "
                    f"{name}, the one the centrality estimator was taken from.")
            ic = np.array(event_database[name])

        # The grid TRENTo actually produced, not the configured x_max.
        nsteps = ic.shape[0]
        expected = math.ceil(2.0 * x_max / step)
        if nsteps != expected:
            raise ValueError(
                f"TRENTo grid in {initial_file} has {nsteps} cells per side, but "
                f"x_max={x_max}, step_x={step} imply {expected}: the IC was not "
                "produced with this config's grid.")
        grid_max = trento_grid_max(nsteps, step)
        if not math.isclose(grid_max, x_max, rel_tol=1e-12, abs_tol=1e-12):
            warnings.warn(
                f"step_x={step} does not divide 2*x_max={2 * x_max}: TRENTo widened "
                f"its grid to +-{grid_max} fm; free-streaming on that grid.")

        cols, (stepx, stepy, stepEta, xmin, ymin, etamin) = freestream_to_ccake(ic, grid_max, tau_fs)
        self.write_preeq(event_file, **cols, stepx=stepx, stepy=stepy, stepEta=stepEta,
                         xmin=xmin, ymin=ymin, etamin=etamin)

        print(f"Freestreaming completed for event {event_id}.")
        insert_preequilibrium(self.db_connection, event_id, None, self.config['global']['tau_hydro'], "freestreaming")
