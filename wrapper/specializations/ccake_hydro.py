import copy
import warnings
import os
import shutil
import subprocess
import re
import pandas as pd
import random
from stages.hydrodynamics import Hydrodynamics
from utils.db import insert_hydro
import yaml


def _viscous(hydro_cfg):
    return ((hydro_cfg.get('hydro') or {}).get('viscous_parameters') or {})


def _section(cfg, key):
    """cfg[key], created as {} if missing or null (a bare `key:` in YAML)."""
    if cfg.get(key) is None:
        cfg[key] = {}
    return cfg[key]


def reject_freestream_incompatible(hydro_cfg):
    """Refuse CCAKE options that cannot be fed from the freestreaming fs.dat.

    fs.dat supplies e, u^mu, the shear pi^{mu nu} and the bulk Pi itself (= 0, free
    streaming is conformal) in the 17-column ccake format. So:
      - input_initial_diffusion makes read_ccake expect 12 more columns (q_B, q_S,
        q_Q) that fs.dat does not have: it would read garbage diffusion currents.
      - bulk_from_trace makes CCAKE read the bulk column as the trace of T^{mu nu}
        and set Pi = trace - p, i.e. Pi = -p from fs.dat's Pi = 0.
    """
    visc = _viscous(hydro_cfg)
    bad = []
    if (visc.get('diffusion') or {}).get('input_initial_diffusion', False):
        bad.append("hydro.viscous_parameters.diffusion.input_initial_diffusion: true "
                   "(fs.dat carries no diffusion currents)")
    if (visc.get('bulk') or {}).get('bulk_from_trace', False):
        bad.append("hydro.viscous_parameters.bulk.bulk_from_trace: true "
                   "(fs.dat carries the bulk pressure Pi itself, not a T^{mu nu} trace)")
    if bad:
        raise ValueError("freestreaming -> CCAKE does not support:\n  - "
                         + "\n  - ".join(bad) + "\nSet them to false.")


def apply_freestream_ic_overrides(hydro_cfg):
    """Make CCAKE read fs.dat the way the freestreaming stage wrote it."""
    reject_freestream_incompatible(hydro_cfg)

    # fs.dat always stores the Landau-matched ENERGY density
    # (GeV/fm^3) in column 4 -- freestream interprets the TRENTo
    # profile as tau*T^{tau tau} and returns e, never entropy.
    # The direct TRENTo -> CCAKE path instead reads that same
    # TRENTo output as entropy, so a config carried over from
    # there would silently misread the free-streamed energy
    # density. Override rather than trust the YAML.
    ic_cfg = _section(hydro_cfg, 'initial_conditions')
    if ic_cfg.get('input_as_entropy', False):
        warnings.warn(
            "input_as_entropy is true, but the freestreaming output "
            "(fs.dat) is an energy density. Forcing input_as_entropy "
            "to false."
        )
    ic_cfg['input_as_entropy'] = False

    # CCAKE zeroes the whole shear tensor unless this is set, which would
    # throw away the free-streaming pi^{mu nu}. The schema default is false,
    # so this fires for any config that does not set it explicitly.
    shear = _section(_section(_section(hydro_cfg, 'hydro'), 'viscous_parameters'), 'shear')
    if not shear.get('input_initial_shear', False):
        print("Freestreaming: setting input_initial_shear = true so CCAKE starts "
              "from the free-streamed shear tensor.")
    shear['input_initial_shear'] = True


# Keys of the hydrodynamics block that the chain reads and CCAKE does not.
CHAIN_ONLY = {('type',), ('parameters', 'keep_result'), ('jets_sampling',),
              # CCAKE ignores it; freeze-out is always at constant energy density
              ('particlization', 'type')}

_SCHEMA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       'utils', 'schema.yml')


def ccake_schema():
    """The schema of input.hydrodynamics."""
    with open(_SCHEMA) as f:
        schema = yaml.safe_load(f)
    return schema['properties']['input']['properties']['hydrodynamics']


