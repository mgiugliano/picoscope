#ifndef PS2000_EASY_H
#define PS2000_EASY_H

#include "ps2000_api.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    char driver_version[128];
    char usb_version[32];
    char hardware_version[32];
    char variant_info[32];
    char batch_and_serial[64];
    char cal_date[32];
} ps2k_unit_info_t;

typedef struct {
    int16_t handle;
    bool    ch_enabled[2];
    bool    ch_dc[2];
    PS2000_RANGE ch_range[2];
} ps2k_device_t;

typedef struct {
    int32_t  num_samples;
    double   dt_seconds;
    int16_t  overflow;
    double  *ch_a_volts; /* NULL if Ch A disabled */
    double  *ch_b_volts; /* NULL if Ch B disabled */
} ps2k_block_t;

/* Range helpers */
double ps2k_range_volts(PS2000_RANGE range);
const char *ps2k_range_name(PS2000_RANGE range);

/* Device lifecycle */
int  ps2k_open(ps2k_device_t *dev);
void ps2k_close(ps2k_device_t *dev);
int  ps2k_get_info(const ps2k_device_t *dev, ps2k_unit_info_t *info);
int  ps2k_flash_led(const ps2k_device_t *dev);

/* Channel & trigger configuration */
int ps2k_set_channel(ps2k_device_t *dev, PS2000_CHANNEL ch, bool enabled, bool dc, PS2000_RANGE range);
int ps2k_set_trigger_volts(
    const ps2k_device_t *dev,
    PS2000_CHANNEL source,
    double threshold_volts,
    PS2000_TRIGGER_DIR direction,
    float delay_percent,
    int16_t auto_trigger_ms
);
int ps2k_disable_trigger(const ps2k_device_t *dev);

/* Timebase & block acquisition */
int ps2k_get_timebase(
    const ps2k_device_t *dev,
    int16_t timebase,
    int32_t num_samples,
    double *dt_seconds,
    int32_t *max_samples
);

int ps2k_capture_block(
    const ps2k_device_t *dev,
    int16_t timebase,
    int32_t num_samples,
    int32_t timeout_ms,
    ps2k_block_t *out_block
);

void ps2k_free_block(ps2k_block_t *block);

/* Signal generator & AWG */
int ps2k_siggen_builtin(
    const ps2k_device_t *dev,
    PS2000_WAVE_TYPE wave_type,
    double frequency_hz,
    double pk_to_pk_volts,
    double offset_volts
);

int ps2k_siggen_sweep(
    const ps2k_device_t *dev,
    PS2000_WAVE_TYPE wave_type,
    double start_freq_hz,
    double stop_freq_hz,
    double increment_hz,
    double dwell_seconds,
    PS2000_SWEEP_TYPE sweep_type,
    uint32_t sweeps,
    double pk_to_pk_volts,
    double offset_volts
);

/* normalized_samples: values in [-1.0, +1.0], length 1..4096 */
int ps2k_siggen_arbitrary(
    const ps2k_device_t *dev,
    const double *normalized_samples,
    int32_t num_samples,
    double frequency_hz,
    double pk_to_pk_volts,
    double offset_volts
);

int ps2k_siggen_off(const ps2k_device_t *dev);

/* Simple waveform measurement helpers */
typedef struct {
    double vmin;
    double vmax;
    double vpp;
    double vmean;
    double vrms;
    double freq_hz;
} ps2k_stats_t;

void ps2k_measure(const double *samples, int32_t n, double dt_seconds, ps2k_stats_t *stats);

#ifdef __cplusplus
}
#endif

#endif /* PS2000_EASY_H */
