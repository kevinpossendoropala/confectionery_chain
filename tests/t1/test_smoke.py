"""T1: tiny-grid smoke runs — every stage of each representative chain must
run and produce its declared outputs. Minutes per chain; requires built
modules (skipped otherwise)."""
import os

import numpy as np
import pytest

from conftest import require_built, resolve_config, run_chain_event

HERE = os.path.dirname(os.path.abspath(__file__))

# config -> (modules that must be built, files expected under the output dir)
SMOKE = {
    'auau_tiny.yml': (
        ['ampt', 'amptgenesis', 'ccake', 'bqssampler', 'smash', 'qvector_writter'],
        ['event_0/ampt/ampt.dat',
         'event_0/ampt/binary-collisions.dat',
         'event_0/amptgenesis/ccake_ic.dat',
         'event_0/ccake/freeze_out.dat',
         'q_0.root'],
    ),
    'jets_tiny.yml': (
        ['ampt', 'amptgenesis', 'ccake', 'bqssampler', 'smash',
         'qvector_writter', 'sample_dijets', 'fragment_jets'],
        ['event_0/jets/dijets.csv',
         'event_0/jets/jets.dat',
         'event_0/ccake/freeze_out.dat',
         'event_0/ccake/jet_final.dat',
         'event_0/jets/jet_hadrons.dat',
         'q_0.root'],
    ),
    'pbpb_tiny.yml': (
        ['trento', 'iccing', 'ccake', 'bqssampler', 'smash', 'qvector_writter'],
        ['event_0/trento/ccake_ic.dat',
         'event_0/iccing/densities0.dat',
         'event_0/ccake/freeze_out.dat',
         'q_0.root'],
    ),
    'wvt_tiny.yml': (
        ['ampt', 'amptgenesis', 'ccake', 'bqssampler', 'smash', 'qvector_writter'],
        ['event_0/amptgenesis/ccake_ic.dat',
         'event_0/ccake/wvt_glass.dat',
         'event_0/ccake/freeze_out.dat',
         'q_0.root'],
    ),
    'trento_fs_tiny.yml': (
        ['trento', 'ccake'],
        ['event_0/trento/ic.hdf',
         'event_0/freestream/fs.dat',
         'event_0/ccake/system_state_0.dat'],
    ),
}

HBARC = 0.1973269804   # GeV fm, CCAKE's hbarc_GeVfm (include/constants.h)


def check_freestream_handoff(output_dir):
    """CCAKE's t0 state must carry exactly the flow and shear fs.dat handed it.

    system_state_0.dat is written after CCAKE has read fs.dat, rebuilt
    pi^{tau mu} and pi^{eta eta} from the five evolved components
    (reset_pi_tensor) and before the first step. Columns (output.cpp,
    print_system_state_to_txt): 2,3 x y; 10 e [GeV/fm^3]; 25 shv11; 26 shv22;
    29 shv12; 32 shv33 [shear in CCAKE's fm^-4 units]; 33,34 u^x u^y.
    """
    fs = np.loadtxt(os.path.join(output_dir, 'event_0', 'freestream', 'fs.dat'), comments='#')
    cc = np.loadtxt(os.path.join(output_dir, 'event_0', 'ccake', 'system_state_0.dat'),
                    skiprows=1, usecols=(2, 3, 10, 25, 26, 29, 32, 33, 34))

    def key(x, y):
        return (int(round(x * 1e4)), int(round(y * 1e4)))

    fs_row = {key(x, y): i for i, (x, y) in enumerate(fs[:, :2])}
    idx = np.array([fs_row.get(key(x, y), -1) for x, y in cc[:, :2]])
    assert (idx >= 0).all(), "CCAKE has particles at positions fs.dat does not"
    assert len(idx) > 1000, f"only {len(idx)} particles above the energy cutoff"
    f = fs[idx]

    pairs = {           # name: (CCAKE value, fs.dat value), both in GeV/fm^3 (eta: /fm^2)
        'u^x':        (cc[:, 7], f[:, 7]),
        'u^y':        (cc[:, 8], f[:, 8]),
        'pi^xx':      (cc[:, 3] * HBARC, f[:, 11]),
        'pi^yy':      (cc[:, 4] * HBARC, f[:, 14]),
        'pi^xy':      (cc[:, 5] * HBARC, f[:, 12]),
        'pi^etaeta':  (cc[:, 6] * HBARC, f[:, 16]),
    }
    for name, (got, want) in pairs.items():
        scale = np.abs(want).max()
        assert scale > 0, f"{name} is identically zero in fs.dat"
        assert np.allclose(got, want, rtol=1e-5, atol=1e-5 * scale), (
            f"{name}: CCAKE t0 differs from fs.dat by up to "
            f"{np.abs(got - want).max() / scale:.2e} of its max")


@pytest.mark.parametrize('config_name', sorted(SMOKE), ids=lambda c: c.replace('.yml', ''))
def test_smoke_chain(config_name, tmp_path):
    modules, expected = SMOKE[config_name]
    require_built(*modules)

    config_path, output_dir = resolve_config(
        os.path.join(HERE, 'configs', config_name), tmp_path)
    proc, log_path = run_chain_event(config_path, tmp_path)

    assert proc.returncode == 0, (
        f"chain failed (rc={proc.returncode}); tail of {log_path}:\n"
        + ''.join(open(log_path).readlines()[-40:]))

    missing = [f for f in expected
               if not os.path.exists(os.path.join(output_dir, f))]
    assert not missing, f"missing stage outputs: {missing} (log: {log_path})"

    if config_name == 'trento_fs_tiny.yml':
        check_freestream_handoff(output_dir)

    if config_name == 'jets_tiny.yml':
        jets_file = os.path.join(output_dir, 'event_0', 'jets', 'jets.dat')
        rows = [l for l in open(jets_file) if l.strip() and not l.startswith('#')]
        assert len(rows) == 2, "one sampled dijet must yield exactly two partons"
        assert all(len(r.split()) == 7 for r in rows), "jets.dat must carry the pid column"

        final_file = os.path.join(output_dir, 'event_0', 'ccake', 'jet_final.dat')
        finals = [l.split() for l in open(final_file) if l.strip() and not l.startswith('#')]
        assert len(finals) == 2 and all(len(f) == 16 for f in finals), \
            "CCAKE must write one 16-column jet_final row per parton"

        hadrons_file = os.path.join(output_dir, 'event_0', 'jets', 'jet_hadrons.dat')
        assert '# n_samples = 2' in open(hadrons_file).read(), \
            "one fragmentation per BQSSampler sample when merging into SMASH"
        assert 'jet hadrons into 2 SMASH events' in open(log_path).read(), \
            "the SMASH stage must merge the jet hadrons into its input list"
