#!/usr/bin/env python3
#
# Generates test data for the HitFiltering project.
#
#   python generateData.py --part 1   ->  part1/{data.txt, mask.h, expected_output.txt}
#   python generateData.py --part 2   ->  part2/{data.txt, mask_ranges.txt, mask_bitmap.bin,
#                                              mask_bitmap_info.txt, expected_output.txt}
#
# All values in the .txt streams are written in decimal.
import os
import argparse
import numpy as np

MODULE_HEADER_BASE = 0xFF000000   # header word = MODULE_HEADER_BASE + moduleIndex
MODULE_TRAILER = 0x667744         # end-of-module word

# Part 1 mask: the fixed table from the README (module index -> inclusive channel ranges)
PART1_MASK = {
    1: [(10, 15), (100, 150)],
    3: [(20, 49)],
    4: [(18, 56)],
    6: [(85, 193)],
    8: [(5, 10), (20, 37), (198, 200)],
    10: [(5, 21)],
}

PRESETS = {
    1: dict(numModules=12, numHitsPerModule=50, numChannels=200,
            numDetectorModules=12, maskFraction=None, outDir="part1"),
    2: dict(numModules=1000, numHitsPerModule=50, numChannels=1280,
            numDetectorModules=4096, maskFraction=0.3, outDir="part2"),
}

parser = argparse.ArgumentParser()
parser.add_argument("--part", type=int, choices=[1, 2], default=1, help="which part of the project to generate")
parser.add_argument("--numModules", type=int, help="number of module blocks in the input stream")
parser.add_argument("--numHitsPerModule", type=int, help="average (Poisson) number of hits per module")
parser.add_argument("--numChannels", type=int, help="channels per module (hits are in [0, numChannels-1])")
parser.add_argument("--numDetectorModules", type=int, help="part 2: total modules in the detector / mask database")
parser.add_argument("--maskFraction", type=float, help="part 2: fraction of detector modules with masked channels")
parser.add_argument("--outDir", type=str, help="output directory")
parser.add_argument("--seed", type=int, default=42, help="random seed")
args = parser.parse_args()

cfg = dict(PRESETS[args.part])
for key in cfg:
    if getattr(args, key) is not None:
        cfg[key] = getattr(args, key)


def write_stream(path, blocks):
    """blocks: list of (moduleIndex, [hits])"""
    with open(path, "w") as f:
        for module, hits in blocks:
            f.write(str(MODULE_HEADER_BASE + module) + "\n")
            for hit in hits:
                f.write(str(int(hit)) + "\n")
            f.write(str(MODULE_TRAILER) + "\n")


def is_masked(mask, module, hit):
    return any(lo <= hit <= hi for lo, hi in mask.get(module, []))


def apply_mask(blocks, mask):
    """Remove masked hits; keep every module header/trailer (even if it ends up empty)."""
    return [(module, [h for h in hits if not is_masked(mask, module, h)]) for module, hits in blocks]


def generate_hits(modules, cfg):
    blocks = []
    for module in modules:
        numHits = np.random.poisson(lam=cfg["numHitsPerModule"])
        hits = np.random.uniform(0, cfg["numChannels"], numHits).astype(int)
        blocks.append((int(module), list(hits)))
    return blocks


def merge_ranges(ranges):
    merged = []
    for lo, hi in sorted(ranges):
        if merged and lo <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], hi))
        else:
            merged.append((lo, hi))
    return merged


def generate_large_mask(cfg):
    nCh = cfg["numChannels"]
    nMasked = int(round(cfg["maskFraction"] * cfg["numDetectorModules"]))
    maskedModules = np.sort(np.random.choice(cfg["numDetectorModules"], nMasked, replace=False))
    mask = {}
    for module in maskedModules:
        if np.random.uniform() < 0.02:              # ~2% of masked modules are completely dead
            mask[int(module)] = [(0, nCh - 1)]
            continue
        ranges = []
        for _ in range(np.random.randint(1, 5)):    # 1-4 noisy regions
            width = 1 + np.random.poisson(lam=20)
            lo = np.random.randint(0, nCh)
            ranges.append((int(lo), int(min(lo + width - 1, nCh - 1))))
        mask[int(module)] = merge_ranges(ranges)
    return mask


