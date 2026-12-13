# fragment_jets

Hadronizes the hard partons that CCAKE's BBMG module quenched, using PYTHIA 8's
Lund string model. It is the last step of the jet path:

```
sample_dijets  -> jets/dijets.csv        hard 2->2 partons (PYTHIA, parton level)
jet_utils      -> jets/jets.dat          x y eta_s pT phi rapidity pid
ccake          -> ccake/jet_final.dat    energy left, stop point, fate of every parton
fragment_jets  -> jets/jet_hadrons.dat   hadrons, n_samples independent fragmentations
```

With `jets_sampling.fragment.merge_into_smash: true` the chain then appends
fragmentation `k` to block `# event k` of the BQSSampler particle list
(`BQSSampler/particle_list_with_jets.dat`) and runs SMASH on the merged list.

## Build and run

```
make PYTHIA8=$PYTHIA8DIR            # or: ./chain rebuild fragment_jets
./fragment_jets fragment_jets.conf  # --dry-run prints the PYTHIA input record and stops
```

See `fragment_jets.conf.example` for every key.

## What it does

1. **Join.** Row `i` of `jet_final.dat` is parton `i` of the dijets CSV (CCAKE must
   run with `auto_partner: false`, which the chain sets). The tool aborts if the
   row count, PDG id, phi, rapidity, or initial energy disagree.
2. **Quench.** BBMG never changes a parton's direction, so the quenched parton is
   the original one with energy `E' = E - dE`, where `dE = E0 - E_final` comes
   from CCAKE. Massive c/b quarks stay on their mass shell; a quark pushed below it
   is reported as `stopped` and not fragmented. Absorbed partons are skipped.
3. **Colour.** If both prongs of a dijet survive and form a colour singlet (`g g`,
   or a quark with an antiquark) they fragment as one string. Any other surviving
   prong is closed with soft remnant partons of energy `remnant_energy` along the
   beam axis, in the prong's longitudinal hemisphere: an antiquark for a quark, a
   quark for an antiquark, a quark-antiquark pair for a gluon.
4. **Attribute.** Each hadron is traced back through its mothers to its string. In
   the string rest frame it belongs to the prong it moves along. For a
   remnant-closed string, a hadron moving backward relative to the prong comes
   from the remnant end and gets `from_remnant = 1`. Decay products inherit the
   side of their primary hadron.
5. **Decays.** With `stable_list` set to SMASH's `particles.txt`, every species
   SMASH knows is kept stable so SMASH performs the decays. Other species, such as
   charm hadrons, are decayed by PYTHIA.

## Output columns

`sample dijet_id parton_idx pdg E px py pz m t x y z system_type from_remnant`

Momenta in GeV, positions in fm. `(t, x, y, z)` is the hadron's formation point:
the point where CCAKE stopped its parton (`t = tau cosh(eta_s)`,
`z = tau sinh(eta_s)`) plus the hadron's Lund space-time production vertex from
PYTHIA (`Fragmentation:setVertices`), plus a 0.001 fm/c free-streaming step that
keeps decay products apart (SMASH rejects more than two particles at one point).
`system_type` is 0 for a
dijet string, 1 for a remnant-closed prong, and 9 for a hadron that could not be
traced to its string (assigned to the nearest prong).

## Limitations

- No parton shower. `sample_dijets` runs with FSR off and BBMG does not branch,
  so each prong enters the string as a single parton. Vacuum FSR before
  hadronization (PYTHIA `forceTimeShower`) would be the next refinement.
- No angular broadening: the quenched momentum is collinear with the initial one.
- The string is assumed to start hadronizing where CCAKE stopped the parton, so
  the Lund formation times (up to tens of fm for leading hadrons) are counted
  from the medium exit. Tune them with `HadronVertex:*` settings via `extra_N`.
- The remnant split is a rest-frame hemisphere rule. Every hadron is written with
  its flag, so a different cut can be applied offline.
