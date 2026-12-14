"""T0: stage bugs fixed in 2026-12, each with the case that used to fail.

  - afterdecays with a path_to_spectra given in the config stopped with a KeyError;
  - the clean-up after SMASH ran "rm -rf" with unquoted paths;
  - the analytical particlization did not check the exit status of ./fo;
  - a database path in a folder that does not exist yet (runs/pbpb.db in a fresh
    clone, as in the README) stopped with "unable to open database file".
"""
import os
import stat

import pytest
import yaml

from conftest import REPO, deep_update
from specializations.afterdecays_afterburner import AfterdecaysAfterburner
from specializations.analytical_particlization import run_fo
from specializations.smash_afterburner import remove_smash_leftovers
from utils.db import initialize_database
from utils.input_file import InputFile

EXAMPLE = os.path.join(REPO, 'examples', 'pbpb_5p02_trento_ccake', 'config.yml')


def afterdecays_stage(tmp_path, parameters):
    with open(EXAMPLE) as f:
        cfg = yaml.safe_load(f)
    deep_update(cfg, {'global': {'output': str(tmp_path / 'out'), 'tmp': str(tmp_path / 'tmp'),
                                 'basedir': REPO}})
    # replaced whole: the example's blocks belong to other stages
    cfg['input']['particlization'] = {'type': 'analytical'}
    cfg['input']['afterburner'] = {'type': 'afterdecays', 'parameters': parameters}
    path = tmp_path / 'config.yml'
    path.write_text(yaml.dump(cfg))
    return AfterdecaysAfterburner(InputFile(str(path)).get_parameters(), db_connection=None)


def decays_input(stage, tmp_path, event_id=0):
    tmpdir = tmp_path / 'decays'
    tmpdir.mkdir()
    with open(stage.create_temp_config(event_id, str(tmpdir))) as f:
        return yaml.safe_load(f)


def test_afterdecays_reads_a_given_spectra_file(tmp_path):
    spectra = tmp_path / 'my_spectra.dat'
    spectra.write_text('0\n')
    stage = afterdecays_stage(tmp_path, {'path_to_spectra': str(spectra)})
    stage.validate(0)
    stage.validate(0)          # run() validates again: the result must not change
    assert decays_input(stage, tmp_path)['path_to_spectra'] == str(spectra)


@pytest.mark.parametrize('use_corrected, name', [(True, 'corrected'), (False, 'uncorrected')])
def test_afterdecays_default_spectra_come_from_the_analytical_stage(tmp_path, use_corrected, name):
    stage = afterdecays_stage(tmp_path, {'use_corrected': use_corrected})
    stage.validate(4)
    expected = os.path.join(str(tmp_path / 'out'), 'event_4', 'analytical', f'{name}_spectra.dat')
    assert decays_input(stage, tmp_path, event_id=4)['path_to_spectra'] == expected


def test_smash_leftovers_are_removed_from_paths_with_spaces(tmp_path):
    event = tmp_path / 'my runs' / 'event_0'
    smash = event / 'smash'
    (event / 'tabulations').mkdir(parents=True)
    (event / 'tabulations' / 'table.bin').write_text('x')
    smash.mkdir()
    (smash / 'config.yaml').write_text('x')
    (smash / 'particles.oscar').write_text('x')
    # what the unquoted "rm -rf" would have hit instead
    (tmp_path / 'my').mkdir()
    (tmp_path / 'my' / 'keep.txt').write_text('x')

    remove_smash_leftovers(str(event), str(smash))

    assert not (event / 'tabulations').exists()
    assert not (smash / 'config.yaml').exists()
    assert (smash / 'particles.oscar').exists()
    assert (tmp_path / 'my' / 'keep.txt').exists()
    remove_smash_leftovers(str(event), str(smash))   # nothing left to remove: no error


def fake_fo(tmp_path, exit_code):
    fo = tmp_path / 'fo'
    fo.write_text(f'#!/bin/sh\nexit {exit_code}\n')
    fo.chmod(fo.stat().st_mode | stat.S_IXUSR)
    return tmp_path


def test_a_failing_analytical_run_stops(tmp_path):
    with pytest.raises(RuntimeError, match=r'failed \(exit 3\)'):
        run_fo(str(fake_fo(tmp_path, 3)))


def test_a_successful_analytical_run_goes_on(tmp_path):
    run_fo(str(fake_fo(tmp_path, 0)))


def test_the_database_folder_is_made(tmp_path):
    path = tmp_path / 'runs' / 'pbpb.db'
    connection = initialize_database(str(path))
    connection.close()
    assert path.is_file()


def test_a_database_in_the_current_folder_still_opens(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    connection = initialize_database('run.db')
    connection.close()
    assert (tmp_path / 'run.db').is_file()
