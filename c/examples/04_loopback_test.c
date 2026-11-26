#include "ps2000_easy.h"
#include <math.h>
#include <stdio.h>

#ifndef M_PI
#define M_PI 3.14159265358979323846
#endif

static int check_close(const char *label, double actual, double expected, double tol_rel) {
    double err = fabs(actual - expected);
    double limit = fabs(expected) * tol_rel + 0.05;
    int pass = (err <= limit);
    printf("  [%s] %s: actual=%.4f, expected=%.4f (tol=%.1f%%)\n",
           pass ? "PASS" : "FAIL", label, actual, expected, tol_rel * 100.0);
    return pass;
}

int main(void) {
    ps2k_device_t dev;
    if (ps2k_open(&dev) != 0) {
        fprintf(stderr, "Failed to open PicoScope 2000.\n");
        return 1;
    }

    int all_pass = 1;
    ps2k_set_channel(&dev, PS2000_CHANNEL_A, true, true, PS2000_2V);
    ps2k_set_channel(&dev, PS2000_CHANNEL_B, false, true, PS2000_2V);
    ps2k_set_trigger_volts(&dev, PS2000_CHANNEL_A, 0.0, PS2000_RISING, -50.0f, 1000);

    /* Test 1: 1 kHz 2.0 Vpp Sine */
    printf("Test 1: Built-in Sine 1000 Hz, 2.0 Vpp\n");
    ps2k_siggen_builtin(&dev, PS2000_SINE, 1000.0, 2.0, 0.0);
    ps2k_block_t blk;
    /* Let signal settle with one throwaway capture */
    if (ps2k_capture_block(&dev, 11, 4000, 3000, &blk) == 0) ps2k_free_block(&blk);
    if (ps2k_capture_block(&dev, 11, 4000, 3000, &blk) == 0) {
        ps2k_stats_t s;
        ps2k_measure(blk.ch_a_volts, blk.num_samples, blk.dt_seconds, &s);
        all_pass &= check_close("Vpp (V)", s.vpp, 2.0, 0.12);
        all_pass &= check_close("Vrms (V)", s.vrms, 2.0 / (2.0 * sqrt(2.0)), 0.12);
        all_pass &= check_close("Freq (Hz)", s.freq_hz, 1000.0, 0.05);
        ps2k_free_block(&blk);
    } else {
        printf("  [FAIL] Capture failed\n");
        all_pass = 0;
    }

    /* Test 2: 5 kHz 1.5 Vpp Square */
    printf("Test 2: Built-in Square 5000 Hz, 1.5 Vpp\n");
    ps2k_siggen_builtin(&dev, PS2000_SQUARE, 5000.0, 1.5, 0.0);
    if (ps2k_capture_block(&dev, 9, 4000, 3000, &blk) == 0) ps2k_free_block(&blk);
    if (ps2k_capture_block(&dev, 9, 4000, 3000, &blk) == 0) {
        ps2k_stats_t s;
        ps2k_measure(blk.ch_a_volts, blk.num_samples, blk.dt_seconds, &s);
        all_pass &= check_close("Vpp (V)", s.vpp, 1.5, 0.15);
        all_pass &= check_close("Freq (Hz)", s.freq_hz, 5000.0, 0.05);
        ps2k_free_block(&blk);
    } else {
        printf("  [FAIL] Capture failed\n");
        all_pass = 0;
    }

    /* Test 3: Custom AWG 2 kHz Sine */
    printf("Test 3: Custom AWG Sine 2000 Hz, 2.0 Vpp\n");
    double awg[PS2000_AWG_MAX_SAMPLES];
    for (int i = 0; i < PS2000_AWG_MAX_SAMPLES; ++i) {
        awg[i] = sin(2.0 * M_PI * (double)i / (double)PS2000_AWG_MAX_SAMPLES);
    }
    ps2k_siggen_arbitrary(&dev, awg, PS2000_AWG_MAX_SAMPLES, 2000.0, 2.0, 0.0);
    if (ps2k_capture_block(&dev, 10, 4000, 3000, &blk) == 0) ps2k_free_block(&blk);
    if (ps2k_capture_block(&dev, 10, 4000, 3000, &blk) == 0) {
        ps2k_stats_t s;
        ps2k_measure(blk.ch_a_volts, blk.num_samples, blk.dt_seconds, &s);
        all_pass &= check_close("Vpp (V)", s.vpp, 2.0, 0.12);
        all_pass &= check_close("Freq (Hz)", s.freq_hz, 2000.0, 0.05);
        ps2k_free_block(&blk);
    } else {
        printf("  [FAIL] Capture failed\n");
        all_pass = 0;
    }

    ps2k_siggen_off(&dev);
    ps2k_close(&dev);
    printf("\nOverall C loopback result: %s\n", all_pass ? "ALL PASSED" : "FAILED");
    return all_pass ? 0 : 1;
}
