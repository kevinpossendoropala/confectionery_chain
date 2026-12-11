import os
import shutil
import random
import subprocess
from stages.particlization import Particlization
from utils.db import insert_particlization


class BQSSamplerParticlization(Particlization):

    def validate(self, event_id: int):
        hydro = self.config['input'].get('hydrodynamics', {})
        hydro_type = hydro.get('type', None)
        part = self.config['input']['particlization']
        p = part['parameters']

        if hydro_type is None:
            if p.get('input_file', 'default') == 'default':
                raise ValueError("When no hydro module is used, the freeze-out surface file must be set.")
            else:
                print("Warning: No hydro module is used. Ensure mode/df settings and chemical potentials match the surface format.")
        elif hydro_type == 'CCAKE':
            if p.get('input_file', 'default') == 'default':
                surface_file = os.path.join(
                    self.config['global']['output'],
                    f"event_{event_id}",
                    "ccake",
                    "freeze_out.dat"
                )
                p['input_file'] = surface_file

            dim = hydro['initial_conditions']['dimension']
            if dim not in (2, 3):
                raise ValueError("Hydro dimensions must be 2 or 3 for BQSSampler particlization.")
            p['dimension'] = dim
            p['coordinate_system'] = hydro['initial_conditions'].get('coordinate_system')
            p['mode'] = 'ccakev2'

        # Default tables path (used below when copying to tmpdir)
        if p.get('tables_path', 'default') == 'default':
            p['tables_path'] = os.path.join(
                self.config['global']['basedir'],
                "tables",
                "BQSSampler"
            )
        if p.get('hrg_model', 'ideal') == 'qvdw':
            table = p.get('qvdw_table')
            if not table:
                raise ValueError("hrg_model qvdw needs qvdw_table: the table written by BQSSampler's "
                                 "qvdw_table_generator (see models/BQSSampler/qvdw_table_generator).")
            if not os.path.isfile(table):
                raise ValueError(f"qvdw_table {table} is not a file.")
        print("BQSSampler particlization validation passed.")

    def generate_seed(self) -> int:
        s = self.config['input']['particlization']['parameters'].get('seed', 'random')
        if s == 'random':
            seed = random.randint(0, 2**31 - 1)
            print(f"Generated random seed for BQSSampler: {seed}")
        else:
            seed = int(s)
            print(f"Using provided seed for BQSSampler: {seed}")
        return seed

    def run(self, event_id: int):
        seed = self.generate_seed()

        # Workspace
        tmpdir = os.path.join(self.config['global']['tmp'], f"event_{event_id}", "BQSSampler")
        os.makedirs(tmpdir, exist_ok=True)

        input_dir = os.path.join(tmpdir, "input")
        output_dir = os.path.join(tmpdir, "results")
        os.makedirs(input_dir, exist_ok=True)
        os.makedirs(output_dir, exist_ok=True)

        # Write config directly into tmpdir and get its path
        cfg_file = self.create_temp_config(seed, event_id, tmpdir)

        # Copy executable to tmpdir and make it executable
        # BQSSAMPLER_BIN pins a versioned binary so a rebuild of the working tree
        # mid-campaign cannot silently change what a running campaign is sampling with
        # (the QvdW code is uncommitted; the build/ copy tracks the tree).
        exe_src = os.environ.get("BQSSAMPLER_BIN") or os.path.join(
            self.config['global']['basedir'],
            "models", "BQSSampler", "build", "particlizer"
        )
        print(f"BQSSampler executable: {exe_src}")
        # copy under a FIXED name: the run command below is './particlizer', so a
        # versioned BQSSAMPLER_BIN (e.g. particlizer_20260828_qvdw) must not change it
        exe_tmp = os.path.join(tmpdir, "particlizer")
        shutil.copy(exe_src, exe_tmp)
        os.chmod(exe_tmp, 0o755)

        # Ensure the configured output folder exists (common pattern: write inside tmpdir/results)
        p = self.config['input']['particlization']['parameters']
        out_file = p.get('output_file', None)
        if out_file:
            out_dir = os.path.dirname(out_file)
            if out_dir and not os.path.exists(out_dir):
                os.makedirs(out_dir, exist_ok=True)

        # Run executable with config file
        command = ["./particlizer", os.path.basename(cfg_file)]
        print(f"Running command: {' '.join(command)} in {tmpdir}")
        subprocess.run(command, cwd=tmpdir, check=True)

        # DB record
        nsamples = int(p.get('samples', 0))
        insert_particlization(
            self.db_connection,
            event_id=event_id,
            seed=seed,
            particlization_type=self.config['input']['particlization']['type'],
            nsamples=nsamples,
        )

        # Copy results back to final output
        shutil.copytree(
            output_dir,
            os.path.join(self.config['global']['output'], f"event_{event_id}", "BQSSampler"),
            dirs_exist_ok=True
        )

        # persist particle_list.dat at the top-level output dir so it survives
        # end-of-run cleanup. Controlled by the per-stage 'keep_result' flag.
        keep_result = self.config['input']['particlization']['parameters'].get('keep_result', False)
        if keep_result:
            particle_list_src = os.path.join(output_dir, "particle_list.dat")
            if os.path.exists(particle_list_src):
                dest = os.path.join(self.config['global']['output'], f"particle_list_{event_id}.dat")
                shutil.copy2(particle_list_src, dest)
                print(f"Persisted particle list to {dest}")

    def create_temp_config(self, seed: int, event_id: int, tmpdir: str) -> str:
        """
        Write the run-time config into tmpdir and also persist a copy under
        <global.output>/event_<id>/configs for provenance.
        Returns the path to the config in tmpdir.
        """
        # Paths
        run_cfg_file = os.path.join(tmpdir, "BQSSampler_parameters.dat")
        out_cfg_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", "configs")
        os.makedirs(out_cfg_dir, exist_ok=True)
        saved_cfg_file = os.path.join(out_cfg_dir, "BQSSampler_parameters.dat")

        p = self.config['input']['particlization']['parameters']

        # If output_file was left as 'default', point it inside tmpdir/results
        if p.get('output_file', 'default') == 'default':
            p['output_file'] = os.path.join(tmpdir, "results", "particle_list.dat")

        # Helper to write a config to a given path
        def _bool(v) -> str:
            return "true" if v else "false"

        def _write_cfg(path: str):
            with open(path, 'w') as f:
                f.write(f"mode {p['mode']}\n")
                f.write(f"coordinate_system {p['coordinate_system']}\n")
                f.write(f"dimension {p['dimension']}\n")
                f.write(f"use_mub {_bool(p['use_muB'])}\n")
                f.write(f"use_mus {_bool(p['use_muS'])}\n")
                f.write(f"use_muq {_bool(p['use_muQ'])}\n")
                f.write(f"samples {p['samples']}\n")
                f.write(f"sampling_method {p['sampling_method']}\n")
                f.write(f"force_temperature {_bool(p['force_temperature'])}\n")
                f.write(f"temperature {p['temperature']}\n")
                f.write(f"delta_f_shear {_bool(p['delta_f_shear'])}\n")
                f.write(f"delta_f_diffusion {_bool(p.get('delta_f_diffusion', False))}\n")
                f.write(f"delta_f_bulk {_bool(p.get('delta_f_bulk', False))}\n")
                f.write(f"normalize_deltaf {_bool(p.get('normalize_deltaf', False))}\n")
                if p.get('delta_f_bulk_form'):      # grad (14-moment, sampler default) | ce (Chapman-Enskog); written only when set
                    f.write(f"delta_f_bulk_form {p['delta_f_bulk_form']}\n")
                f.write(f"y_max {p['y_max']}\n")
                f.write(f"seed {seed}\n")
                f.write(f"input_file {p['input_file']}\n")
                f.write(f"output_file {p['output_file']}\n")
                f.write(f"tables_path {p['tables_path']}\n")
                f.write(f"position_smearing {p.get('position_smearing', 0.001)}\n")
                f.write(f"eos_column {_bool(p.get('eos_column', True))}\n")
                f.write(f"conservation_target {p.get('conservation_target', 'surface')}\n")
                # written only when set: unset, BQSSampler's own default
                for key in ('sample_negative', 'skip_negative_udsigma'):
                    if p.get(key) is not None:
                        f.write(f"{key} {_bool(p[key])}\n")
                if p.get('sample_negative'):
                    negative = p.get('negative_output_file') or os.path.join(
                        os.path.dirname(p['output_file']), 'negative_particle_list.dat')
                    f.write(f"negative_output_file {negative}\n")
                if p.get('delta_f_charges'):
                    f.write(f"delta_f_charges {p['delta_f_charges']}\n")
                # ---- hadron-gas model ----
                # Only emitted when the scenario asks for a non-ideal gas, so existing
                # scenarios produce a byte-identical config and cannot silently change.
                hrg = p.get('hrg_model', 'ideal')
                if hrg != 'ideal':
                    f.write(f"hrg_model {hrg}\n")
                    # the QvdW gas is read from a table made by qvdw_table_generator
                    # (BQSSampler since 2026-12; the vdw_* keys it computed it from are gone)
                    f.write(f"qvdw_table {p['qvdw_table']}\n")
                    f.write(f"qvdw_match_tmu {_bool(p.get('qvdw_match_tmu', False))}\n")
                    for key in ('qvdw_outside_policy', 'qvdw_inverse_ne', 'qvdw_inverse_nn'):
                        if p.get(key) is not None:
                            f.write(f"{key} {p[key]}\n")

        # Write to tmpdir (used by the run) and also save a copy to output/configs
        _write_cfg(run_cfg_file)
        _write_cfg(saved_cfg_file)

        return run_cfg_file
