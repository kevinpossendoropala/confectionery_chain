"""T0: the input.ampt the AMPT stage writes. AMPT main reads an optional 49th line,
ithick (finite nuclear thickness in the string initialisation), as 0 when it is absent."""
import os

import yaml

from conftest import REPO, deep_update
from specializations.ampt_initial_condition import AmptInitialCondition
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'auau_19p6_ampt_full', 'config.yml')


def written_lines(tmp_path, **parameters):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    cfg['input']['initial_conditions']['parameters'].update(
        dict(hijing_seed=11, parton_cascade_seed=12), **parameters)
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    stage = AmptInitialCondition(InputFile(str(path)).get_parameters(), db_connection=None)
    stage.validate()
    with open(stage.create_temp_config(0)) as f:
        return f.read().splitlines()


def test_ithick_is_left_to_ampt_when_unset(tmp_path):
    lines = written_lines(tmp_path)
    assert len(lines) == 48   # ... iphirp; AMPT then reads ithick = 0


def test_ithick_is_the_49th_line_when_set(tmp_path):
    lines = written_lines(tmp_path, ithick=1)
    assert len(lines) == 49
    assert lines[-1] == '1'
    assert lines[:-1] == written_lines(tmp_path)
