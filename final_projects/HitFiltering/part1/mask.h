// Masked (noisy) channels for the HitFiltering project, part 1.
// Each row is {moduleIndex, firstChannel, lastChannel}; both channel bounds are inclusive.
// moduleIndex is the value in the module header word minus 0xFF000000.
// Any hit in a listed range must be removed from the output stream.
#ifndef HITFILTERING_MASK_H
#define HITFILTERING_MASK_H

#define NUM_CHANNELS 200
#define NUM_MASK_RANGES 9

const unsigned mask_ranges[NUM_MASK_RANGES][3] = {
    { 1,  10,  15},
    { 1, 100, 150},
    { 3,  20,  49},
    { 4,  18,  56},
    { 6,  85, 193},
    { 8,   5,  10},
    { 8,  20,  37},
    { 8, 198, 200},
    {10,   5,  21},
};

#endif
