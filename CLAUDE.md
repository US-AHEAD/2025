# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Course material for the US-AHEAD 2025 HLS (High-Level Synthesis for FPGAs) course (upstream: `git@github.com:US-AHEAD/2025.git`, branch `main`). It is a collection of independent student exercises, not one buildable application. There is no top-level build, test suite, or linter. Each directory stands alone. The PDFs at the root are the lecture slides.

Most projects ship only a problem statement and input data. Students write the HLS C++ kernel and testbench themselves, synthesize it in AMD/Xilinx Vitis HLS, then analyze and optimize latency and resources. Toolchains (Vitis HLS, Vitis, XRT, Vivado) live on the course servers and are not available on a laptop.

## Layout

- `simple_functions/NoOptimizations.cpp` is the warm-up: unoptimized loop kernels (vector add, matmul, dot product, etc.) with a fixed `#define N 16` and `int` types. Students vary `N` and the data types and compare the synthesis reports.
- `final_projects/<Project>/` holds one capstone task per directory. There are three kinds:
  1. **Spec + data only** (HitFiltering, TrackOverlapRemoval, solveTaus, linfit, met, strip_clustering, ImageProcessing, AudioDelayAndReverb, sparse_switch_matrix). The spec is in a `README.md` or a PDF. The input is a `data.txt`/`.txt`, sometimes produced by a `generateData.py`.
  2. **`ProfilingKernel/`** is a real ATLAS EF-tracking strip-clustering kernel (`kernel/processHits.cpp`) built as a Vitis accelerated app: a `v++` kernel plus an XRT/OpenCL host in `src/host.cpp`. It targets the U250 platform `xilinx_u250_gen3x16_xdma_4_1_202210_1`.
  3. **`HLS4MLKernel/`** is an hls4ml-generated NN for track-parameter estimation (5 hits → pT/eta/phi/d0/z0). Everything under `hls4ml_prj*/` is tool-generated: the `firmware/` and `nnet_utils/` code, the weights, and the `ParamEst_NN_prj/solution1` synthesis outputs. To change it, regenerate it from `keras_model.h5` + `hls4ml_config.yml`; don't hand-edit it.

## Commands

Data generation (Python 3 + numpy, fixed seed `42`, so the output is deterministic):
```
cd final_projects/HitFiltering && python generateData.py --part 1|2   # writes part1/ or part2/
python final_projects/HitFiltering/checkOutput.py my_output.txt final_projects/HitFiltering/part1/expected_output.txt
cd final_projects/TrackOverlapRemoval && python generateData.py [--numTracks 50]
cd final_projects/solveTaus && python generateData.py [--numEvents 2 --gridSize 10]
python final_projects/ImageProcessing/image2text.py in.png out.txt      # grayscale ints, needs Pillow
python final_projects/AudioDelayAndReverb/samples2wav.py in.txt out.wav  # stereo float samples -> 48 kHz 16-bit WAV
```

ProfilingKernel (on the server):
```
source /opt/xilinx/xrt/setup.sh; source /opt/xilinx/Vitis/2024.1/settings64.sh
cd final_projects/ProfilingKernel/Vitis_HLS_Kernel/src
make EMU_MODE=hw_emu          # sw_emu | hw_emu | hw. Builds processHits.xo -> StripClustering.xclbin, host, export.sh
source export.sh
./host StripClustering.xclbin processHits ../testbench/SmallTV/strip_cluster_input.txt <out> -1
```
`make compile` / `make link` force a rebuild of the `.xo` / `.xclbin`. With `-1` as the last argument, `./host` processes all modules. With the LargeTV input, pass a small number instead. `kernel/run_hls.tcl` is a standalone `vitis_hls` script (part `xcvu9p-flga2104-2-e`, 5 ns clock, `hls_exec` picks csim/synth/cosim/export). It references a `testBench.cpp` that is not in the repo.

HLS4MLKernel: `cd final_projects/HLS4MLKernel/hls4ml_prjParamEst_Region34_5Hit && vitis_hls -f build_prj.tcl`. The stages are toggled by the `opt` array at the top of the script. csim and cosim read `tb_data/tb_input_features.dat` and `tb_output_predictions.dat`, which are not committed. `build_lib.sh` builds the C-simulation shared library that hls4ml's Python bridge uses. The part is `xcu250-figd2104-2L-e` at a 5 ns clock.

## Data format conventions (spec + data projects)

The streams are framed by sentinel words, and **every value is written in decimal** in the `.txt` files, even where a README shows it in hex:
- HitFiltering: header `0xFF000000+moduleIndex`, then hit channels, then end-of-module `0x667744` (`6715204`). Headers and trailers are kept in the output even when every hit is masked. It is a two-part project: `part1/` has 12 modules, 200 channels and the mask as a C header `mask.h`; `part2/` has a 4096-module detector with 1280 channels, a stream of 1000 modules in random order, and the mask only as a raw range list `mask_ranges.txt`. Designing the DDR layout (read via `m_axi`) is left to the students on purpose; the README guides it with questions, so do not commit a pre-packed layout. Each part ships an `expected_output.txt`. The README asks guiding questions on purpose; don't add solutions to the repo.
- TrackOverlapRemoval: header `0xAA000000+i`, then a float chi², then sorted unique hit indices in 0–74, then end-of-track `0x559922`.
- solveTaus: header `0xAA0000AA`, then `row col energy` lines (cells < 20 dropped), then footer `0xFF0000FF`. Its `README.md` is a copy-paste of the HitFiltering spec and does not describe this task.

Outputs are expected in the same framed format as the input.

## Extending the course

New projects follow the pattern `final_projects/<Name>/` with a `README.md` (sections `# Task`, `## Data` with the format block, then the optimization ask: "perform resources and timing analysis…"), plus `data.txt` and, preferably, a seeded `generateData.py` with argparse options for size. Keep large binaries out of git: a large `.key` file was already removed once.
