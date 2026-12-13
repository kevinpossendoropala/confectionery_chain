"""T0: the config file the AMPTGenesis stage writes, for the options whose meaning or
default changed in AMPTGenesis (2026-07 to 2026-12)."""
import configparser
import os

import yaml

from conftest import REPO, deep_update
from specializations.amptgenesis_overlay import AmptGenesisOverlay
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'auau_19p6_ampt_full', 'config.yml')


def written_config(tmp_path, smearing=None, **parameters):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    overlay = cfg['input']['overlay']['parameters']
    if smearing is not None:
        overlay['smearing'] = smearing
    overlay.update(parameters)
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    stage = AmptGenesisOverlay(InputFile(str(path)).get_parameters(), db_connection=None)
    stage.validate(0)
    parser = configparser.ConfigParser()
    parser.read(stage.create_amptgenesis_config(0))
    return parser


def test_the_examples_keep_the_convention_of_their_calibration(tmp_path):
    smearing = written_config(tmp_path)['smearing']
    assert smearing['K'] == '1.44'
    assert smearing['milne_momentum'] == 'parton'


def test_unset_options_take_the_amptgenesis_defaults(tmp_path):
    cfg = written_config(tmp_path, smearing={'sigma_r': 1.0, 'sigma_eta': 1.0, 'K': 1.0})
    assert 'milne_momentum' not in cfg['smearing']
    assert 'eta_deposit_center' not in cfg['smearing']
    assert 'test_particles' not in cfg['input']
    assert 'debug_root' not in cfg['output']


def test_set_options_are_passed(tmp_path):
    cfg = written_config(tmp_path,
                         smearing={'K': 1.0, 'milne_momentum': 'grid', 'eta_deposit_center': 'rapidity'},
                         test_particles=4, debug_root=False)
    assert cfg['smearing']['milne_momentum'] == 'grid'
    assert cfg['smearing']['eta_deposit_center'] == 'rapidity'
    assert cfg['input']['test_particles'] == '4'
    assert cfg['output']['debug_root'] == 'false'


def test_the_scan_radius_is_the_one_used_before(tmp_path):
    # AMPTGenesis counts it in units of 2 sigma since 2026-12 (before: sigma, default 2)
    cfg = written_config(tmp_path)
    assert float(cfg['sample_radius']['xy']) == 1.0
    assert float(cfg['sample_radius']['eta']) == 1.0


def test_the_write_cutoff_follows_ccake_unless_set(tmp_path):
    assert float(written_config(tmp_path)['output']['energy_density_cutoff']) == 0.15
    (tmp_path / 'set').mkdir()
    cfg = written_config(tmp_path / 'set', energy_density_cutoff=0.02)
    assert float(cfg['output']['energy_density_cutoff']) == 0.02


def written_with_hydro(tmp_path, hydrodynamics, **parameters):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    deep_update(cfg['input']['hydrodynamics'], hydrodynamics)
    cfg['input']['overlay']['parameters'].update(parameters)
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    stage = AmptGenesisOverlay(InputFile(str(path)).get_parameters(), db_connection=None)
    stage.validate(0)
    parser = configparser.ConfigParser()
    parser.read(stage.create_amptgenesis_config(0))
    return parser


def test_the_write_cutoff_follows_the_ccake_cutoff(tmp_path):
    parser = written_with_hydro(tmp_path, {'parameters': {'energy_cutoff': 0.2}})
    assert float(parser['output']['energy_density_cutoff']) == 0.2


def test_with_the_wvt_glass_the_whole_source_is_written(tmp_path):
    # CCAKE makes the glass from the whole source and applies energy_cutoff afterwards
    parser = written_with_hydro(tmp_path, {'initial_conditions': {'wvt': {'enabled': True}}})
    assert float(parser['output']['energy_density_cutoff']) == 1e-6


def test_an_explicit_write_cutoff_is_kept_with_the_wvt_glass(tmp_path):
    parser = written_with_hydro(tmp_path, {'initial_conditions': {'wvt': {'enabled': True}}},
                                energy_density_cutoff=0.01)
    assert float(parser['output']['energy_density_cutoff']) == 0.01
