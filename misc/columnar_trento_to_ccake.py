#!/usr/bin/env python3
"""Convert an externally-produced, column-based TRENTo initial-condition file
into CCAKE's native ic format, for use with hydrodynamics.initial_conditions.type: ccake.

Input format (whitespace-separated; '#'-prefixed header/comment lines ignored):
    rap   x[fm]   y[fm]   TA   TB   density
e.g.:
    # rap		 x[fm]		y[fm]		TA		TB		density
      0.00          -12.00         -12.00       0.0000          0.0000               0.0000

'density' is taken as ENERGY density in GeV/fm^3 (not entropy) -- use
input_as_entropy: false in the chain config for an IC converted this way.

grid step sizes and origin are inferred directly from the distinct x/y/rap
values present in the file, so no --step-x/--x-max flags are needed. If only
one distinct rapidity value is found, the IC is treated as a single 2+1D
slice (use dimension: 2 in the chain config); if more than one, it is a
genuine 3D stack (use dimension: 3).

Usage:
    python misc/columnar_trento_to_ccake.py --in ic.dat --out ccake_ic_ext.dat
"""
import argparse


def read_columnar_ic(path):
    rows = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            parts = line.split()
            if len(parts) < 6:
                continue
            rap, x, y, _TA, _TB, density = (float(p) for p in parts[:6])
            rows.append((rap, x, y, density))
    if not rows:
        raise RuntimeError(f"No data rows found in {path}")
    return rows


def infer_step_and_min(values):
    uniq = sorted(set(round(v, 10) for v in values))
    if len(uniq) < 2:
        return None, uniq[0]
    diffs = [b - a for a, b in zip(uniq, uniq[1:])]
    step = min(d for d in diffs if d > 1e-9)
    return step, uniq[0]


def convert(rows, out_path):
    raps = [r[0] for r in rows]
    xs = [r[1] for r in rows]
    ys = [r[2] for r in rows]

    step_x, xmin = infer_step_and_min(xs)
    step_y, ymin = infer_step_and_min(ys)
    step_eta, etamin = infer_step_and_min(raps)
    if step_x is None:
        raise RuntimeError("Could not infer step_x: fewer than 2 distinct x values in the file.")
    if step_y is None:
        step_y = step_x
    n_rap = len(set(round(r, 10) for r in raps))
    if step_eta is None:
        # single rapidity slice: CCAKE ignores eta/stepEta when dimension: 2
        step_eta, etamin = 0.1, -0.5

    step_x, step_y, step_eta = round(step_x, 8), round(step_y, 8), round(step_eta, 8)
    xmin, ymin, etamin = round(xmin, 8), round(ymin, 8), round(etamin, 8)

    with open(out_path, 'w') as f:
        f.write(f"#0 {step_x} {step_y} {step_eta} 0 {xmin} {ymin} {etamin}\n")
        for rap, x, y, density in rows:
            f.write(f"{x} {y} {rap} {density} 0 0 0 0 0 0 0 0 0 0 0 0 0\n")

    print(f"Wrote CCAKE-format ic file: {out_path}")
    print(f"  {len(rows)} points, step_x={step_x}, step_y={step_y}, step_eta={step_eta}")
    print(f"  xmin={xmin}, ymin={ymin}, etamin={etamin}")
    print(f"  distinct rapidity slices: {n_rap} -> use dimension: {'2' if n_rap == 1 else '3'} in the chain config")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--in', dest='input_file', required=True, help="External IC file (rap x y TA TB density columns).")
    ap.add_argument('--out', required=True, help="Output CCAKE-format ic file.")
    args = ap.parse_args()
    rows = read_columnar_ic(args.input_file)
    convert(rows, args.out)


if __name__ == '__main__':
    main()
