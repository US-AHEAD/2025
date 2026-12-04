#!/usr/bin/env python3
#
# Compare your kernel's output stream against the expected output.
#
#   python checkOutput.py my_output.txt part1/expected_output.txt
#
# Both files use the same format as data.txt (decimal values, one per line).
# Exits with status 0 if they match, 1 otherwise.
import sys

MODULE_HEADER_BASE = 0xFF000000
MODULE_TRAILER = 0x667744


def read_blocks(path):
    blocks = []
    current = None
    with open(path) as f:
        for lineNo, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            value = int(line, 0)
            if value >= MODULE_HEADER_BASE:
                if current is not None:
                    sys.exit("%s:%d: new module header before trailer of module %d" % (path, lineNo, current[0]))
                current = (value - MODULE_HEADER_BASE, [])
            elif value == MODULE_TRAILER:
                if current is None:
                    sys.exit("%s:%d: trailer without module header" % (path, lineNo))
                blocks.append(current)
                current = None
            else:
                if current is None:
                    sys.exit("%s:%d: hit outside of a module block" % (path, lineNo))
                current[1].append(value)
    if current is not None:
        sys.exit("%s: file ends inside module %d (missing trailer)" % (path, current[0]))
    return blocks


def main():
    if len(sys.argv) != 3:
        sys.exit("Usage: python checkOutput.py <your_output.txt> <expected_output.txt>")
    got, exp = read_blocks(sys.argv[1]), read_blocks(sys.argv[2])

    errors = 0
    if len(got) != len(exp):
        print("Module block count differs: got %d, expected %d" % (len(got), len(exp)))
        errors += 1

    missing = extra = 0
    for i, ((gm, gh), (em, eh)) in enumerate(zip(got, exp)):
        if gm != em:
            print("Block %d: module %d, expected module %d" % (i, gm, em))
            errors += 1
            continue
        if gh != eh:
            pos = next((k for k, (a, b) in enumerate(zip(gh, eh)) if a != b), min(len(gh), len(eh)))
            if errors < 10:
                print("Block %d (module %d): first difference at hit %d" % (i, gm, pos))
            missing += len([h for h in eh if h not in gh])
            extra += len([h for h in gh if h not in eh])
            errors += 1

    if errors:
        print("FAIL: %d mismatching block(s); %d hit(s) missing, %d unexpected hit(s)" % (errors, missing, extra))
        sys.exit(1)
    print("PASS: %d module blocks, %d hits match" % (len(exp), sum(len(h) for _, h in exp)))


if __name__ == "__main__":
    main()
