"""T0: the config file the BQSSampler stage writes holds only keys BQSSampler reads.

BQSSampler ignores a key it does not know, so a key it stopped reading (the in-sampler
QvdW parameters, chemical_potentials) would be dropped without a word.
"""
import os

import pytest
import yaml

from conftest import REPO, deep_update
from specializations.BQSSampler_particlization import BQSSamplerParticlization
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'pbpb_5p02_trento_ccake', 'config.yml')

# every key BQSSampler (51a2d77) reads: Settings::get_* and has_key in src/ and include/
BQSSAMPLER_KEYS = {
    'conservation_target', 'coordinate_system', 'delta_f_bulk', 'delta_f_bulk_form',
    'delta_f_charges', 'delta_f_diffusion', 'delta_f_shear', 'dimension', 'eos_column',
    'force_temperature', 'hrg_model', 'input_file', 'mode', 'negative_output_file',
    'normalize_deltaf', 'output_file', 'position_smearing', 'qvdw_inverse_ne', 'qvdw_inverse_nn',
    'qvdw_match_tmu', 'qvdw_outside_policy', 'qvdw_table', 'sample_negative', 'samples',
    'sampling_method', 'seed', 'skip_negative_udsigma', 'tables_path', 'temperature', 'use_mub',
    'use_muq', 'use_mus', 'y_max',
}


def bqs_stage(tmp_path, **parameters):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO},
                      'input': {'particlization': {'parameters': parameters}}})
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    return BQSSamplerParticlization(InputFile(str(path)).get_parameters(), db_connection=None)


def written_config(stage, tmp_path):
    stage.validate(0)
    tmpdir = tmp_path / 'run'
    tmpdir.mkdir()
    with open(stage.create_temp_config(seed=5, event_id=0, tmpdir=str(tmpdir))) as f:
        pairs = [line.split(None, 1) for line in f if line.strip() and not line.startswith('#')]
    return {key: value.strip() for key, value in pairs}


def test_only_keys_bqssampler_reads(tmp_path):
    written = written_config(bqs_stage(tmp_path), tmp_path)
    assert set(written) <= BQSSAMPLER_KEYS, set(written) - BQSSAMPLER_KEYS
    assert 'hrg_model' not in written          # ideal: nothing written, as before
    assert 'sample_negative' not in written    # unset: BQSSampler's default


def test_the_qvdw_gas_needs_its_table(tmp_path):
    with pytest.raises(ValueError, match='needs qvdw_table'):
        bqs_stage(tmp_path, hrg_model='qvdw').validate(0)
    with pytest.raises(ValueError, match='is not a file'):
        bqs_stage(tmp_path, hrg_model='qvdw', qvdw_table=str(tmp_path / 'none.dat')).validate(0)


def test_the_qvdw_gas_reads_the_table(tmp_path):
    table = tmp_path / 'qvdw_hrg_default.dat'
    table.write_text('# table\n')
    written = written_config(bqs_stage(tmp_path, hrg_model='qvdw', qvdw_table=str(table),
                                       qvdw_outside_policy='hydro'), tmp_path)
    assert set(written) <= BQSSAMPLER_KEYS, set(written) - BQSSAMPLER_KEYS
    assert written['hrg_model'] == 'qvdw'
    assert written['qvdw_table'] == str(table)
    assert written['qvdw_outside_policy'] == 'hydro'


def test_negative_contributions_go_beside_the_output(tmp_path):
    written = written_config(bqs_stage(tmp_path, sample_negative=True), tmp_path)
    assert written['sample_negative'] == 'true'
    assert written['negative_output_file'] == os.path.join(
        os.path.dirname(written['output_file']), 'negative_particle_list.dat')
