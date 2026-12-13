"""T1: every reader of TRENTo output puts the medium in TRENTo's own frame.

TRENTo stores its grid as TR_[iy][ix] and offsets the nuclei by +-b/2 along x.
Its binary-collision list (ncoll_list0.dat) carries plain physical (x, y), so it
fixes the frame independently of any grid layout. At b = 10 fm the overlap almond
is narrow along x; each reader must produce a medium that is narrow along x too and
sits on the collision points, not on their mirror image (x <-> y):

  - direct TRENTo -> CCAKE: convert_to_ccake on the sparse and on the dense text output
  - freestreaming: freestream_to_ccake on the HDF5 output
  - ICCING: densities0.dat from a TRENTo -> ICCING chain
"""
import os
import subprocess

import numpy as np
import pytest

from conftest import REPO, MODULE_EXE, require_built, resolve_config, run_chain_event

HERE = os.path.dirname(os.path.abspath(__file__))
B, GRID_MAX, STEP = 10.0, 10.0, 0.2


def assert_in_trento_frame(x, y, w, collisions, what):
    """The weight w on (x, y) is oriented like, and sits on, the collision points."""
    from scipy.spatial import cKDTree

    w = np.clip(w, 0, None)
    xc, yc = np.average(x, weights=w), np.average(y, weights=w)
    sx2 = np.average((x - xc) ** 2, weights=w)
    sy2 = np.average((y - yc) ** 2, weights=w)
    px, py = collisions[:, 0], collisions[:, 1]
    assert px.var() < py.var(), "TRENTo's collision points must be narrow along x (b along x)"
    assert sx2 < 0.8 * sy2, (
        f"{what}: medium is not narrow along x (<dx^2> = {sx2:.2f}, <dy^2> = {sy2:.2f}); "
        "the reader swapped x and y")

    tree = cKDTree(np.column_stack([x, y]))
    on = w[tree.query(collisions)[1]].mean()
    mirrored = w[tree.query(collisions[:, ::-1])[1]].mean()
    assert on > 1.2 * mirrored, (
        f"{what}: density at the collision points {on:.3g} vs at their x<->y mirror "
        f"{mirrored:.3g}")


def run_trento(workdir, kind):
    """One fixed-seed TRENTo event: kind = 'sparse' | 'dense' | 'hdf'."""
    out = os.path.join(workdir, kind if kind != 'hdf' else 'ic.hdf')
    conf = os.path.join(workdir, f'{kind}.conf')
    with open(conf, 'w') as f:
        f.write('\n'.join([
            'projectile = Pb', 'projectile = Pb', 'number-events = 1',
            'random-seed = 20261210', 'quiet = true', 'ncoll = true',
            'nucleon-width = 0.5', 'constit-width = 0.5', 'cross-section = 7.0',
            'normalization = 1.0', 'centrality-min = -1', 'centrality-max = -10',
            f'b-min = {B}', f'b-max = {B}', f'grid-max = {GRID_MAX}', f'grid-step = {STEP}',
            f'output = {out}',
            f"sparse-output = {'true' if kind == 'sparse' else 'false'}",
            f"output-format = {'false' if kind == 'hdf' else 'true'}",
            f"entropy-dict-dir = {os.path.join(REPO, 'misc', 'PbPb_5020_sigma0d30_3M.dat')}",
        ]) + '\n')
    exe = os.path.join(REPO, MODULE_EXE['trento'])
    proc = subprocess.run([exe, '-c', conf], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    return out


@pytest.fixture(scope='module')
def trento_runs(tmp_path_factory):
    require_built('trento')
    work = str(tmp_path_factory.mktemp('trento_frame'))
    return {kind: run_trento(work, kind) for kind in ('sparse', 'dense', 'hdf')}, work


def _ncoll(directory):
    from specializations.trento_initial_condition import read_ncoll_list_file
    return read_ncoll_list_file(os.path.join(directory, 'ncoll_list0.dat'))


def _converted(path, sparse, work):
    from specializations.trento_initial_condition import TrentoInitialCondition
    out = os.path.join(work, os.path.basename(os.path.dirname(path)) + '_ccake.dat')
    cfg = {'global': {'grid': {'x_max': GRID_MAX, 'step_x': STEP}}}
    TrentoInitialCondition(cfg, None).convert_to_ccake(path, out, sparse)
    return np.loadtxt(out, comments='#')


def test_direct_trento_to_ccake_frame(trento_runs):
    runs, work = trento_runs
    sparse = _converted(os.path.join(runs['sparse'], 'ic0.dat'), True, work)
    dense = _converted(os.path.join(runs['dense'], '0.dat'), False, work)

    # both text formats give the same cells at the same (x, y)
    d = {(round(x, 6), round(y, 6)): v for x, y, v in dense[:, [0, 1, 3]]}
    assert all(np.isclose(d[(round(x, 6), round(y, 6))], v, rtol=1e-5)
               for x, y, v in sparse[:, [0, 1, 3]])

    for name, data in (('sparse', sparse), ('dense', dense)):
        assert_in_trento_frame(data[:, 0], data[:, 1], data[:, 3],
                               _ncoll(runs[name]), f"convert_to_ccake ({name})")


def test_freestream_frame(trento_runs):
    import h5py
    from specializations.freestreaming_preequilibrium import (
        freestream_to_ccake, trento_grid_max)

    runs, work = trento_runs
    with h5py.File(runs['hdf'], 'r') as f:
        ic = np.array(f['event_0'])
    # TRENTo writes no ncoll_list next to an HDF5 output; the same-seed text run is
    # the same event (its dense grid is this array), so use its collision list.
    assert np.allclose(ic, np.loadtxt(os.path.join(runs['dense'], '0.dat'), comments='#'))
    collisions = _ncoll(runs['dense'])
    cols, _ = freestream_to_ccake(ic, trento_grid_max(ic.shape[0], STEP), 0.6)
    assert_in_trento_frame(cols['x'], cols['y'], cols['e'], collisions, "freestreaming")

    # the flow points away from the centre along each axis it is labelled with
    m = cols['e'] > 1e-2 * cols['e'].max()
    assert np.corrcoef(cols['x'][m], cols['ux'][m])[0, 1] > 0.5
    assert np.corrcoef(cols['y'][m], cols['uy'][m])[0, 1] > 0.5


def test_iccing_frame(tmp_path):
    require_built('trento', 'iccing')
    config_path, output_dir = resolve_config(
        os.path.join(HERE, 'configs', 'trento_iccing_frame.yml'), tmp_path)
    proc, log_path = run_chain_event(config_path, tmp_path)
    assert proc.returncode == 0, ''.join(open(log_path).readlines()[-40:])

    event = os.path.join(output_dir, 'event_0')
    dens = np.loadtxt(os.path.join(event, 'iccing', 'densities0.dat'), skiprows=1)
    assert_in_trento_frame(dens[:, 0], dens[:, 1], dens[:, 2],
                           _ncoll(os.path.join(event, 'trento')), "ICCING")
