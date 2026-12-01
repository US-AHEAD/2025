# Hit Filtering

## Overview
You receive a stream of hits that simulates data from the ITk Strip detector. During construction we found that some
modules have noisy channels. Those channels are *masked*: any hit on a masked channel has to be removed. Every other
hit passes through untouched.

Your kernel takes the hit stream in and produces a stream in the same format with the masked hits removed.

The project has two parts:
1. **Part 1** uses a small detector whose mask is a short table you can compile into the design.
2. **Part 2** uses a large detector (thousands of modules) whose mask is too big to be built into the logic. It lives
   in DDR memory, and your kernel has to fetch it while the hits stream through.

For each part, write the kernel and a testbench, check the output against the expected output, and then **perform
resources and timing analysis and find ways to optimize it.** The questions below are meant to guide that work.
Answer them in your report, backed by numbers from your synthesis/co-simulation runs.

## Stream format
Every line of `data.txt` is one 32-bit word, written in **decimal**:

```
moduleHeader        0xFF000000 + moduleIndex   (e.g. 4278190081 = module 1)
hit                 channel number on that module
hit
...
hit
moduleTrailer       0x667744                   (= 6715204)
moduleHeader
...
```

A module can have any number of hits, including zero. The output uses exactly the same format. **Every module header
and trailer is kept, even if all of that module's hits are masked.** Hits stay in their original order.

To check your output (written in the same text format):
```
python checkOutput.py my_output.txt part1/expected_output.txt
```

---

## Part 1: Streaming filter with a static mask

**Files (`part1/`)**
| File | Content |
|---|---|
| `data.txt` | input stream: 12 modules (index 0–11), channels 0–199 |
| `mask.h` | the masked channel ranges as `{moduleIndex, firstChannel, lastChannel}`, both bounds inclusive |
| `expected_output.txt` | the correct output stream |

The masks in `mask.h` are:

| module | masked channels |
|---|---|
| 1 | 10–15, 100–150 |
| 3 | 20–49 |
| 4 | 18–56 |
| 6 | 85–193 |
| 8 | 5–10, 20–37, 198–200 |
| 10 | 5–21 |

**Task:** write an HLS kernel that reads the stream word by word and writes out only the unmasked hits. Write a
testbench that reads `data.txt`, runs the kernel, writes your output, and compares it to `expected_output.txt`.
Run C simulation, synthesis and co-simulation.

**Questions to think about**
- How does the kernel tell a module header, a hit and a trailer apart? What state does it need to keep between words?
- The table in `mask.h` is written for humans. Is it a good hardware representation? Compare at least two ways of
  storing and checking the mask, for example range comparisons versus one flag per channel. How do LUT/FF/BRAM usage
  and latency change for each?
- Can you process one word per clock cycle (II = 1)? If not, what prevents it?
- What happens to resources and timing if a module has 10 masked ranges instead of 2? Or if all 12 modules have masks?
- What is the smallest data type that each field actually needs? Does using `ap_uint<N>` instead of `int` change anything?
- `hls::stream` or an AXI-Stream interface: what changes at the top-level ports, and why would you pick one?
- What is the latency from the first input word to the first output word, and the total for the whole file?

---

## Part 2: A large detector, with the mask in DDR

The real detector has many more modules. Here the detector has **4096 modules with 1280 channels each**, and about 30%
of the modules have one or more masked regions (a few are completely dead). Only some of the modules have hits in a
given event: the stream contains 1000 modules, in **random order**.

**Constraint:** the mask must **not** be compiled into your design as a lookup table or constant array. The host
software loads it into DDR, and your kernel reads it through a memory-mapped interface (`m_axi`) at run time. The mask
can be updated (e.g. a new noisy channel is found) without re-synthesizing the kernel.

**Files (`part2/`)**
| File | Content |
|---|---|
| `data.txt` | input stream: 1000 modules picked from 0–4095, random order, channels 0–1279 |
| `mask_ranges.txt` | the full mask as a raw list: one `moduleIndex firstChannel lastChannel` per line (inclusive), sorted by module |
| `mask_bitmap.bin` | the same mask, pre-packed as one bit per channel (layout in `mask_bitmap_info.txt`) |
| `mask_bitmap_info.txt` | description of the bitmap layout |
| `expected_output.txt` | the correct output stream |

`mask_bitmap.bin` is **one** possible DDR layout, provided as a baseline. You are free (and encouraged) to design
your own layout from `mask_ranges.txt` and to compare the two.

**Task:** extend your Part 1 kernel so that it gets the mask from a DDR buffer, and keep the hit stream flowing. The
host (or the testbench, for C simulation and co-simulation) reads the mask file, packs it into the layout you chose,
and passes it to the kernel as a pointer argument.

**Questions to think about**
- *Sizing:* how many bits does the full mask take as a bitmap? As a range list? Compare that with the BRAM/URAM
  available on the target FPGA. Now redo the estimate for the full ITk strip detector (~18,000 modules). Why do we
  insist on DDR?
- *Layout:* when a module header arrives, what does the kernel need to fetch, and from where? With the raw range
  list, how do you even find where a module's ranges start? Would an index or offset table help? Which layout needs the
  fewest DDR transactions per module? Which uses the least memory?
- *Latency:* a DDR read takes tens to hundreds of clock cycles. Modules arrive in random order, so where does this
  latency show up in your design? Can you start fetching a module's mask as soon as its header arrives? Can you fetch
  the next module's mask while the current module's hits are still being processed? What would you need in order to
  do that?
- *Bandwidth:* what `m_axi` data width do you use (32 bits? 512 bits?) and how many beats do you need per module? What
  burst length do you get, according to the synthesis report?
- *Buffering:* do you need to hold back hits until the mask has arrived? How deep do any FIFOs need to be, and what
  happens with a module that has many hits?
- *Caching:* is it worth keeping some masks on chip? What would happen if the same module appeared twice in an event?
- *Verification:* in C simulation and co-simulation, the DDR buffer is just an array in your testbench. What does
  co-simulation tell you about the real memory latency, and what does it not tell you? (Optional: build it with the
  Vitis flow and run `hw_emu`. `../ProfilingKernel/Vitis_HLS_Kernel/src` has a Makefile, `host.cpp` and `config.cfg`
  you can use as a template for a host program that allocates a DDR buffer and runs a kernel.)
- Compare throughput (hits per second, modules per second) between Part 1 and Part 2. Where is the bottleneck now?

---

## Regenerating the data
All files above are produced by `generateData.py` (Python 3 + numpy, fixed seed, so the output is reproducible):
```
python generateData.py --part 1
python generateData.py --part 2
```
Useful options: `--numModules`, `--numHitsPerModule`, `--numChannels`, `--numDetectorModules`, `--maskFraction`,
`--seed`, `--outDir`. For example, `python generateData.py --part 2 --numDetectorModules 18000 --outDir part2_big`
generates a full-size detector to stress-test your design.
