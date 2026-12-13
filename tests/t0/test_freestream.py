"""T0: the freestreaming -> CCAKE handoff (fs.dat) is physically right.

TRENTo stores its profile as TR_[iy][ix] (a row is one y, a column one x; the
impact parameter lies along x). These tests free-stream an off-centre, tilted,
anisotropic Gaussian laid out that way and check what fs.dat would carry against
a direct evaluation of the free-streaming integral in TRENTo's frame, so any
index swap, transpose, sign error or grid stretch in the column mapping shows up.
"""
import math
import warnings

import numpy as np
import pytest

pytest.importorskip('scipy')

from specializations.freestreaming_preequilibrium import (  # noqa: E402
    Freestreaming, freestream_to_ccake, pick_trento_event, trento_grid_max)
from specializations.ccake_hydro import (  # noqa: E402
    apply_freestream_ic_overrides, reject_freestream_incompatible)
from stages.preequilibrium import Preequilibrium  # noqa: E402

N, GRID_MAX, TAU = 60, 8.0, 1.0

# CCAKE's read_ccake column order (models/CCAKE/src/BSQHydro.cpp, read_ccake)
CCAKE_COLUMNS = ['x', 'y', 'eta', 'e', 'rhoB', 'rhoS', 'rhoQ', 'ux', 'uy', 'ueta',
                 'bulk', 'pixx', 'pixy', 'pixeta', 'piyy', 'piyeta', 'pietaeta']


def profile(x, y):
    """Off-centre, anisotropic, tilted Gaussian (no x<->y or reflection symmetry)."""
    dx, dy = x - 1.3, y + 0.7
    return 10.0 * np.exp(-0.5 * (dx * dx / 1.2**2 + dy * dy / 2.2**2 + 0.5 * dx * dy))


def centres(n=N, grid_max=GRID_MAX):
    return np.linspace(-grid_max * (1 - 1 / n), grid_max * (1 - 1 / n), n)


@pytest.fixture(scope='module')
def streamed():
    xy = centres()
    X, Y = np.meshgrid(xy, xy)                       # TRENTo layout: [iy][ix]
    cols, header = freestream_to_ccake(profile(X, Y), GRID_MAX, TAU)
    return {k: v.reshape(N, N) for k, v in cols.items()}, header, xy


def bruteforce_T(x, y, nphi=4000):
    """T^{mu nu}, mu in (tau, x, y), of boost-invariant massless free streaming."""
    phi = np.linspace(0, 2 * np.pi, nphi, endpoint=False)
    n = np.array([np.ones_like(phi), np.cos(phi), np.sin(phi)])
    f = profile(x - TAU * n[1], y - TAU * n[2]) / TAU
    return np.einsum('ap,bp,p->ab', n, n, f) / nphi


def reconstruct_T(c, i, j):
    """T^{mu nu} = e u u - (e/3) Delta + pi from one fs.dat row, filling pi^{tau mu}
    from transversality as CCAKE does."""
    ux, uy, e = c['ux'][i, j], c['uy'][i, j], c['e'][i, j]
    u = np.array([math.sqrt(1 + ux * ux + uy * uy), ux, uy])
    pi = np.zeros((3, 3))
    pi[1, 1], pi[1, 2], pi[2, 2] = c['pixx'][i, j], c['pixy'][i, j], c['piyy'][i, j]
    pi[2, 1] = pi[1, 2]
    for k in (1, 2):
        pi[0, k] = pi[k, 0] = (pi[k, 1] * u[1] + pi[k, 2] * u[2]) / u[0]
    pi[0, 0] = (pi[0, 1] * u[1] + pi[0, 2] * u[2]) / u[0]
    g = np.diag([1.0, -1.0, -1.0])
    return e * np.outer(u, u) - e / 3 * (g - np.outer(u, u)) + pi


@pytest.mark.parametrize('di,dj', [(8, -5), (-10, 12), (15, 3), (-4, -14), (0, 0)])
def test_fs_columns_reproduce_free_streaming(streamed, di, dj):
    c, _, _ = streamed
    i, j = N // 2 + di, N // 2 + dj
    T_exact = bruteforce_T(c['x'][i, j], c['y'][i, j])   # at the position fs.dat states
    T_fs = reconstruct_T(c, i, j)
    assert np.abs(T_fs - T_exact).max() / T_exact[0, 0] < 5e-4, (T_fs, T_exact)


def test_positions_are_cell_centres(streamed):
    c, (stepx, stepy, stepEta, xmin, ymin, etamin), xy = streamed
    # TRENTo's layout is kept: x runs along array axis 1, y along axis 0
    assert np.allclose(c['x'][0, :], xy) and np.allclose(c['x'][:, 0], xy[0])
    assert np.allclose(c['y'][:, 0], xy) and np.allclose(c['y'][0, :], xy[0])
    assert stepx == pytest.approx(2 * GRID_MAX / N) == stepy
    assert np.diff(xy) == pytest.approx(stepx)
    assert xmin == pytest.approx(xy[0]) and ymin == pytest.approx(xy[0])


def test_pietaeta_traceless_and_matches_ccake(streamed):
    c, _, _ = streamed
    m = c['e'] > 1e-3 * c['e'].max()
    # boost-invariant free streaming has no longitudinal pressure: tau^2 pi^etaeta = -e/3
    assert np.allclose(TAU**2 * c['pietaeta'][m], -c['e'][m] / 3, rtol=1e-8)
    # CCAKE rebuilds pi^{tau tau} and pi^{etaeta} from the five evolved components
    # (models/CCAKE/src/eom_default.cpp, reset_pi_tensor); it must land on ours.
    ux, uy = c['ux'], c['uy']
    gamma2 = 1 + ux**2 + uy**2
    pi00 = (ux**2 * c['pixx'] + uy**2 * c['piyy'] + 2 * ux * uy * c['pixy']) / gamma2
    pi33 = (pi00 - c['pixx'] - c['piyy']) / TAU**2
    assert np.allclose(pi33[m], c['pietaeta'][m], rtol=1e-8)


