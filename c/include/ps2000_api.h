#ifndef PS2000_API_H
#define PS2000_API_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#if defined(_WIN32)
  #define PS2000_CALL __stdcall
#else
  #define PS2000_CALL
#endif

/* Channels */
typedef enum {
    PS2000_CHANNEL_A = 0,
    PS2000_CHANNEL_B = 1,
    PS2000_CHANNEL_C = 2,
    PS2000_CHANNEL_D = 3,
    PS2000_EXTERNAL  = 4,
    PS2000_NONE      = 5
} PS2000_CHANNEL;

/* Voltage ranges */
typedef enum {
    PS2000_10MV  = 0,
    PS2000_20MV  = 1,
    PS2000_50MV  = 2,
    PS2000_100MV = 3,
    PS2000_200MV = 4,
    PS2000_500MV = 5,
    PS2000_1V    = 6,
    PS2000_2V    = 7,
    PS2000_5V    = 8,
    PS2000_10V   = 9,
    PS2000_20V   = 10
} PS2000_RANGE;

/* Time units */
typedef enum {
    PS2000_FS = 0,
    PS2000_PS = 1,
    PS2000_NS = 2,
    PS2000_US = 3,
    PS2000_MS = 4,
    PS2000_S  = 5
} PS2000_TIME_UNITS;

/* Trigger direction */
typedef enum {
    PS2000_RISING  = 0,
    PS2000_FALLING = 1
} PS2000_TRIGGER_DIR;

/* Unit info lines */
typedef enum {
    PS2000_DRIVER_VERSION        = 0,
    PS2000_USB_VERSION           = 1,
    PS2000_HARDWARE_VERSION      = 2,
    PS2000_VARIANT_INFO          = 3,
    PS2000_BATCH_AND_SERIAL      = 4,
    PS2000_CAL_DATE              = 5,
    PS2000_ERROR_CODE            = 6,
    PS2000_KERNEL_DRIVER_VERSION = 7
} PS2000_INFO;

/* Built-in wave types */
typedef enum {
    PS2000_SINE       = 0,
    PS2000_SQUARE     = 1,
    PS2000_TRIANGLE   = 2,
    PS2000_RAMPUP     = 3,
    PS2000_RAMPDOWN   = 4,
    PS2000_DC_VOLTAGE = 5
} PS2000_WAVE_TYPE;

/* Sweep types */
typedef enum {
    PS2000_UP     = 0,
    PS2000_DOWN   = 1,
    PS2000_UPDOWN = 2,
    PS2000_DOWNUP = 3
} PS2000_SWEEP_TYPE;

#define PS2000_MAX_VALUE 32767
#define PS2000_MIN_VALUE (-32767)
#define PS2000_AWG_MAX_SAMPLES 4096

/* Streaming callback */
typedef void (PS2000_CALL *PS2000_STREAMING_CB)(
    int16_t **overviewBuffers,
    int16_t   overflow,
    uint32_t  triggeredAt,
    int16_t   triggered,
    int16_t   auto_stop,
    uint32_t  nValues
);

/* Official libps2000 C API */
int16_t PS2000_CALL ps2000_open_unit(void);
int16_t PS2000_CALL ps2000_close_unit(int16_t handle);
int16_t PS2000_CALL ps2000_get_unit_info(int16_t handle, int8_t *string, int16_t string_length, int16_t line);
int16_t PS2000_CALL ps2000_flash_led(int16_t handle);

int16_t PS2000_CALL ps2000_set_channel(
    int16_t handle,
    int16_t channel,
    int16_t enabled,
    int16_t dc,
    int16_t range
);

int16_t PS2000_CALL ps2000_get_timebase(
    int16_t  handle,
    int16_t  timebase,
    int32_t  no_of_samples,
    int32_t *time_interval,
    int16_t *time_units,
    int16_t  oversample,
    int32_t *max_samples
);

int16_t PS2000_CALL ps2000_set_trigger(
    int16_t handle,
    int16_t source,
    int16_t threshold,
    int16_t direction,
    int16_t delay,
    int16_t auto_trigger_ms
);

int16_t PS2000_CALL ps2000_set_trigger2(
    int16_t handle,
    int16_t source,
    int16_t threshold,
    int16_t direction,
    float   delay,
    int16_t auto_trigger_ms
);

int16_t PS2000_CALL ps2000_run_block(
    int16_t  handle,
    int32_t  no_of_samples,
    int16_t  timebase,
    int16_t  oversample,
    int32_t *time_indisposed_ms
);

int16_t PS2000_CALL ps2000_ready(int16_t handle);

int32_t PS2000_CALL ps2000_get_values(
    int16_t  handle,
    int16_t *buffer_a,
    int16_t *buffer_b,
    int16_t *buffer_c,
    int16_t *buffer_d,
    int16_t *overflow,
    int32_t  no_of_values
);

int32_t PS2000_CALL ps2000_get_times_and_values(
    int16_t  handle,
    int32_t *times,
    int16_t *buffer_a,
    int16_t *buffer_b,
    int16_t *buffer_c,
    int16_t *buffer_d,
    int16_t *overflow,
    int16_t  time_units,
    int32_t  no_of_values
);

int16_t PS2000_CALL ps2000_stop(int16_t handle);

int16_t PS2000_CALL ps2000_run_streaming_ns(
    int16_t  handle,
    uint32_t sample_interval,
    int32_t  time_units,
    uint32_t max_samples,
    int16_t  auto_stop,
    uint32_t no_of_samples_per_aggregate,
    uint32_t overview_buffer_size
);

int16_t PS2000_CALL ps2000_get_streaming_last_values(
    int16_t            handle,
    PS2000_STREAMING_CB callback
);

int16_t PS2000_CALL ps2000_set_sig_gen_built_in(
    int16_t  handle,
    int32_t  offset_voltage_uv,
    uint32_t pk_to_pk_uv,
    int32_t  wave_type,
    float    start_frequency,
    float    stop_frequency,
    float    increment,
    float    dwell_time,
    int32_t  sweep_type,
    uint32_t sweeps
);

int16_t PS2000_CALL ps2000_set_sig_gen_arbitrary(
    int16_t  handle,
    int32_t  offset_voltage_uv,
    uint32_t pk_to_pk_uv,
    uint32_t start_delta_phase,
    uint32_t stop_delta_phase,
    uint32_t delta_phase_increment,
    uint32_t dwell_count,
    uint8_t *arbitrary_waveform,
    int32_t  arbitrary_waveform_size,
    int32_t  sweep_type,
    uint32_t sweeps
);

#ifdef __cplusplus
}
#endif

#endif /* PS2000_API_H */
