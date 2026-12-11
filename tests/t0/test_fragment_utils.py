"""T0: golden-file tests for the jet fragmentation helpers (no PYTHIA needed)."""
import os

import pytest

from utils.jet_utils import (load_smash_pdg_set, merge_jet_hadrons_into_particle_list,
                             read_jet_hadrons, write_fragment_jets_config)

HERE = os.path.dirname(os.path.abspath(__file__))
GOLD = os.path.join(HERE, 'golden')
REPO = os.path.dirname(os.path.dirname(HERE))
ALLOWED = {211, -211, 2212, -2212, 3122, -3122}


def _golden(name):
    with open(os.path.join(GOLD, name)) as f:
        return f.read()


def test_write_fragment_jets_config(tmp_path):
    out = tmp_path / 'fragment_jets.conf'
    write_fragment_jets_config(
        str(out), dijets_csv='/event_0/jets/dijets.csv',
        jet_final='/event_0/ccake/jet_final.dat',
        hadrons_file='/event_0/jets/jet_hadrons.dat', n_samples=4, seed=7,
        remnant_energy=1.0, stable_list='/smash/particles.txt',
        pythia_extra=['HadronLevel:mStringMin = 1.0'])
    assert out.read_text() == _golden('fragment_jets_expected.conf')


def test_load_smash_pdg_set():
    codes = load_smash_pdg_set(os.path.join(GOLD, 'smash_particles_small.txt'))
    # every listed code and its antiparticle; nothing from comments or names
    assert codes == {sign*c for c in (111, 211, 113, 213, 311, 321, 2212, 2112, 3122)
                     for sign in (1, -1)}


SMASH_PARTICLES = os.path.join(REPO, 'models', 'smash', 'input', 'particles.txt')


@pytest.mark.skipif(not os.path.exists(SMASH_PARTICLES),
                    reason="the smash submodule is not checked out")
def test_load_smash_pdg_set_of_the_smash_module():
    codes = load_smash_pdg_set(SMASH_PARTICLES)
    for code in (111, 211, -211, 2212, -2212, 311, -311, 3122):
        assert code in codes
    assert 21 not in codes


def test_read_jet_hadrons():
    n_samples, samples = read_jet_hadrons(os.path.join(GOLD, 'jet_hadrons_small.dat'))
    assert n_samples == 2
    assert sorted(samples) == [0, 1]
    assert samples[0][1]['pdg'] == 2212 and samples[0][1]['from_remnant'] == 1
    assert samples[1][0]['E'] == pytest.approx(20.0)


def test_merge_jet_hadrons(tmp_path):
    out = tmp_path / 'merged.dat'
    stats = merge_jet_hadrons_into_particle_list(
        os.path.join(GOLD, 'particle_list_small.dat'),
        os.path.join(GOLD, 'jet_hadrons_small.dat'), str(out), allowed_pdg=ALLOWED)
    assert out.read_text() == _golden('particle_list_with_jets_expected.dat')
    assert stats['blocks'] == 2
    assert stats['appended'] == 2
    assert stats['dropped_remnant'] == 1
    assert dict(stats['dropped_pdg']) == {9999999: 1}


def test_merge_handles_missing_trailing_newline(tmp_path):
    src = tmp_path / 'list.dat'
    src.write_text(_golden('particle_list_small.dat').rstrip('\n'))
    out = tmp_path / 'merged.dat'
    merge_jet_hadrons_into_particle_list(
        str(src), os.path.join(GOLD, 'jet_hadrons_small.dat'), str(out), allowed_pdg=ALLOWED)
    assert out.read_text() == _golden('particle_list_with_jets_expected.dat')


def test_merge_rejects_too_few_samples(tmp_path):
    src = tmp_path / 'list.dat'
    src.write_text(_golden('particle_list_small.dat') + '# event 2\n')
    with pytest.raises(ValueError):
        merge_jet_hadrons_into_particle_list(
            str(src), os.path.join(GOLD, 'jet_hadrons_small.dat'), str(tmp_path / 'out.dat'))
