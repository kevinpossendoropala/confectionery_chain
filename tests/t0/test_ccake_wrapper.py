"""T0: the config file the CCAKE stage writes. The wrapper lists the keys it always writes;
every other key of the schema that the user sets is passed on as well."""
import os

import yaml

from conftest import REPO, deep_update
from specializations.ccake_hydro import CCAKEHydro
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'pbpb_5p02_trento_ccake', 'config.yml')


def stage_for(tmp_path, hydrodynamics=None, config=EXAMPLE):
    with open(config) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    deep_update(cfg['input']['hydrodynamics'], hydrodynamics or {})
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    return CCAKEHydro(InputFile(str(path)).get_parameters(), db_connection=None)


def written_config(tmp_path, hydrodynamics=None, config=EXAMPLE, validate=False):
    stage = stage_for(tmp_path, hydrodynamics, config)
    if validate:
        stage.validate(0)
    stage.create_temp_config(0)
    with open(tmp_path / 'out' / 'event_0' / 'configs' / 'ccake.yaml') as f:
        return yaml.safe_load(f)


def test_keys_the_wrapper_does_not_list_reach_ccake(tmp_path):
    cfg = written_config(tmp_path, {
        'initial_conditions': {'freezein': {'max_iter': 40, 'tol': 1e-9}},
        'particlization': {'criterion': 'energy'},
        'hydro': {'viscous_parameters': {'diffusion': {'C_B': 0.4}},
                  'source': {'min_coverage': 0.5}},
    })
    assert cfg['initial_conditions']['freezein'] == {'max_iter': 40, 'tol': 1e-9}
    assert cfg['particlization']['criterion'] == 'energy'
    assert cfg['hydro']['viscous_parameters']['diffusion']['C_B'] == 0.4
    assert cfg['hydro']['source']['min_coverage'] == 0.5


def test_unset_keys_are_left_to_ccake(tmp_path):
    cfg = written_config(tmp_path)
    assert 'freezein' not in cfg['initial_conditions']
    assert 'criterion' not in cfg['particlization']


def test_chain_only_keys_stay_in_the_chain(tmp_path):
    cfg = written_config(tmp_path, {'jets_sampling': {'enabled': False},
                                    'particlization': {'type': 'fixed_T'}})
    assert 'type' not in cfg
    assert 'jets_sampling' not in cfg
    assert 'keep_result' not in cfg['parameters']
    assert 'type' not in cfg['particlization']


def test_keys_the_schema_does_not_declare_are_not_passed(tmp_path):
    cfg = written_config(tmp_path, {'hydro': {'source': {'not_a_ccake_key': 1}}})
    assert 'not_a_ccake_key' not in cfg['hydro']['source']


def test_critical_scaling_enabled_reaches_ccake(tmp_path):
    # The wrapper wrote critical_scaling_enabled from the old key only, so setting the key
    # CCAKE reads had no effect (it was written as false).
    bulk = written_config(tmp_path, {'hydro': {'viscous_parameters': {
        'bulk': {'critical_scaling_enabled': True}}}})['hydro']['viscous_parameters']['bulk']
    assert bulk['critical_scaling_enabled'] is True
    assert 'critical_scaling_bulk' not in bulk


def test_a_config_without_particlization_type_is_accepted(tmp_path):
    cfg = written_config(tmp_path)
    assert set(cfg['particlization']) == {'enabled', 'T'}


def test_relative_paths_of_the_keys_passed_on(tmp_path):
    cfg = written_config(tmp_path, {
        'initial_conditions': {'freezein': {'input_file': 'fi/event.dat'}},
        'hydro': {'viscous_parameters': {'diffusion': {'sigmaB_table_path': '/abs/sigma.dat'}}},
    })
    ic = cfg['initial_conditions']
    assert ic['freezein']['input_file'] == os.path.join(REPO, 'fi', 'event.dat')
    assert cfg['hydro']['viscous_parameters']['diffusion']['sigmaB_table_path'] == '/abs/sigma.dat'
