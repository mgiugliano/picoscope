#include "ps2000_easy.h"
#include <math.h>
#include <stdio.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

int main(void) {
    ps2k_device_t dev;
    if (ps2k_open(&dev) != 0) {
        fprintf(stderr, "Failed to open PicoScope 2000.\n");
        return 1;
    }

    printf("Generating 1 kHz, 2.0 Vpp sine wave...\n");
    ps2k_siggen_builtin(&dev, PS2000_SINE, 1000.0, 2.0, 0.0);

    printf("Generating 2 kHz custom dual-tone AWG (sin(x) + 0.5*sin(3x))...\n");
    double awg[PS2000_AWG_MAX_SAMPLES];
    for (int i = 0; i < PS2000_AWG_MAX_SAMPLES; ++i) {
        double phase = 2.0 * M_PI * (double)i / (double)PS2000_AWG_MAX_SAMPLES;
        awg[i] = (sin(phase) + 0.5 * sin(3.0 * phase)) / 1.5;
    }
    ps2k_siggen_arbitrary(&dev, awg, PS2000_AWG_MAX_SAMPLES, 2000.0, 2.0, 0.0);

    printf("Done. Press Enter to turn off AWG and exit.\n");
    getchar();

    ps2k_siggen_off(&dev);
    ps2k_close(&dev);
    return 0;
}