def forward_set_keys(dst, src, schema, path=()):
    """Copy into dst every key of src that the schema declares and dst lacks, recursively.

    create_temp_config writes a fixed list of keys; this passes on the others the user set
    (the WVT glass, the freeze-in block, the variable-h keys, ...), so a key added to the
    schema reaches CCAKE without being listed twice. Keys without a schema default are only
    present when set, so CCAKE's own defaults apply to the rest. Keys the schema does not
    declare and the chain-only keys are not passed.
    """
    props = (schema or {}).get('properties') or {}
    for key, value in src.items():
        sub = path + (key,)
        if sub in CHAIN_ONLY or key not in props or value == {}:
            continue  # an empty block is what apply_defaults makes of an unset one
        if key not in dst:
            dst[key] = copy.deepcopy(value)
        elif isinstance(value, dict) and isinstance(dst[key], dict):
            forward_set_keys(dst[key], value, props[key], sub)


def resolve_relative_paths(temp_config, basedir, output_dir):
    """Relative paths among the keys passed on: input files against the chain's base folder,
    the glass CCAKE writes against the event's CCAKE folder (CCAKE runs in the folder the
    chain was started from)."""
    def resolve(block, key, root):
        if block and block.get(key) and not os.path.isabs(block[key]):
            block[key] = os.path.join(root, block[key])
    ic = temp_config['initial_conditions']
    resolve(ic.get('wvt'), 'output_file', output_dir)
    resolve(ic.get('freezein'), 'input_file', basedir)
    resolve(temp_config['hydro']['viscous_parameters']['diffusion'], 'sigmaB_table_path', basedir)


