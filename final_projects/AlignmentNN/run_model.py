"""
Run the alignment network on the test vectors and compare to the expected output.

    python run_model.py            # full model, all events in test_vectors/
    python run_model.py --pieces   # same result, computed piece by piece

--pieces cuts the full ONNX into the five networks named in the README (EMBED,
SOLVER-0/1/2, OUTPUT), runs each one separately, and does the glue between them
(pairing, mean) in numpy. That is the structure your FPGA design has to follow.

Needs: numpy, onnx, onnxruntime
"""
import argparse
import tempfile
from pathlib import Path

import numpy as np
import onnx
import onnx.utils
import onnxruntime

HERE = Path(__file__).resolve().parent
MODEL = HERE / 'alignment_model.onnx'
TRACKS = 50


def session(path):
    return onnxruntime.InferenceSession(str(path), providers=['CPUExecutionProvider'])


def run(sess, x):
    return sess.run(None, {sess.get_inputs()[0].name: x.astype(np.float32)})[0]


def full_model(hits):
    return run(session(MODEL), hits)


def piece_by_piece(hits):
    """The full model as five separate networks plus glue."""
    cuts = {'embed': ('hits', 'embed_out'),
            'solver0': ('solver0_in', 'solver0_out'),
            'solver1': ('solver1_in', 'solver1_out'),
            'solver2': ('solver2_in', 'solver2_out'),
            'output': ('pooled', 'alignment')}
    with tempfile.TemporaryDirectory() as tmp:
        net = {}
        for name, (a, b) in cuts.items():
            path = Path(tmp) / f'{name}.onnx'
            onnx.utils.extract_model(str(MODEL), str(path), [a], [b])
            net[name] = session(path)

        x = run(net['embed'], hits)                     # (events, tracks, 128)
        for k in range(3):
            previous = np.roll(x, 1, axis=1)            # track t-1; track 0 gets track N-1
            x = run(net[f'solver{k}'], np.concatenate([x, previous], axis=-1))   # 256 -> 128
        pooled = x.mean(axis=1)                         # (events, 128)
        return run(net['output'], pooled)               # (events, 18)


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    p.add_argument('--pieces', action='store_true', help='run the model as five pieces + glue')
    p.add_argument('--input', default=HERE / 'test_vectors' / 'input.txt')
    p.add_argument('--expected', default=HERE / 'test_vectors' / 'expected_output.txt')
    args = p.parse_args()

    hits = np.loadtxt(args.input).reshape(-1, TRACKS, 6)
    expected = np.loadtxt(args.expected).reshape(-1, 18)
    out = piece_by_piece(hits) if args.pieces else full_model(hits)

    print(f'{len(hits)} events x {TRACKS} tracks')
    print('event 0, plane by plane:   dx[mm]     dy[mm]     dz[mm]     nu[rad]    nv[rad]    rho[rad]')
    for plane in range(3):
        print(f'  plane {plane}:                ' +
              ' '.join(f'{v:+.6f}' for v in out[0, 6 * plane:6 * plane + 6]))
    diff = np.abs(out - expected).max()
    print(f'max |output - expected| over all events: {diff:.2e}  '
          f'(typical output size {np.abs(expected).mean():.2e})')


if __name__ == '__main__':
    main()
