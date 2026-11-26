#include "ps2000_easy.h"
#include <stdio.h>

int main(void) {
    ps2k_device_t dev;
    if (ps2k_open(&dev) != 0) {
        fprintf(stderr, "Failed to open PicoScope 2000.\n");
        return 1;
    }

    ps2k_set_channel(&dev, PS2000_CHANNEL_A, true, true, PS2000_2V);
    ps2k_set_channel(&dev, PS2000_CHANNEL_B, true, true, PS2000_2V);
    ps2k_set_trigger_volts(&dev, PS2000_CHANNEL_A, 0.0, PS2000_RISING, -50.0f, 500);

    ps2k_block_t blk;
    if (ps2k_capture_block(&dev, 10, 2000, 3000, &blk) != 0) {
        fprintf(stderr, "Block capture failed.\n");
        ps2k_close(&dev);
        return 1;
    }

    ps2k_stats_t sa, sb;
    ps2k_measure(blk.ch_a_volts, blk.num_samples, blk.dt_seconds, &sa);
    ps2k_measure(blk.ch_b_volts, blk.num_samples, blk.dt_seconds, &sb);

    printf("Captured %d samples at dt = %.3f us (fs = %.2f kS/s)\n",
           blk.num_samples, blk.dt_seconds * 1e6, 1.0 / (blk.dt_seconds * 1e3));
    printf("  Ch A: Vpp=%.4f V, Vrms=%.4f V, Freq=%.2f Hz\n", sa.vpp, sa.vrms, sa.freq_hz);
    printf("  Ch B: Vpp=%.4f V, Vrms=%.4f V, Freq=%.2f Hz\n", sb.vpp, sb.vrms, sb.freq_hz);

    FILE *f = fopen("capture_block.csv", "w");
    if (f) {
        fprintf(f, "time_s,ch_a_V,ch_b_V\n");
        for (int32_t i = 0; i < blk.num_samples; ++i) {
            fprintf(f, "%.9g,%.6f,%.6f\n",
                    (double)i * blk.dt_seconds, blk.ch_a_volts[i], blk.ch_b_volts[i]);
        }
        fclose(f);
        printf("Saved capture_block.csv\n");
    }

    ps2k_free_block(&blk);
    ps2k_close(&dev);
    return 0;
}