class CCAKEHydro(Hydrodynamics):

    def validate(self, event_id):
        """Perform validation specific to CCAKE if it's enabled."""
        
        if self.config['input']['hydrodynamics']['type'] != 'CCAKE':
            return  # Skip validation if CCAKE is not the active hydro
        grid = self.config['global']['grid']
        print("Base validation for CCAKE started.")
        if grid['step_eta'] > 0:
            print("Step_eta is non-zero, initializing 3D hydro.")
            self.config['input']['hydrodynamics']['initial_conditions']['dimension'] = 3
        else:
            print("Step_eta is zero, initializing 2D hydro.")
            self.config['input']['hydrodynamics']['initial_conditions']['dimension'] = 2

        #check the initial condition path
        if self.config['input']['hydrodynamics']['initial_conditions']['file'] == 'default':
            #check the initial condition type
            if self.config['input']['initial_conditions']['type'] == 'Trento':
                #check for iccing overlay
                if self.config['input']['overlay']['type'] == 'ICCING':
                    #file is the ICCING output 
                    self.config['input']['hydrodynamics']['initial_conditions']['file'] = \
                        os.path.join(self.config['global']['output'], f"event_{event_id}", 'iccing', 'densities0.dat')
                    #set IC type in CCAKE to 'ICCING'
                    self.config['input']['hydrodynamics']['initial_conditions']['type'] = 'ICCING'
                elif self.config['input']['preequilibrium']['type'] == 'freestreaming':
                    #check if file is set
                    print("Reading freestreaming file")
                    self.config['input']['hydrodynamics']['initial_conditions']['file'] = \
                        os.path.join(self.config['global']['output'], f"event_{event_id}", 'freestream', 'fs.dat')

                    self.config['input']['hydrodynamics']['initial_conditions']['type'] = 'ccake'
                    apply_freestream_ic_overrides(self.config['input']['hydrodynamics'])
                else:
                    #file is the default output of trento
                    self.config['input']['hydrodynamics']['initial_conditions']['file'] = \
                        os.path.join(self.config['global']['output'], f"event_{event_id}", 'trento', 'ccake_ic.dat')
                    #set IC type in CCAKE to 'Trento'
                    self.config['input']['hydrodynamics']['initial_conditions']['type'] = 'ccake'
                    #set read as entropy
                    #self.config['input']['hydrodynamics']['initial_conditions']['input_as_entropy'] = True
            

            #check for AMPT overlay
            if self.config['input']['overlay']['type'] == 'AMPTGenesis':
                #file is the AMPT output
                self.config['input']['hydrodynamics']['initial_conditions']['file'] = \
                    os.path.join(self.config['global']['output'], f"event_{event_id}", 'amptgenesis', 'ccake_ic.dat')
                #set IC type in CCAKE to 'AMPT'
                self.config['input']['hydrodynamics']['initial_conditions']['type'] = 'ccake'
            
            #check for none initial conditions or overlay or preequilibrium
            if self.config['input']['initial_conditions']['type'] == None and self.config['input']['overlay']['type'] == None and self.config['input']['preequilibrium']['type'] == None:
                #error 
                raise ValueError("No initial conditions or overlay specified, so initial condition file amd IC type must be specified.")  
            #check for freestreaming preequilibrium
        else:
            #check if ic type is set. It should always be set if the file is not default
            if self.config['input']['hydrodynamics']['initial_conditions']['type'] == 'default':
                #error 
                raise ValueError("Initial condition type value in CCAKE yaml must be specified when reading from external file.")
            

        # CCAKE builds the WVT glass only from 'ccake' and 'freezein' initial conditions and
        # aborts otherwise; refuse here, before the stages upstream of CCAKE have run
        hydro_ic = self.config['input']['hydrodynamics']['initial_conditions']
        if (hydro_ic.get('wvt') or {}).get('enabled', False) and \
                hydro_ic['type'] not in ('ccake', 'freezein'):
            raise ValueError(
                "initial_conditions.wvt needs CCAKE initial conditions of type 'ccake' or "
                f"'freezein'; this chain gives '{hydro_ic['type']}' (ICCING output cannot be "
                "resampled onto a glass).")

        #check eos path
        if self.config['input']['hydrodynamics']['eos']['path'] == 'default':
            self.config['input']['hydrodynamics']['eos']['path'] = os.path.join(self.config['global']['basedir'], 'tables')

        #jet sampling needs collision vertices (AMPT or TRENTo) and an active hydro.jets block
        jets_sampling = self.config['input']['hydrodynamics'].get('jets_sampling', {}) or {}
        if jets_sampling.get('enabled', False):
            vertex_source = jets_sampling.get('vertex_source', 'binary')
            ic_type = self.config['input']['initial_conditions']['type']
            ic_params = self.config['input']['initial_conditions'].get('parameters', {}) or {}
            if vertex_source == 'trento':
                # dijet vertices come from TRENTo's binary-collision list (ncoll_list0.dat)
                if ic_type != 'Trento':
                    raise ValueError(
                        "jets_sampling vertex_source 'trento' requires initial_conditions "
                        "type 'Trento'.")
                if not ic_params.get('ncoll', False):
                    raise ValueError(
                        "jets_sampling vertex_source 'trento' requires ncoll: true in the "
                        "TRENTo parameters so ncoll_list0.dat (the binary-collision vertices) "
                        "is written.")
            else:
                # 'binary' / 'minijet' vertices come from the AMPT event geometry
                if ic_type != 'ampt':
                    raise ValueError(
                        f"jets_sampling vertex_source '{vertex_source}' requires "
                        "initial_conditions type 'ampt' — the dijet vertices are sampled "
                        "from AMPT's binary-collisions.dat.")
            jets_cfg = self.config['input']['hydrodynamics'].get('hydro', {}).get('jets', {}) or {}
            if jets_cfg.get('type', 'disabled') == 'disabled':
                raise ValueError(
                    "jets_sampling is enabled but hydro.jets.type is 'disabled' — set it "
                    "to 'BBMG' (plus the BBMG parameters) so CCAKE evolves the jets.")
            sampler = os.path.join(self.config['global']['basedir'], 'utils', 'sample_dijets', 'sample_dijets')
            if not os.path.isfile(sampler):
                raise FileNotFoundError(
                    f"sample_dijets binary not found at {sampler} — build it with: ./chain rebuild sample_dijets")
            fragment = jets_sampling.get('fragment', {}) or {}
            if fragment.get('enabled', False):
                fragmenter = os.path.join(self.config['global']['basedir'], 'utils', 'fragment_jets', 'fragment_jets')
                if not os.path.isfile(fragmenter):
                    raise FileNotFoundError(
                        f"fragment_jets binary not found at {fragmenter} — build it with: ./chain rebuild fragment_jets")
                if fragment.get('merge_into_smash', False):
                    particlization = self.config['input'].get('particlization', {}) or {}
                    afterburner = self.config['input'].get('afterburner', {}) or {}
                    if (str(particlization.get('type')).lower() != 'bqssampler'
                            or str(afterburner.get('type')).lower() != 'smash'):
                        raise ValueError(
                            "jets_sampling.fragment.merge_into_smash appends the jet hadrons to the "
                            "BQSSampler particle list read by SMASH, so it needs particlization type "
                            "'BQSSampler' and afterburner type 'smash'.")
                    samples = (particlization.get('parameters', {}) or {}).get('samples', 1)
                    if fragment.get('n_samples') is not None and fragment['n_samples'] < samples:
                        raise ValueError(
                            f"jets_sampling.fragment.n_samples ({fragment['n_samples']}) must be at least "
                            f"the number of BQSSampler samples ({samples}): each SMASH event gets its "
                            "own fragmentation.")

        print("Base validation for CCAKE completed.")

    def prepare_jets(self, event_id):
        """Sample dijets for this event and point CCAKE's jets block at them.

        Runs utils/sample_dijets on the AMPT output of this event, converts the
        CSV to CCAKE's jets-file format, and mutates the in-memory config so
        create_temp_config() emits hydro.jets with input_mode 'file'.
        """
        from utils.jet_utils import (write_sample_dijets_config,
                                     dijets_csv_to_ccake_jets, energy_to_gev)

        jets_sampling = self.config['input']['hydrodynamics'].get('jets_sampling', {}) or {}
        if not jets_sampling.get('enabled', False):
            return

        event_dir = os.path.join(self.config['global']['output'], f"event_{event_id}")
        jets_dir = os.path.join(event_dir, 'jets')
        os.makedirs(jets_dir, exist_ok=True)
        os.makedirs(os.path.join(event_dir, 'configs'), exist_ok=True)

        sqrts_gev = energy_to_gev(self.config['global']['energy']['value'],
                                  self.config['global']['energy']['unit'])
        tau = jets_sampling.get('tau', self.config['global']['tau_hydro'])
        csv_path = os.path.join(jets_dir, 'dijets.csv')

        # binary/minijet vertices live in the AMPT output dir; trento vertices
        # (ncoll_list0.dat) live in the TRENTo output dir.
        vertex_source = jets_sampling.get('vertex_source', 'binary')
        input_dir = os.path.join(event_dir, 'trento' if vertex_source == 'trento' else 'ampt')
        conf_path = write_sample_dijets_config(
            os.path.join(event_dir, 'configs', 'sample_dijets.conf'),
            ampt_dir=input_dir,
            vertex_source=vertex_source,
            sqrts_gev=sqrts_gev,
            pt_min=jets_sampling.get('pt_min', 100.0),
            pt_max=jets_sampling.get('pt_max', 200.0),
            n_dijets=jets_sampling.get('n_dijets', 1),
            csv_file=csv_path,
            tau_hydro=tau,
        )

        sampler = os.path.join(self.config['global']['basedir'], 'utils', 'sample_dijets', 'sample_dijets')
        print(f"Sampling {jets_sampling.get('n_dijets', 1)} dijet(s) for event {event_id}")
        subprocess.run([sampler, conf_path], cwd=jets_dir, check=True)

        jets_file = os.path.join(jets_dir, 'jets.dat')
        n_jets = dijets_csv_to_ccake_jets(csv_path, jets_file)
        print(f"Wrote {n_jets} jet partons to {jets_file}")

        # Point CCAKE at the sampled jets; the file already lists both dijet
        # partons, so CCAKE must not auto-create partners.
        jets_cfg = (self.config['input']['hydrodynamics']
                    .setdefault('hydro', {})
                    .setdefault('jets', {}))
        jets_cfg['input_mode'] = 'file'
        jets_cfg['input_file'] = jets_file
        jets_cfg['auto_partner'] = False

    def fragment_jets(self, event_id):
        """Hadronize this event's quenched jet partons with PYTHIA8.

        Runs utils/fragment_jets on the sampler CSV (jets/dijets.csv) and CCAKE's
        end-of-run jet state (ccake/jet_final.dat) and writes jets/jet_hadrons.dat.
        No-op unless jets_sampling.enabled and jets_sampling.fragment.enabled.
        """
        from utils.jet_utils import write_fragment_jets_config

        jets_sampling = self.config['input']['hydrodynamics'].get('jets_sampling', {}) or {}
        fragment = jets_sampling.get('fragment', {}) or {}
        if not (jets_sampling.get('enabled', False) and fragment.get('enabled', False)):
            return

        basedir = self.config['global']['basedir']
        event_dir = os.path.join(self.config['global']['output'], f"event_{event_id}")
        jets_dir = os.path.join(event_dir, 'jets')
        n_samples = fragment.get('n_samples')
        if n_samples is None:
            # one independent fragmentation per SMASH event when merging, else one
            n_samples = (self.config['input']['particlization']['parameters']['samples']
                         if fragment.get('merge_into_smash', False) else 1)
        stable_list = (os.path.join(basedir, 'models', 'smash', 'input', 'particles.txt')
                       if fragment.get('stable_list', 'smash') == 'smash' else '')
        conf_path = write_fragment_jets_config(
            os.path.join(event_dir, 'configs', 'fragment_jets.conf'),
            dijets_csv=os.path.join(jets_dir, 'dijets.csv'),
            jet_final=os.path.join(event_dir, 'ccake', 'jet_final.dat'),
            hadrons_file=os.path.join(jets_dir, 'jet_hadrons.dat'),
            n_samples=n_samples,
            seed=fragment.get('seed', 0),
            remnant_energy=fragment.get('remnant_energy', 1.0),
            stable_list=stable_list,
            pythia_extra=fragment.get('pythia_extra', []) or [],
        )
        fragmenter = os.path.join(basedir, 'utils', 'fragment_jets', 'fragment_jets')
        print(f"Fragmenting the quenched jet partons of event {event_id} ({n_samples} sample(s))")
        subprocess.run([fragmenter, conf_path], cwd=jets_dir, check=True)



    def create_temp_config(self, event_id):
        """Create a temporary CCAKE configuration file using the YAML-provided parameters."""
        if self.config['input']['hydrodynamics']['type'] != 'CCAKE':
            raise ValueError("create_temp_config should only be called when CCAKE is the active hydro.")

        # Build output paths
        output_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", 'ccake')
        os.makedirs(output_dir, exist_ok=True)

        config_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", 'configs')
        os.makedirs(config_dir, exist_ok=True)

        # Path for the temporary configuration file
        temp_config_path = os.path.join(config_dir, f"ccake.yaml")

        # Get hydrodynamics section from the main configuration
        hydrodynamics = self.config['input']['hydrodynamics']

        # Helpers for nested .get() access
        params   = hydrodynamics.get('parameters', {})
        hydro    = hydrodynamics.get('hydro', {})
        visc     = hydro.get('viscous_parameters', {})
        shear    = visc.get('shear', {})
        bulk     = visc.get('bulk', {})
        diff     = visc.get('diffusion', {})
        source   = hydro.get('source', {})
        jets     = hydro.get('jets', {})
        eos      = hydrodynamics.get('eos', {})
        output   = hydrodynamics.get('output', {})

        # Construct the configuration by cropping relevant sections
        temp_config = {
            'initial_conditions': {
                'type': hydrodynamics['initial_conditions']['type'],
                'file': hydrodynamics['initial_conditions']['file'],
                'dimension': hydrodynamics['initial_conditions']['dimension'],
                'input_as_entropy': hydrodynamics['initial_conditions']['input_as_entropy'],
                't0': self.config['global']['tau_hydro'],
                'coordinate_system': hydrodynamics['initial_conditions']['coordinate_system']
            },
            'parameters': {
                'dt': params['dt'],
                'h_T': params['h_T'],
                'h_eta': params['h_eta'],
                'rk_order': params.get('rk_order', 2),
                'kernel_type': params['kernel_type'],
                # 3D runs use the factorized SPH kernel W_2D(r_perp,h_T)*W_1D(deta,h_eta)
                'factorized_kernel': params.get('factorized_kernel', False),
                'energy_cutoff': params['energy_cutoff'],
                'max_tau': params.get('max_tau', 30.0),
                'buffer_particles': {
                    'enabled': params['buffer_particles']['enabled'],
                    'circular': params['buffer_particles']['circular'],
                    'padding_thickness': params['buffer_particles']['padding_thickness']
                }
            },
            'eos': {
                'type': hydrodynamics['eos']['type'],
                'path': hydrodynamics['eos']['path'],
                'online_inverter_enabled': hydrodynamics['eos']['online_inverter_enabled'],
                'preinverted_eos_path': hydrodynamics['eos'].get('preinverted_eos_path', 'default'),
                'normalize_by_T': eos.get('normalize_by_T', False),
                # table-EoS validity guards — BSQ (Houston) tables need
                # normalize_by_T + restrict_mu_T_ratios true to invert cleanly
                'restrict_mu_T_ratios': eos.get('restrict_mu_T_ratios', False),
                'prohibit_unstable_cs2': eos.get('prohibit_unstable_cs2', True),
                'prohibit_acausal_cs2': eos.get('prohibit_acausal_cs2', True),
                # gap-EoS (holographic / critical-point) options
                'gap_table_path': eos.get('gap_table_path', ''),
                'gap_lookup_mode': eos.get('gap_lookup_mode', 'linear'),
                'gap_analytic_enabled': eos.get('gap_analytic_enabled', False),
                'gap_match_tolerance': eos.get('gap_match_tolerance', 0.05),
            },
            'particlization': {
                'enabled': hydrodynamics['particlization']['enabled'],
                'T': hydrodynamics['particlization']['T']
            },
            'hydro': {
                'baryon_charge_enabled': hydro['baryon_charge_enabled'],
                'strange_charge_enabled': hydro['strange_charge_enabled'],
                'electric_charge_enabled': hydro['electric_charge_enabled'],
                'source': {
                   'type':                source.get('type', 'disabled'),
                   'model':               source.get('model', 'disabled'),
                   'normalization':       source.get('normalization', 1.0),
                   'smearing_radius':     source.get('smearing_radius', 0.5),
                   'smearing_radius_eta': source.get('smearing_radius_eta', 0.5),
                   'file':                source.get('file', 'disabled'),
                   'enable_baryon':       source.get('enable_baryon',  False),
                   'enable_electric':     source.get('enable_electric', False),
                   'enable_strangeness':  source.get('enable_strangeness', False),
                   'propagate':           source.get('propagate', False),
                   'loss_coefficient':    source.get('loss_coefficient', 0.0),
                   'deposit_steps':       source.get('deposit_steps', 1),
                },

                'jets': {
                    'type':                  jets.get('type', 'disabled'),
                    'Energy_scaling':        jets.get('Energy_scaling', 0),
                    'Path_Length_scaling':   jets.get('Path_Length_scaling', 1),
                    'Fluctuation_parameter': jets.get('Fluctuation_parameter', 0),
                    'input_mode':            jets.get('input_mode', 'hardcoded'),
                    'input_file':            jets.get('input_file', ''),
                    'auto_partner':          jets.get('auto_partner', True),
                    'pT':                    jets.get('pT', 10.0),
                    'phi':                   jets.get('phi', 0.0),
                    'rapidity':              jets.get('rapidity', 0.0),
                    'x0':                    jets.get('x0', 0.0),
                    'y0':                    jets.get('y0', 0.0),
                    'eta0':                  jets.get('eta0', 0.0),
                    'sampling': {
                        'njet':            jets.get('sampling', {}).get('njet', 200000),
                        'sample_rapidity': jets.get('sampling', {}).get('sample_rapidity', False),
                        'rapidity_max':    jets.get('sampling', {}).get('rapidity_max', 1.0),
                    },
                },

                'viscous_parameters': {
                    'shear': {
                        'input_initial_shear':  shear.get('input_initial_shear', False),
                        'mode':                 shear['mode'],
                        'constant_eta_over_s':  shear['constant_eta_over_s'],
                        'relaxation_mode':      shear['relaxation_mode'],
                        'use_vorticity':        shear.get('use_vorticity', False),
                        'delta_pipi_mode':      shear.get('delta_pipi_mode', 'default'),
                        'tau_pipi_mode':        shear.get('tau_pipi_mode', 'disabled'),
                        'lambda_piPi_mode':     shear.get('lambda_piPi_mode', 'disabled'),
                        'phi6_mode':            shear.get('phi6_mode', 'disabled'),
                        'phi7_mode':            shear.get('phi7_mode', 'disabled'),
                    },

                    'bulk': {
                        'bulk_from_trace':        bulk.get('bulk_from_trace', False),
                        'mode':                   bulk['mode'],
                        'constant_zeta_over_s':   bulk['constant_zeta_over_s'],
                        'cs2_dependent_zeta_A':   bulk['cs2_dependent_zeta_A'],
                        'cs2_dependent_zeta_p':   bulk['cs2_dependent_zeta_p'],
                        'relaxation_mode':        bulk['relaxation_mode'],
                        'modulate_with_tanh':     bulk['modulate_with_tanh'],
                        # CCAKE reads critical_scaling_enabled; critical_scaling_bulk is the
                        # old name of the chain's schema, still accepted here
                        'critical_scaling_enabled': bulk.get(
                            'critical_scaling_enabled', bulk.get('critical_scaling_bulk', False)),
                        'delta_PiPi_mode':        bulk.get('delta_PiPi_mode', 'israel-stewart'),
                        'lambda_Pipi_mode':       bulk.get('lambda_Pipi_mode', 'default'),
                        'phi1_mode':              bulk.get('phi1_mode', 'disabled'),
                        'phi3_mode':              bulk.get('phi3_mode', 'disabled'),
                    },

                    'diffusion': {
                        'input_initial_diffusion': diff.get('input_initial_diffusion', False),
                        'mode':                    diff.get('mode', 'constant_over_T2'),
                        'constant_kappa_over_T2':  diff.get('constant_kappa_over_T2', [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [0.0, 0.0, 0.0]]),
                        'relaxation_mode':         diff.get('relaxation_mode', 'constant_over_T'),
                        'critical_scaling':        diff.get('critical_scaling', False),
                        'critical_point':          diff.get('critical_point', {'T': 150.0, 'muB': 350.0}),
                        'critical_gaussian_width': diff.get('critical_gaussian_width', {'T': 25.0, 'muB': 100.0}),
                        'regulator': {
                            'enabled': diff.get('regulator', {}).get('enabled', False),
                            'chi0':    diff.get('regulator', {}).get('chi0', 10.0),
                            'e0':      diff.get('regulator', {}).get('e0', 0.1),
                            'xi0':     diff.get('regulator', {}).get('xi0', 0.01),
                            'rq_max':  diff.get('regulator', {}).get('rq_max', 1.0),
                        },
                    },
                },
            },
            'output': {
                'print_conservation_state': output['print_conservation_state'],
                'hdf_evolution': output['hdf_evolution'],
                'txt_evolution': output['txt_evolution'],
                'evolution_stride': output.get('evolution_stride', 1),
                'jet_evolution': output.get('jet_evolution', False),
                'get_neighbors': output.get('get_neighbors', False),
                'calculate_observables': output.get('calculate_observables', False),
                'check_causality': output.get('check_causality', True),
                'causality_minimal': output.get('causality_minimal', False),
                'causality_minimal_stride': output.get('causality_minimal_stride', 20),
            }
        }
        forward_set_keys(temp_config, hydrodynamics, ccake_schema())
        resolve_relative_paths(temp_config, self.config['global']['basedir'], output_dir)

        # Write the configuration to the temporary file
        with open(temp_config_path, 'w') as f:
            yaml.dump(temp_config, f, default_flow_style=False)

        print(f"Temporary configuration created at: {temp_config_path}")


    def run(self, event_id):
        #sample jets first (no-op unless jets_sampling.enabled)
        self.prepare_jets(event_id)
        #create temp config
        self.create_temp_config(event_id)
        ccake_executable = self.config['global']['basedir'] + '/models/CCAKE/build/ccake'
        #run ccake
        output_dir = os.path.join(self.config['global']['output'], f"event_{event_id}", 'ccake')
        print("Running CCAKE")
        command = f"{ccake_executable} {os.path.join(self.config['global']['output'], f'event_{event_id}', 'configs', 'ccake.yaml')} {output_dir}"
        #os.system(command)
        subprocess.run([ccake_executable, 
                os.path.join(self.config['global']['output'], f'event_{event_id}', 'configs', 'ccake.yaml'), 
                output_dir], check=True)

        # hadronize the quenched jet partons (no-op unless jets_sampling.fragment.enabled)
        self.fragment_jets(event_id)

        # persist the freeze-out surface to the top-level output dir so it
        # survives end-of-run cleanup. Controlled by the per-stage
        # 'keep_result' flag.
        keep_result = self.config['input']['hydrodynamics'].get('parameters', {}).get('keep_result', False)
        if keep_result:
            freeze_out_src = os.path.join(output_dir, "freeze_out.dat")
            if os.path.exists(freeze_out_src):
                dest = os.path.join(self.config['global']['output'], f"freeze_out_{event_id}.dat")
                shutil.copy2(freeze_out_src, dest)
                print(f"Persisted freeze-out surface to {dest}")
            # jet runs: the partons' final state and their fragmentation hadrons
            event_dir = os.path.join(self.config['global']['output'], f"event_{event_id}")
            for src, name in ((os.path.join(output_dir, 'jet_final.dat'), f"jet_final_{event_id}.dat"),
                              (os.path.join(event_dir, 'jets', 'jet_hadrons.dat'), f"jet_hadrons_{event_id}.dat")):
                if os.path.exists(src):
                    dest = os.path.join(self.config['global']['output'], name)
                    shutil.copy2(src, dest)
                    print(f"Persisted {os.path.basename(src)} to {dest}")

        #insert into db
        insert_hydro(self.db_connection,
                     event_id=event_id,
                     initial_time=self.config['global']['tau_hydro'],
                     freeze_out_temperature=self.config['input']['hydrodynamics']['particlization']['T'],
                     dimensions= self.config['input']['hydrodynamics']['initial_conditions']['dimension'],
                     hydro_type=self.config['input']['hydrodynamics']['type'],
                     )
     
