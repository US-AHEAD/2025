# Task
Put a neural network that measures **detector misalignment** on an FPGA, using **hls4ml**.

The network is too large to convert and synthesize as one block. You will have to **split it into pieces**, convert
each piece with hls4ml, and write the HLS code that connects them. Then **perform resources and timing analysis and
find ways to optimize it.** The questions below are meant to guide that work. Answer them in your report, backed by
numbers from your synthesis and co-simulation runs.

## Background
A small telescope has three pixel planes (10 × 10 mm, 0.1 mm pixels) placed along the beam. Particles fly in straight
lines through all three planes and leave one hit on each. If a plane sits slightly off its nominal position (shifted
or rotated), the three measured hits of a track no longer line up on a straight line.

The network looks at the hits of a group of **50 tracks** and predicts how each plane is misaligned: three shifts
and three rotations per plane, so **18 numbers**. You don't need to understand the physics to do this project. What
matters is the shape of the computation.

## The network
```
             per track (x 50)                                                 per event (once)
hits (6) --> EMBED --> SOLVER-0 --> SOLVER-1 --> SOLVER-2 --> mean over the 50 tracks --> OUTPUT --> 18 numbers
             6->128    256->128     256->128     256->128                     (128)       128->18
```

| Block | Layers | Runs |
|---|---|---|
| EMBED | Dense 6→128, LeakyReLU, Dense 128→128, LeakyReLU | once per track |
| SOLVER-k (k = 0, 1, 2) | Dense 256→128, LeakyReLU, then 3 × (Dense 128→128, LeakyReLU) | once per track |
| mean | average of the 50 track vectors (128 values each) | once per event |
| OUTPUT | Dense 128→18 (no activation) | once per event |

- Every LeakyReLU uses a negative slope of **α = 0.125**.
- **Pairing:** a solver does not see one track alone. Its 256 inputs are the 128 features of track *t* followed by
  the 128 features of the **previous track, *t−1***, both taken from the block before. Track 0 is paired with track 49
  (the list wraps around).
- The three solvers have the same shape but **different weights**.
- The model has about 267,000 parameters.

The tensors at the block boundaries have readable names in the ONNX file, so you can find and cut them:

| Tensor | Shape | Meaning |
|---|---|---|
| `hits` | (events, 50, 6) | model input |
| `embed_out` | (events, 50, 128) | after EMBED |
| `solver{k}_in` | (events, 50, 256) | input of SOLVER-k, after pairing |
| `solver{k}_out` | (events, 50, 128) | after SOLVER-k |
| `pooled` | (events, 128) | after the mean |
| `alignment` | (events, 18) | model output |

