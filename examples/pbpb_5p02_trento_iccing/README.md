# Pb+Pb 5.02 TeV — TRENTo + ICCING chain

The LHC-energy pipeline with initial-state charge fluctuations:

```
TRENTo (entropy deposition, 0-5% central)
  -> ICCING (gluon splitting -> B, S, Q charge deposition)
  -> CCAKE (2+1)D viscous hydro with BSQ charge evolution
  -> BQSSampler (BSQ Cooper-Frye particlization)
  -> SMASH (resonance decays only)
  -> qvector_writter (charged + identified Q-vectors, ROOT output)
```

## Physics case

Central Pb+Pb at 5.02 TeV, boost-invariant. ICCING converts the smooth
TRENTo profile into an event-by-event charge-fluctuating initial state, which
is what makes the BSQ charge evolution in CCAKE non-trivial at the LHC.

## Settings worth knowing

- `max_charge_to_energy: 1` keeps ICCING from leaving more charge than energy in a dilute
  cell; without it about one event in five stops in CCAKE (docs/KNOWN_ISSUES.md #5).
- `bulk_tau_pi_coeff: 0.25`: with CCAKE's default, 5.0, the bulk relaxation time is as long
  as the evolution and events can abort near freeze-out (docs/KNOWN_ISSUES.md #7).
- With these settings 15 of 16 separate 0-5% events ran to the end. If one stops, rerun it
  (a new seed) or raise `h_T` to 0.5.
- The normalisation (`trento_normalization: 125`) is not tuned to multiplicity data for
  this setup.

## Run it

```sh
conda activate <chain env>
sed -i 's|<REPLACE:/path/to/confectionery_chain>|'"$PWD"'|' examples/pbpb_5p02_trento_iccing/config.yml
# also set the output/tmp paths, then:
python wrapper/main.py 0 pbpb_5p02.db examples/pbpb_5p02_trento_iccing/config.yml
```

Centrality classes via `centrality-min`/`centrality-max` need a pre-computed
TRENTo entropy dictionary (`entropy-dict-dir`). Without one, select events by
impact parameter instead (`b-min`/`b-max`) — the tiny-grid twin in `tests/t1/`
does exactly that.

## Expectations

- Fine 0.06 fm transverse grid: O(tens of minutes) per event for the hydro
  stage on a single node; the `tests/t1/` twin runs in minutes on a coarse grid.
- Per-event outputs in `<output>/event_0/`: `trento/`, `iccing/densities0.dat`,
  `ccake/freeze_out.dat`, BQSSampler particle list, `smash/`, `q_*.root`.
