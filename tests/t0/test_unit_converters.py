"""T0: golden-file unit tests for the wrapper's pure format converters."""
import os

import pytest

from utils.jet_utils import (dijets_csv_to_ccake_jets, energy_to_gev,
                             write_sample_dijets_config)

HERE = os.path.dirname(os.path.abspath(__file__))
GOLD = os.path.join(HERE, 'golden')
REPO = os.path.dirname(os.path.dirname(HERE))


def _golden(name):
    with open(os.path.join(GOLD, name)) as f:
        return f.read()


def test_dijets_csv_to_ccake_jets(tmp_path):
    out = tmp_path / 'jets.dat'
    n = dijets_csv_to_ccake_jets(os.path.join(GOLD, 'dijets_sample.csv'), str(out))
    assert n == 2
    assert out.read_text() == _golden('jets_expected.dat')


def test_dijets_csv_rejects_empty(tmp_path):
    src = tmp_path / 'empty.csv'
    src.write_text('dijet_id,parton_idx,pid,mass,x_vtx,y_vtx,eta_s,tau,'
                   'p0,p1,p2,p3,pT,phi,y,eta\n')
    with pytest.raises(ValueError):
        dijets_csv_to_ccake_jets(str(src), str(tmp_path / 'out.dat'))


def test_write_sample_dijets_config(tmp_path):
    out = tmp_path / 'sample_dijets.conf'
    write_sample_dijets_config(
        str(out), ampt_dir='/event_0/ampt', vertex_source='binary',
        sqrts_gev=19.6, pt_min=4.0, pt_max=8.0, n_dijets=1,
        csv_file='/event_0/jets/dijets.csv', tau_hydro=1.0)
    assert out.read_text() == _golden('sample_dijets_expected.conf')


def test_energy_to_gev():
    assert energy_to_gev(5.36, 'TeV') == 5360.0
    assert energy_to_gev(200, 'GeV') == 200.0
    assert energy_to_gev(500, 'MeV') == 0.5
    with pytest.raises(ValueError):
        energy_to_gev(1.0, 'PeV')


def test_input_ampt_writer(tmp_path):
    """The 41-line positional input.ampt must be reproduced exactly."""
    from utils.input_file import InputFile
    from specializations.ampt_initial_condition import AmptInitialCondition

    cfg = InputFile(os.path.join(REPO, 'tests', 't1', 'configs', 'auau_tiny.yml')
                    ).get_parameters()
    cfg['global']['output'] = str(tmp_path)

    stage = AmptInitialCondition(cfg, None)
    stage.validate()
    path = stage.create_temp_config(0)
    with open(path) as f:
        assert f.read() == _golden('input_ampt_expected.dat')


# --- TRENTo -> CCAKE (direct path, no free streaming) ------------------------
# A 4x4 TRENTo grid, step 0.5, grid-max 1: cell centres at -0.75 ... 0.75.
# TRENTo stores TR_[iy][ix]: row r is y index r, column c is x index c.
_TR = [[1 + 4 * r + c for c in range(4)] for r in range(4)]
_CENTRES = [-0.75, -0.25, 0.25, 0.75]


def _trento_files(tmp_path):
    """The three layouts TRENTo's writers produce (models/trento/src/output.cxx)."""
    dense_header = ('# event 0\n# b     = 1.2\n# npart = 10\n# mult  = 5\n'
                    '# e2    = 0.1\n# e3    = 0.2\n# e4    = 0.3\n# e5    = 0.4\n')
    dense = dense_header + ''.join(' '.join(map(str, row)) + '\n' for row in _TR)
    # sparse: "<row (y) corner> <column (x) corner> value", corners from -nsteps*dxy/2 = -1
    sparse_body = ''.join(f"{-1 + 0.5 * r} {-1 + 0.5 * c} {_TR[r][c]}\n"
                          for r in range(4) for c in range(4))
    files = {'dense': (dense, False),
             'sparse_header': ('0 0.5 136 -1 -1\n' + sparse_body, True),
             'sparse_no_header': (sparse_body, True)}
    for name, (text, _) in files.items():
        (tmp_path / f'{name}.dat').write_text(text)
    return {name: (tmp_path / f'{name}.dat', sparse) for name, (_, sparse) in files.items()}


@pytest.mark.parametrize('layout', ['dense', 'sparse_header', 'sparse_no_header'])
def test_trento_convert_to_ccake_cell_centres(tmp_path, layout):
    import numpy as np
    from specializations.trento_initial_condition import TrentoInitialCondition

    src, sparse = _trento_files(tmp_path)[layout]
    out = tmp_path / f'{layout}_ccake.dat'
    cfg = {'global': {'grid': {'x_max': 1.0, 'step_x': 0.5}}}
    TrentoInitialCondition(cfg, None).convert_to_ccake(str(src), str(out), sparse)

    header, *rows = out.read_text().splitlines()
    h = header.lstrip('#').split()
    assert [float(v) for v in h[1:3]] == [0.5, 0.5]
    assert [float(v) for v in h[5:7]] == [-0.75, -0.75]      # first cell centre

    data = np.loadtxt(rows)
    assert data.shape == (16, 17)                             # no row dropped or added
    got = {(x, y): v for x, y, v in data[:, [0, 1, 3]]}
    # (x, y) = (column centre, row centre)
    want = {(_CENTRES[c], _CENTRES[r]): _TR[r][c] for r in range(4) for c in range(4)}
    assert got == want


def test_sparse_trento_file_round_trip(tmp_path):
    """read_sparse_trento_file returns TRENTo's TR_[iy][ix]; save writes it back as TRENTo does."""
    import numpy as np
    from specializations.trento_initial_condition import (read_sparse_trento_file,
                                                          save_sparse_trento_file)

    src, _ = _trento_files(tmp_path)['sparse_header']
    grid = read_sparse_trento_file(str(src))
    assert grid['n_steps'] == 4
    assert np.array_equal(grid['grid'], np.array(_TR, dtype=float))

    out = tmp_path / 'resaved.dat'
    save_sparse_trento_file(str(out), grid)
    body = lambda p: [tuple(map(float, l.split())) for l in p.read_text().splitlines()[1:]]
    assert body(out) == body(src)