Open `alignment_model.onnx` in [Netron](https://netron.app) to see the whole graph.

## Files
| File | Content |
|---|---|
| `alignment_model.onnx` | the full trained model (float32) |
| `run_model.py` | runs the model on the test vectors and checks the result. `--pieces` runs it as five separate networks plus glue |
| `test_vectors/input.txt` | 20 events × 50 tracks |
| `test_vectors/expected_output.txt` | the 18 outputs for each of the 20 events |
| `test_vectors/event0/` | every boundary tensor of event 0 (`input`, `embed_out`, `solver{k}_in`, `solver{k}_out`, `pooled`, `output`), to test one piece at a time |

## Data
`test_vectors/input.txt` has one track per line, and the 50 tracks of an event are consecutive. Lines starting with
`#` are comments.

```
u0 v0 u1 v1 u2 v2        <- track 0 of event 0: hit (u, v) on planes 0, 1, 2, in pixel units
u0 v0 u1 v1 u2 v2        <- track 1
...                         (50 lines per event)
```

`test_vectors/expected_output.txt` has one event per line, 18 values, plane by plane:

```
dx0 dy0 dz0 nu0 nv0 rho0  dx1 dy1 dz1 nu1 nv1 rho1  dx2 dy2 dz2 nu2 nv2 rho2
```
(shifts in mm, rotations in rad)

The files in `test_vectors/event0/` hold one row per track (50 rows of 6, 128 or 256 values), except `pooled.txt` and
`output.txt`, which hold one row.

## Getting started
```
pip install numpy onnx onnxruntime hls4ml qonnx
python run_model.py            # full model
python run_model.py --pieces   # five pieces + glue, same answer
```
Read `piece_by_piece()` in `run_model.py`. It shows the five networks and the glue between them. Your FPGA design
has to do the same thing.

---

## Part 0: Why doesn't it fit?
Before converting anything, estimate the cost.

- How many multiplications does one track need in EMBED? In each SOLVER? How many does OUTPUT need per event?
- hls4ml with `ReuseFactor = 1` gives every multiplication its own multiplier (mostly DSPs). The course card
  (Alveo U250, `xcu250-figd2104-2L-e`) has about 12,000 DSPs. Look up the exact number. How many times over budget is
  one track? A whole event?
- Where are the weights stored with `io_parallel`, and how much memory do 267k weights need at 16 bits?
- Which block dominates? What does that tell you about where to spend your optimization effort?

## Part 1: Convert one piece
Start with the smallest pieces: **OUTPUT** (128→18), then **EMBED** (6→128→128).

1. Cut the piece out of the full model (see the hint below), convert it with hls4ml, and run C simulation on the
   matching file in `test_vectors/event0/` (for example `pooled.txt` → `output.txt`).
2. Synthesize it, and record latency, II, DSP, LUT, FF and BRAM.

**Questions**
- hls4ml uses one fixed-point type (`ap_fixed<W,I>`) by default. Compare your output with the expected one. How large
  is the error? Look at the range of the inputs (`input.txt` is in pixels, roughly ±50) and of the outputs (mostly 0.001 to 0.1).
  Do they need the same `W` and `I`? Set the precision layer by layer and find the smallest types that keep the error
  well below the size of the outputs.
- α = 0.125 = 1/8. Why is that convenient in hardware? Check what hls4ml generates for the LeakyReLU.
- Change the `ReuseFactor` (1, 2, 4, 8, ...). How do DSPs, latency and II change? Plot them.
- `io_parallel` or `io_stream`: what changes in the generated interface and in resources?

## Part 2: Convert a solver
A solver block (256→128, then three 128→128 layers) is the largest piece, and the design has three of them.

**Questions**
- What `ReuseFactor` do you need before one solver fits? What does it do to the latency per track?
- 50 tracks per event go through each solver. What II per track can you reach, and what is the time per event?
- The three solvers have identical shapes and only the weights differ. Would you build three separate IPs or one
  engine that is used three times? What does each choice cost in resources and in latency or throughput?
- Look at the `Strategy` option (`Latency` vs `Resource`). When does each make sense here?
- Do all three solvers need the same precision? Check the ranges of `solver{k}_in` and `solver{k}_out`.

## Part 3: The glue and the full chain
Now write the HLS code that hls4ml does not generate, connect all the pieces, and run the 20 events of
`test_vectors/input.txt` against `expected_output.txt`.

The glue is:
1. **Pairing** before each solver: build `[track t, track t−1]` (256 values) from the previous block's output.
2. **Mean** after SOLVER-2: average the 50 vectors of 128 values.

**Questions**
- Pairing needs the previous track. What state do you have to keep between tracks? How much memory is it?
- Track 0 is paired with track 49, the **last** track of the event. What does that mean for when SOLVER-0 can start
  processing an event? How much do you have to buffer, and where?
- The mean divides by 50. How do you do that cheaply in fixed point? Where can you accumulate, and how wide must the
  accumulator be?
- How do you connect the blocks: one top function calling them in sequence, `#pragma HLS DATAFLOW` with
  `hls::stream` between them, or something else? What happens to the throughput in each case?
- Report the total resources, the latency of one event, and the number of events per second the full design can
  process. Which block limits the throughput? Can you balance the pipeline better?
- Does the whole design fit on the U250 at 5 ns? If not, what would you trade off?

---

## Hints
**Cutting the model.** `onnx.utils.extract_model` cuts a sub-network between two named tensors:
```python
import onnx, onnx.utils
onnx.utils.extract_model('alignment_model.onnx', 'embed.onnx', ['hits'], ['embed_out'])
```
A cut piece still expects `(events, 50, features)`. Each piece applies the same network to every track on its own,
so for hls4ml make it a per-track network with input shape `(1, features)`: edit the dimensions of
`graph.input` / `graph.output`, delete the old `graph.value_info` entries, and run
`onnx.shape_inference.infer_shapes`. Then pass it through `qonnx.util.cleanup.cleanup_model` before giving it to
`hls4ml.converters.convert_from_onnx_model`.

**Checked with** hls4ml 1.3.1: EMBED, one SOLVER and OUTPUT each convert, compile and run that way. The glue (pairing
and mean) does not convert. That part is yours to write.

If you need more test events, contact Haider.
