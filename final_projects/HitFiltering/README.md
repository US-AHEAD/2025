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
| `expected_output.txt` | the correct output stream |

`mask_ranges.txt` is only the *information* about which channels are masked. It is **not** a memory layout. Deciding
how to pack it into DDR is the core design problem of this part.

**Task:**
1. Design a DDR layout for the mask.
2. Write the host-side code (or testbench code, for C simulation and co-simulation) that reads `mask_ranges.txt`,
   packs it into your layout, and passes the buffer to the kernel as a pointer argument.
3. Extend your Part 1 kernel so that it reads the mask from that buffer, and keep the hit stream flowing.

**Designing the DDR layout.** Work through these questions before you write any kernel code, and justify your final
choice in the report:
- *What does the kernel need?* When a module header arrives, what is the minimum information the kernel needs before
  it can decide on that module's first hit? Is it "a list of ranges", "one flag per channel", or something else?
- *Finding a module:* the kernel only knows the module index. Given that index, how does it compute the DDR address of
  that module's mask? Can it compute the address directly, or does it need an extra lookup first? What does that cost
  in latency?
- *Fixed vs variable size:* modules have anywhere from 0 to several masked ranges, and some are completely dead.
  - Would you give every module the same number of bytes in DDR, or only store what is needed?
  - What does each choice cost in memory? What does it cost in address calculation?
- *Representation:* compare at least two representations, for example per-channel flags versus a list of ranges.
  - How many bytes per module does each need: in the worst case, on average, and for an unmasked module?
  - How much logic does it take to check one hit against each?
  - Does the answer change if the noise turns out to be scattered single channels rather than wide regions?
- *Unmasked modules:* most modules have no masked channels at all. Does your layout make them cheap? Do they need any
  DDR access at all?
- *Alignment and width:* DDR is read in bursts of wide words (e.g. 512 bits = 64 bytes).
  - How many of those words does one module's mask occupy in your layout?
  - Does a module's mask ever straddle a word boundary?
  - Would padding or alignment reduce the number of reads per module?
- *Updates:* if a new noisy channel is found tomorrow, what has to be rewritten in DDR? Only that module's data, or
  everything after it?
- *Prototype and compare:* write a small script that packs `mask_ranges.txt` into each candidate layout, and tabulate:
  the total size, the number of DDR words read per module, and the logic needed to test a hit. Then pick one.

**Then think about the kernel**
- *Sizing:* compare the size of your layout with the BRAM/URAM available on the target FPGA. Now redo the estimate
  for the full ITk strip detector (~18,000 modules). Why do we insist on DDR?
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