def write_mask_header(path, mask, cfg):
    rows = [(m, lo, hi) for m in sorted(mask) for lo, hi in mask[m]]
    with open(path, "w") as f:
        f.write("// Masked (noisy) channels for the HitFiltering project, part 1.\n")
        f.write("// Each row is {moduleIndex, firstChannel, lastChannel}; both channel bounds are inclusive.\n")
        f.write("// moduleIndex is the value in the module header word minus 0x%X.\n" % MODULE_HEADER_BASE)
        f.write("// Any hit in a listed range must be removed from the output stream.\n")
        f.write("#ifndef HITFILTERING_MASK_H\n#define HITFILTERING_MASK_H\n\n")
        f.write("#define NUM_CHANNELS %d\n" % cfg["numChannels"])
        f.write("#define NUM_MASK_RANGES %d\n\n" % len(rows))
        f.write("const unsigned mask_ranges[NUM_MASK_RANGES][3] = {\n")
        for m, lo, hi in rows:
            f.write("    {%2d, %3d, %3d},\n" % (m, lo, hi))
        f.write("};\n\n#endif\n")


def write_mask_ranges(path, mask, cfg):
    nRanges = sum(len(r) for r in mask.values())
    with open(path, "w") as f:
        f.write("# Masked channel ranges: <moduleIndex> <firstChannel> <lastChannel> (inclusive)\n")
        f.write("# numDetectorModules=%d numChannels=%d numMaskedModules=%d numRanges=%d\n"
                % (cfg["numDetectorModules"], cfg["numChannels"], len(mask), nRanges))
        for m in sorted(mask):
            for lo, hi in mask[m]:
                f.write("%d %d %d\n" % (m, lo, hi))


def write_mask_bitmap(path, infoPath, mask, cfg):
    nCh = cfg["numChannels"]
    wordsPerModule = (nCh + 31) // 32
    bitmap = np.zeros((cfg["numDetectorModules"], wordsPerModule), dtype="<u4")
    for m, ranges in mask.items():
        for lo, hi in ranges:
            for c in range(lo, hi + 1):
                bitmap[m, c // 32] |= np.uint32(1 << (c % 32))
    bitmap.tofile(path)
    with open(infoPath, "w") as f:
        f.write("mask_bitmap.bin: baseline packed layout of the mask (one possible DDR layout, not the only one)\n\n")
        f.write("Format       : little-endian uint32 words, no header\n")
        f.write("Modules      : %d (index 0 .. %d)\n" % (cfg["numDetectorModules"], cfg["numDetectorModules"] - 1))
        f.write("Channels     : %d per module\n" % nCh)
        f.write("Words/module : %d\n" % wordsPerModule)
        f.write("Total size   : %d bytes\n\n" % bitmap.nbytes)
        f.write("Channel c of module m is masked iff  (word[m*%d + c/32] >> (c%%32)) & 1  == 1\n" % wordsPerModule)


def main():
    np.random.seed(args.seed)
    outDir = os.path.join(os.path.dirname(os.path.abspath(__file__)), cfg["outDir"])
    os.makedirs(outDir, exist_ok=True)

    if args.part == 1:
        mask = PART1_MASK
        modules = range(cfg["numModules"])
    else:
        mask = generate_large_mask(cfg)
        # a random subset of the detector, in random order
        modules = np.random.choice(cfg["numDetectorModules"], min(cfg["numModules"], cfg["numDetectorModules"]), replace=False)

    blocks = generate_hits(modules, cfg)
    filtered = apply_mask(blocks, mask)

    write_stream(os.path.join(outDir, "data.txt"), blocks)
    write_stream(os.path.join(outDir, "expected_output.txt"), filtered)
    if args.part == 1:
        write_mask_header(os.path.join(outDir, "mask.h"), mask, cfg)
    else:
        write_mask_ranges(os.path.join(outDir, "mask_ranges.txt"), mask, cfg)
        write_mask_bitmap(os.path.join(outDir, "mask_bitmap.bin"), os.path.join(outDir, "mask_bitmap_info.txt"), mask, cfg)

    nIn = sum(len(h) for _, h in blocks)
    nOut = sum(len(h) for _, h in filtered)
    print("Part %d -> %s" % (args.part, outDir))
    print("  module blocks : %d" % len(blocks))
    print("  masked ranges : %d in %d modules" % (sum(len(r) for r in mask.values()), len(mask)))
    print("  hits in / out : %d / %d (%d removed)" % (nIn, nOut, nIn - nOut))


if __name__ == "__main__":
    main()
