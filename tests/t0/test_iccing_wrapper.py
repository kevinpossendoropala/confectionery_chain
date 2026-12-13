"""T0: the config file the ICCING stage writes, read back with ICCING's own rules.

ICCING (since its modernisation) stops at an unknown name, a value of the wrong type or a
value it does not accept, so the file must hold exactly what it reads.
"""
import os

import pytest
import yaml

from conftest import REPO, deep_update
from specializations.ICCING_overlay import ICCINGOverlay, iccing_token
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'pbpb_5p02_trento_iccing', 'config.yml')


def split_config_line(line):
    """ICCING's SplitConfigLine: whitespace-separated tokens, "..." for one token, # comments."""
    tokens, i = [], 0
    while True:
        while i < len(line) and line[i].isspace():
            i += 1
        if i == len(line) or line[i] == '#':
            return tokens
        if line[i] == '"':
            close = line.index('"', i + 1)
            tokens.append(line[i + 1:close])
            i = close + 1
            assert i == len(line) or line[i].isspace(), f"text right after a closing quote: {line!r}"
        else:
            end = i
            while end < len(line) and not line[end].isspace():
                end += 1
            tokens.append(line[i:end])
            i = end


def iccing_stage(tmp_path, **overrides):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    del cfg['input']['overlay']['parameters']['max_charge_to_energy']   # set by the tests that want it
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO, 'nevents': 5}})
    deep_update(cfg, overrides)
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    return ICCINGOverlay(InputFile(str(path)).get_parameters(), db_connection=None)


def written_config(stage, event_id=3):
    stage.validate(event_id)
    with open(stage.create_temp_config(seed=11, event_id=event_id)) as f:
        lines = [split_config_line(line.rstrip('\n')) for line in f]
    pairs = [tokens for tokens in lines if tokens]
    assert all(len(tokens) == 2 for tokens in pairs), pairs   # one name, one value
    names = [tokens[0] for tokens in pairs]
    assert len(names) == len(set(names)), "a name is written twice"
    return dict(pairs)


def test_each_event_reads_its_own_trento_event_0(tmp_path):
    # until 2026-12: last_event = nevents - 1, events that are not in the event's directory
    written = written_config(iccing_stage(tmp_path), event_id=3)
    assert written['first_event'] == '0'
    assert written['last_event'] == '0'
    assert written['trento_input_dir'] == str(tmp_path / 'out' / 'event_3' / 'trento') + '/'


def test_only_values_iccing_accepts(tmp_path):
    written = written_config(iccing_stage(tmp_path))
    assert written['t_b'] == '1'                  # the only value ICCING accepts
    assert 'background_points' not in written     # no effect in ICCING (it warns)
    assert 'max_charge_to_energy' not in written  # unset: ICCING's default
    assert written['seed_'] == '11'


def test_max_charge_to_energy_is_passed_when_set(tmp_path):
    stage = iccing_stage(tmp_path, input={'overlay': {'parameters': {'max_charge_to_energy': 1.0}}})
    assert written_config(stage)['max_charge_to_energy'] == '1.0'


def test_paths_with_spaces_read_back_whole(tmp_path):
    output = tmp_path / 'my runs' / '#1'
    stage = iccing_stage(tmp_path, **{'global': {'output': str(output)}})
    written = written_config(stage, event_id=0)
    assert written['output_dir'] == str(output / 'event_0' / 'iccing') + '/'
    assert written['trento_input_dir'] == str(output / 'event_0' / 'trento') + '/'


@pytest.mark.parametrize('value, token', [
    (True, '1'), (False, '0'), (0.25, '0.25'), ('GBW', 'GBW'),
    ('', '""'), ('#x', '"#x"'), ('a b', '"a b"'),
])
def test_iccing_token(value, token):
    assert iccing_token(value) == token


def test_a_value_that_cannot_be_written_is_refused():
    assert iccing_token('a"b') == 'a"b'   # read back whole: a quote counts only at the start
    with pytest.raises(ValueError, match='double quote'):
        iccing_token('a "b')             # needs quotes, and cannot hold one inside them
