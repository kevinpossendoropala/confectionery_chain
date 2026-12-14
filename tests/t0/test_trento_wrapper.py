"""T0: the TRENTo stage's checks of centrality and the config file it writes for TRENTo."""
import os

import pytest
import yaml

from conftest import REPO, deep_update
from specializations.trento_initial_condition import (SHIPPED_ENTROPY_DICT, TrentoInitialCondition,
                                                      ensure_trento_data_home)
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'pbpb_5p02_trento_ccake', 'config.yml')


def trento_stage(tmp_path, **overrides):
    """The TRENTo stage of the pbpb_5p02_trento_ccake example, with overrides applied."""
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    deep_update(cfg, overrides)
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    return TrentoInitialCondition(InputFile(str(path)).get_parameters(), db_connection=None)


def centrality(cmin, cmax, **extra):
    return {'input': {'initial_conditions': {'parameters': {
        'centrality-min': cmin, 'centrality-max': cmax, **extra}}}}


def written_config(stage, event_id=0):
    with open(stage.create_temp_config(seed=1, event_id=event_id)) as f:
        return dict(line.rstrip('\n').split(' = ', 1) for line in f if ' = ' in line)


def test_minimum_bias_needs_no_dictionary(tmp_path):
    stage = trento_stage(tmp_path, **centrality(-1, -10))
    stage.validate()
    params = stage.config['input']['initial_conditions']['parameters']
    assert (params['centrality-min'], params['centrality-max']) == (-1, -10)
    assert params['entropy-dict-dir'] == 'default'


@pytest.mark.parametrize('cmin, cmax', [(0.0, 5.0), (10, 20), (0, -10)])
def test_a_centrality_class_without_a_dictionary_stops(tmp_path, cmin, cmax):
    # until 2026-12 the class was silently replaced by minimum bias
    stage = trento_stage(tmp_path, **centrality(cmin, cmax))
    with pytest.raises(ValueError, match='needs an entropy dictionary'):
        stage.validate()


def test_a_relative_dictionary_is_taken_from_basedir(tmp_path):
    stage = trento_stage(tmp_path, **centrality(0.0, 5.0, **{'entropy-dict-dir': SHIPPED_ENTROPY_DICT}))
    stage.validate()
    params = stage.config['input']['initial_conditions']['parameters']
    assert (params['centrality-min'], params['centrality-max']) == (0.0, 5.0)
    assert written_config(stage)['entropy-dict-dir'] == os.path.join(REPO, SHIPPED_ENTROPY_DICT)


def test_a_missing_dictionary_stops(tmp_path):
    stage = trento_stage(tmp_path, **centrality(0.0, 5.0, **{'entropy-dict-dir': 'misc/no_such_file.dat'}))
    with pytest.raises(ValueError, match='is not a file'):
        stage.validate()


def test_output_is_relative_to_the_event_directory(tmp_path):
    # TRENTo writes no text files for an output path containing ".h"
    stage = trento_stage(tmp_path, **{'global': {'output': str(tmp_path / 'runs.hydro')}})
    written = written_config(stage)
    assert written['output'] == 'trento'
    assert written['output-format'] == 'false'
    assert (tmp_path / 'runs.hydro' / 'event_0' / 'trento').is_dir()


def test_freestreaming_reads_the_hdf5_file(tmp_path):
    stage = trento_stage(tmp_path, **{'input': {'preequilibrium': {'type': 'freestreaming'}}})
    assert written_config(stage)['output'] == os.path.join('trento', 'ic.hdf')


def test_trento_data_home_is_made_under_home(tmp_path, monkeypatch):
    """Known issue #6: without XDG_DATA_HOME, TRENTo needs ~/.local/share to exist."""
    monkeypatch.delenv('XDG_DATA_HOME', raising=False)
    monkeypatch.setenv('HOME', str(tmp_path))
    assert ensure_trento_data_home() == str(tmp_path / '.local' / 'share')
    assert (tmp_path / '.local' / 'share').is_dir()


def test_trento_data_home_follows_xdg_data_home(tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'a' / 'b'))
    assert ensure_trento_data_home() == str(tmp_path / 'a' / 'b')
    assert (tmp_path / 'a' / 'b').is_dir()
    ensure_trento_data_home()  # a second call finds it there