def test_fs_dat_matches_read_ccake_columns(tmp_path, streamed):
    c, header, _ = streamed
    path = tmp_path / 'fs.dat'
    cols = {k: np.array([float(n + 1)]) for n, k in enumerate(CCAKE_COLUMNS)}
    stepx, stepy, stepEta, xmin, ymin, etamin = header
    Preequilibrium.write_preeq(None, str(path), **cols, stepx=stepx, stepy=stepy,
                               stepEta=stepEta, xmin=xmin, ymin=ymin, etamin=etamin)
    head, row = path.read_text().splitlines()
    # read_ccake: iss.ignore(256,'#') >> ignore >> stepX >> stepY >> stepEta >> ignore >> xmin >> ymin >> etamin
    h = [float(v) for v in head.lstrip('#').split()]
    assert h[1:4] == pytest.approx([stepx, stepy, stepEta])
    assert h[5:8] == pytest.approx([xmin, ymin, etamin])
    assert dict(zip(CCAKE_COLUMNS, map(float, row.split()))) == {
        k: float(n + 1) for n, k in enumerate(CCAKE_COLUMNS)}


def test_trento_grid_helpers():
    assert trento_grid_max(120, 0.2) == pytest.approx(12.0)
    assert trento_grid_max(94, 0.3) == pytest.approx(14.1)   # ceil(28/0.3) = 94
    assert pick_trento_event(['event_1', 'event_10', 'event_0']) == 'event_0'
    with pytest.raises(RuntimeError):
        pick_trento_event([])


def _hydro_cfg(diffusion=False, bulk_from_trace=False, input_initial_shear=False):
    return {
        'type': 'CCAKE',
        'initial_conditions': {'file': 'default', 'input_as_entropy': True},
        'hydro': {'viscous_parameters': {
            'shear': {'input_initial_shear': input_initial_shear},
            'bulk': {'bulk_from_trace': bulk_from_trace},
            'diffusion': {'input_initial_diffusion': diffusion},
        }},
    }


def test_ccake_overrides_for_freestream():
    cfg = _hydro_cfg()
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        apply_freestream_ic_overrides(cfg)
    assert cfg['initial_conditions']['input_as_entropy'] is False
    assert cfg['hydro']['viscous_parameters']['shear']['input_initial_shear'] is True

    bare = {'initial_conditions': None, 'hydro': None}   # bare YAML keys
    apply_freestream_ic_overrides(bare)
    assert bare['hydro']['viscous_parameters']['shear']['input_initial_shear'] is True


@pytest.mark.parametrize('kw', [{'diffusion': True}, {'bulk_from_trace': True}])
def test_ccake_rejects_options_fs_cannot_feed(kw):
    with pytest.raises(ValueError):
        reject_freestream_incompatible(_hydro_cfg(**kw))
    with pytest.raises(ValueError):
        apply_freestream_ic_overrides(_hydro_cfg(**kw))
    # ... and the freestreaming stage refuses before it runs
    config = {'input': {'preequilibrium': {'type': 'freestreaming'},
                        'hydrodynamics': _hydro_cfg(**kw)}}
    with pytest.raises(ValueError):
        Freestreaming(config, None).validate(0)


def test_run_uses_trento_grid_and_first_event(tmp_path):
    """run(): grid half-width from TRENTo's actual grid (step not dividing 2*x_max),
    and event_0 only when ic.hdf holds several events."""
    h5py = pytest.importorskip('h5py')
    from utils.db import initialize_database

    x_max, step, tau = 4.0, 0.3, 0.5
    n = math.ceil(2 * x_max / step)                   # 27 -> TRENTo grid-max 4.05
    xy = (np.arange(n) + 0.5) * step - 0.5 * n * step
    X, Y = np.meshgrid(xy, xy)                        # TRENTo layout: [iy][ix]
    out = tmp_path / 'out'
    (out / 'event_0' / 'trento').mkdir(parents=True)
    (out / 'event_0' / 'configs').mkdir(parents=True)
    with h5py.File(out / 'event_0' / 'trento' / 'ic.hdf', 'w') as f:
        f['event_1'] = np.exp(-0.5 * ((X + 1) ** 2 + Y ** 2))
        f['event_0'] = np.exp(-0.5 * ((X - 1) ** 2 / 0.5 + Y ** 2))

    config = {'global': {'output': str(out), 'tau_hydro': tau,
                         'grid': {'x_max': x_max, 'step_x': step}},
              'input': {'preequilibrium': {'type': 'freestreaming'}}}
    stage = Freestreaming(config, initialize_database(str(tmp_path / 'run.db')))
    with pytest.warns(UserWarning) as record:
        stage.run(0)
    messages = ' '.join(str(w.message) for w in record)
    assert '2 events' in messages and 'widened' in messages

    data = np.loadtxt(out / 'event_0' / 'freestream' / 'fs.dat', comments='#')
    assert data.shape == (n * n, 17)
    assert np.unique(data[:, 0]) == pytest.approx(xy)   # real TRENTo cell centres
    header = (out / 'event_0' / 'freestream' / 'fs.dat').read_text().splitlines()[0]
    assert float(header.split()[1]) == pytest.approx(step)
    # event_0 is centred at (x, y) = (+1, 0) (event_1 at x = -1)
    e = data[:, 3]
    assert 0.5 < data[np.argmax(e), 0] < 1.5 and abs(data[np.argmax(e), 1]) < 0.2
